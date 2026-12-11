from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from ninja import Router

from .schemas import (
    ErrorOut,
    LoginIn,
    RegisterIn,
    TwoFactorRequiredOut,
    UserOut,
)
from .two_factor_api import PENDING_KEY, start_pending_login

User = get_user_model()

router = Router()

# Django password validator codes, uppercased, that the frontend translates.
PASSWORD_ERROR_CODES = {
    "PASSWORD_TOO_SHORT",
    "PASSWORD_TOO_COMMON",
    "PASSWORD_ENTIRELY_NUMERIC",
    "PASSWORD_TOO_SIMILAR",
}


@router.get("/csrf/")
def csrf_token(request):
    return JsonResponse({"token": get_token(request)}, headers={"Cache-Control": "no-store"})


@router.post("/register/", response={201: UserOut, 400: ErrorOut, 409: ErrorOut})
def register(request, payload: RegisterIn):
    email = payload.email.lower()

    if User.objects.filter(username=payload.username).exists():
        return 409, ErrorOut(message="Username already exists", code="USERNAME_TAKEN")
    if User.objects.filter(email=email).exists():
        return 409, ErrorOut(message="Email already exists", code="EMAIL_TAKEN")

    try:
        validate_password(
            payload.password,
            user=User(username=payload.username, email=email),
        )
    except ValidationError as exc:
        reason = (exc.error_list[0].code or "").upper()
        code = reason if reason in PASSWORD_ERROR_CODES else "WEAK_PASSWORD"
        return 400, ErrorOut(message=exc.messages[0], code=code)

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=payload.username,
                email=email,
                password=payload.password,
            )
    except IntegrityError:
        return 409, ErrorOut(message="Username or email already exists", code="ACCOUNT_TAKEN")

    login(request, user)
    return 201, user


@router.post("/login/", response={200: UserOut, 202: TwoFactorRequiredOut, 401: ErrorOut})
def login_user(request, payload: LoginIn):
    request.session.pop(PENDING_KEY, None)
    user = authenticate(request, email=payload.email.lower(), password=payload.password)
    if user is None:
        return 401, ErrorOut(message="Invalid credentials", code="INVALID_CREDENTIALS")
    if user.two_factor_enabled:
        # Right password, but not signed in until POST /auth/2fa/verify/.
        start_pending_login(request, user, user.backend)
        return 202, TwoFactorRequiredOut()
    login(request, user)
    return 200, user


@router.post("/logout/", response={204: None})
def logout_user(request):
    logout(request)
    return 204, None


@router.get("/me/", response={200: UserOut})
def me_user(request):
    # Not signed in is a normal answer here, not an error: 200 with null.
    # A 401 would be logged by every browser as a console error on each
    # visit to the sign-in page.
    if not request.user.is_authenticated:
        return JsonResponse(None, safe=False, headers={"Cache-Control": "no-store"})
    return 200, request.user
