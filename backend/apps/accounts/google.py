"""Sign in with Google (OAuth 2.0 authorization code flow + OpenID Connect).

GET /api/auth/google/start/     redirects the browser to Google
GET /api/auth/google/callback/  Google sends the browser back here; we log in
                                and redirect to "/" (or "/?auth_error=<CODE>")

The code is exchanged for tokens server to server, over TLS and with the
client secret, so the ID token comes straight from Google and its signature
does not need to be checked (OpenID Connect Core 3.1.3.7). Its claims are.
"""

import base64
import hashlib
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect
from ninja import Router

from .two_factor_api import start_pending_login

User = get_user_model()
router = Router()
logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
SESSION_KEY = "google_oauth"
CALLBACK_PATH = "/api/auth/google/callback/"
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


class GoogleError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _fail(code):
    return HttpResponseRedirect(f"/?auth_error={code}")


def _configured():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _redirect_uri(request):
    # Same origin the user is on (https://localhost:8443 behind Nginx). It
    # must be listed in the Google Cloud console exactly like this.
    return request.build_absolute_uri(CALLBACK_PATH)


def _exchange_code(code, verifier, redirect_uri):
    """POST the code to Google and return the ID token claims."""
    body = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        }
    ).encode()
    request = urllib.request.Request(TOKEN_URL, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            tokens = json.load(response)
        payload = tokens["id_token"].split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
        logger.warning("Google token exchange failed: %s", exc)
        raise GoogleError("GOOGLE_FAILED") from exc


def _check_claims(claims, nonce):
    if (
        claims.get("iss") not in ISSUERS
        or claims.get("aud") != settings.GOOGLE_CLIENT_ID
        or not isinstance(claims.get("exp"), int | float)
        or claims["exp"] < time.time()
        or not secrets.compare_digest(str(claims.get("nonce", "")), nonce)
        or not claims.get("sub")
        or not claims.get("email")
    ):
        raise GoogleError("GOOGLE_FAILED")
    if claims.get("email_verified") is not True:
        raise GoogleError("GOOGLE_EMAIL_UNVERIFIED")


def _free_username(seed):
    """A username that passes RegisterIn: 3-12 letters or numbers, unused."""
    base = re.sub(r"[^A-Za-z0-9]", "", seed)[:12]
    if len(base) < 3:
        base = (base + "player")[:12]
    candidate = base
    for _ in range(20):
        if not User.objects.filter(username__iexact=candidate).exists():
            return candidate
        suffix = str(secrets.randbelow(10_000))
        candidate = base[: 12 - len(suffix)] + suffix
    return "p" + secrets.token_hex(5)


@transaction.atomic
def _user_for(claims):
    sub = claims["sub"]
    email = claims["email"].lower()
    user = User.objects.select_for_update().filter(google_sub=sub).first()
    if user:
        return user
    # Same verified email as an account made with a password: link them.
    user = User.objects.select_for_update().filter(email__iexact=email).first()
    if user:
        if user.google_sub:
            raise GoogleError("GOOGLE_EMAIL_TAKEN")
        user.google_sub = sub
        user.save(update_fields=["google_sub"])
        return user
    user = User(
        username=_free_username(claims.get("given_name") or email.split("@")[0]),
        email=email,
        google_sub=sub,
    )
    # No password: this account signs in with Google only.
    user.set_unusable_password()
    user.save()
    return user


@router.get("/start/")
def google_start(request):
    if not _configured():
        return _fail("GOOGLE_NOT_CONFIGURED")
    # Opened by LAN IP: Google rejects that redirect URI, so restart the flow
    # on <HOST_IP>.nip.io (same server, public name). The session lives there.
    host, _, port = request.get_host().partition(":")
    if settings.HOST_IP and host == settings.HOST_IP:
        netloc = f"{settings.HOST_DOMAIN}:{port}" if port else settings.HOST_DOMAIN
        return HttpResponseRedirect(f"https://{netloc}{request.path}")
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    request.session[SESSION_KEY] = {"state": state, "nonce": nonce, "verifier": verifier}
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": _redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return HttpResponseRedirect(f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}")


@router.get("/callback/")
def google_callback(request):
    pending = request.session.pop(SESSION_KEY, None)
    if not _configured():
        return _fail("GOOGLE_NOT_CONFIGURED")
    if request.GET.get("error"):
        # The user pressed Cancel on Google's page.
        return _fail("GOOGLE_CANCELLED")
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if not pending or not code or not secrets.compare_digest(state, pending["state"]):
        return _fail("GOOGLE_FAILED")
    try:
        claims = _exchange_code(code, pending["verifier"], _redirect_uri(request))
        _check_claims(claims, pending["nonce"])
        user = _user_for(claims)
    except GoogleError as exc:
        return _fail(exc.code)
    except IntegrityError:
        # Two first sign-ins with the same account at once; the other won.
        return _fail("GOOGLE_FAILED")
    if user.two_factor_enabled:
        # Google is the first step; the sign-in page asks for the app code.
        start_pending_login(request, user, MODEL_BACKEND)
        return HttpResponseRedirect("/?two_factor=1")
    login(request, user, backend=MODEL_BACKEND)
    return HttpResponseRedirect("/")
