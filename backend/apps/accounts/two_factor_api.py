"""Two-step verification with an authenticator app (Google Authenticator).

Sign in:
  POST /api/auth/login/ (or Google)  password OK + 2FA on: 202, not signed in yet
  POST /api/auth/2fa/verify/         {code}: app code or recovery code, signs in

Settings (signed in):
  GET  /api/auth/2fa/status/         on or off, recovery codes left
  POST /api/auth/2fa/setup/          new secret + QR code, kept in the session
  POST /api/auth/2fa/enable/         {code}: first code from the app, turns it on
  POST /api/auth/2fa/disable/        {password, code}: turns it off
"""

import time

import segno
from django.contrib.auth import get_user_model, login
from django.db import transaction
from ninja import Router

from . import authenticator_codes
from .schemas import (
    CodeIn,
    DisableTwoFactorIn,
    ErrorOut,
    RecoveryCodesOut,
    TwoFactorSetupOut,
    TwoFactorStatusOut,
    UserOut,
)

User = get_user_model()
router = Router()

PENDING_KEY = "two_factor_pending"
SETUP_KEY = "two_factor_setup"
PENDING_SECONDS = 5 * 60
MAX_ATTEMPTS = 5


def _error(status, code, message):
    return status, ErrorOut(message=message, code=code)


def _unauthorized():
    return _error(401, "UNAUTHORIZED", "Unauthorized")


def start_pending_login(request, user, backend):
    """Password (or Google) is OK: wait for the code before signing in."""
    request.session[PENDING_KEY] = {
        "user_id": user.pk,
        "backend": backend,
        "expires": time.time() + PENDING_SECONDS,
        "attempts": 0,
    }


def _use_code(user_id, code):
    """The user if code is a valid app code or an unused recovery code.

    The code is spent: the app code's time step is saved, the recovery code
    is removed. The row is locked so two requests cannot use the same code.
    """
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=user_id).first()
        if user is None or not user.two_factor_enabled:
            return None
        step = authenticator_codes.matching_step(user.totp_secret, code, user.totp_last_step)
        if step is not None:
            user.totp_last_step = step
            user.save(update_fields=["totp_last_step"])
            return user
        hashed = authenticator_codes.hash_recovery_code(code)
        if hashed in user.recovery_codes:
            user.recovery_codes = [item for item in user.recovery_codes if item != hashed]
            user.save(update_fields=["recovery_codes"])
            return user
    return None


@router.post("/verify/", response={200: UserOut, 400: ErrorOut, 401: ErrorOut})
def verify_login(request, payload: CodeIn):
    pending = request.session.get(PENDING_KEY)
    if not pending or pending["expires"] < time.time():
        request.session.pop(PENDING_KEY, None)
        return _error(401, "TWO_FACTOR_EXPIRED", "Sign in again")
    user = _use_code(pending["user_id"], payload.code)
    if user is None:
        pending["attempts"] += 1
        if pending["attempts"] >= MAX_ATTEMPTS:
            # Guessing codes needs the password again.
            request.session.pop(PENDING_KEY, None)
            return _error(401, "TOO_MANY_ATTEMPTS", "Too many wrong codes, sign in again")
        request.session[PENDING_KEY] = pending
        return _error(400, "INVALID_CODE", "Invalid code")
    request.session.pop(PENDING_KEY, None)
    login(request, user, backend=pending["backend"])
    return 200, user


@router.get("/status/", response={200: TwoFactorStatusOut, 401: ErrorOut})
def status(request):
    if not request.user.is_authenticated:
        return _unauthorized()
    user = request.user
    return 200, {
        "enabled": user.two_factor_enabled,
        "recovery_codes_left": len(user.recovery_codes) if user.two_factor_enabled else 0,
    }


@router.post("/setup/", response={200: TwoFactorSetupOut, 401: ErrorOut, 409: ErrorOut})
def setup(request):
    if not request.user.is_authenticated:
        return _unauthorized()
    if request.user.two_factor_enabled:
        return _error(409, "TWO_FACTOR_ALREADY_ENABLED", "Already on")
    # Saved on the account only after the first code works (enable/).
    secret = authenticator_codes.new_secret()
    request.session[SETUP_KEY] = secret
    uri = authenticator_codes.provisioning_uri(secret, request.user.email)
    qr = segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#000", light="#fff")
    return 200, {"secret": secret, "otpauth_uri": uri, "qr_svg": qr}


@router.post(
    "/enable/", response={200: RecoveryCodesOut, 400: ErrorOut, 401: ErrorOut, 409: ErrorOut}
)
@transaction.atomic
def enable(request, payload: CodeIn):
    if not request.user.is_authenticated:
        return _unauthorized()
    secret = request.session.get(SETUP_KEY)
    if not secret:
        return _error(400, "TWO_FACTOR_SETUP_REQUIRED", "Start the setup again")
    user = User.objects.select_for_update().get(pk=request.user.pk)
    if user.two_factor_enabled:
        return _error(409, "TWO_FACTOR_ALREADY_ENABLED", "Already on")
    step = authenticator_codes.matching_step(secret, payload.code)
    if step is None:
        return _error(400, "INVALID_CODE", "Invalid code")
    codes = authenticator_codes.new_recovery_codes()
    user.totp_secret = secret
    user.totp_last_step = step
    user.recovery_codes = [authenticator_codes.hash_recovery_code(code) for code in codes]
    user.save(update_fields=["totp_secret", "totp_last_step", "recovery_codes"])
    request.session.pop(SETUP_KEY, None)
    # Shown once: only their hashes are stored.
    return 200, {"recovery_codes": codes}


@router.post("/disable/", response={204: None, 400: ErrorOut, 401: ErrorOut, 409: ErrorOut})
def disable(request, payload: DisableTwoFactorIn):
    if not request.user.is_authenticated:
        return _unauthorized()
    user = request.user
    if not user.two_factor_enabled:
        return _error(409, "TWO_FACTOR_NOT_ENABLED", "Already off")
    if user.has_usable_password() and not user.check_password(payload.password):
        return _error(400, "INVALID_PASSWORD", "Wrong password")
    if _use_code(user.pk, payload.code) is None:
        return _error(400, "INVALID_CODE", "Invalid code")
    User.objects.filter(pk=user.pk).update(totp_secret="", totp_last_step=None, recovery_codes=[])
    return 204, None
