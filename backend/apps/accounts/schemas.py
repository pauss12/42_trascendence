from ninja import Schema
from pydantic import EmailStr, Field


class RegisterIn(Schema):
    username: str = Field(pattern=r"^[a-zA-Z0-9]+$", min_length=3, max_length=12)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(Schema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(Schema):
    id: int
    username: str
    email: str


class TwoFactorRequiredOut(Schema):
    two_factor_required: bool = True


class CodeIn(Schema):
    # 6-digit app code or a recovery code ("3f9a1-c07be").
    code: str = Field(min_length=1, max_length=32)


class DisableTwoFactorIn(CodeIn):
    # Empty for accounts that sign in with Google only (no password).
    password: str = Field(default="", max_length=128)


class TwoFactorStatusOut(Schema):
    enabled: bool
    recovery_codes_left: int


class TwoFactorSetupOut(Schema):
    secret: str
    otpauth_uri: str
    qr_svg: str


class RecoveryCodesOut(Schema):
    recovery_codes: list[str]


class ErrorOut(Schema):
    message: str
    code: str
