"""Time-based one-time passwords (TOTP, RFC 6238) for Google Authenticator.

The secret is shared once with the app through a QR code. After that, the app
and the server compute the same 6-digit code every 30 seconds from the secret
and the current time, so nothing is sent over the network.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

ISSUER = "Battleship"
DIGITS = 6
PERIOD = 30
RECOVERY_CODES = 8


def new_secret():
    """160 random bits, in base32 like the apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret, step):
    """The code for one 30-second time step (RFC 4226 HOTP with SHA-1)."""
    key = base64.b32decode(secret)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_step(secret, code, last_step=None, now=None):
    """The time step the code belongs to, or None if it is not valid.

    Codes from 30 seconds before or after are accepted, for clocks that are a
    little off. A step not newer than last_step is refused: each code works once.
    """
    code = code.replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = int((time.time() if now is None else now) // PERIOD)
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret, account):
    """The otpauth:// link the QR code contains."""
    label = urllib.parse.quote(f"{ISSUER}:{account}")
    query = urllib.parse.urlencode(
        {"secret": secret, "issuer": ISSUER, "digits": DIGITS, "period": PERIOD}
    )
    return f"otpauth://totp/{label}?{query}"


def _normalize(code):
    return code.strip().lower().replace("-", "").replace(" ", "")


def new_recovery_codes():
    """Single-use codes for a lost phone, like "3f9a1-c07be"."""
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = secrets.token_hex(5)
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def hash_recovery_code(code):
    # The codes are random (40 bits), so a plain SHA-256 is enough: there is
    # no dictionary to try. Only these hashes are stored.
    return hashlib.sha256(_normalize(code).encode()).hexdigest()
