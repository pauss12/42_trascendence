# Two-step verification (2FA)

Minor module (User Management, "Implement a complete 2FA (Two-Factor Authentication) system"). Besides the password (or Google), signing in asks for a 6-digit code from an authenticator app on the phone: Google Authenticator, Microsoft Authenticator, Authy, 2FAS or any other TOTP app.

If someone steals the password, they still cannot sign in without the phone.

## How to use it

**Turn it on**

1. Sign in, open the account circle in the header and choose **My account and data** (`/account`).
2. In **Two-step verification**, press **Turn on**.
3. Scan the QR code with the authenticator app. If you cannot scan it, type the key shown below the QR code into the app.
4. Type the 6-digit code the app shows and press **Confirm**.

   ![QR code and key to add the account to the app](.img/two_factor_doc/setup_qr_en.png)

5. Eight **recovery codes** appear (like `3f9a1-c07be`). Each one signs you in once if you lose your phone. They are shown only this time: write them down, then press **I have saved them**.

   ![Recovery codes shown once after turning it on](.img/two_factor_doc/recovery_codes_en.png)

**Sign in**

1. Email and password (or **Continue with Google**).
2. A second screen asks for the code: type the one the app shows now, or a recovery code.

   ![Code screen after the password](.img/two_factor_doc/login_code_en.png)

**Turn it off**

In **My account and data**, type your password (accounts created with Google have none) and a code from the app (or a recovery code), then press **Turn off**.

![Two-step verification on, for an account created with Google (no password field)](.img/two_factor_doc/settings_on_en.png)

## How it works

```
Phone (authenticator app)                     Server
   secret (shared once, by the QR code)          same secret, in the database
   code = HMAC-SHA1(secret, time / 30 s)         code = HMAC-SHA1(secret, time / 30 s)
              \_______ the user types it ______________/  equal -> signed in
```

- **TOTP** (RFC 6238): the app and the server compute the same code from the shared secret and the current time, so the code changes every 30 seconds and nothing is sent between the phone and the server. It is computed with the Python standard library ([authenticator_codes.py](../backend/apps/accounts/authenticator_codes.py)).
- **Clock tolerance**: the code from 30 seconds before or after is also accepted, for phones whose clock is a little off.
- **A code works only once**: the time step of the last code used is saved, so a code someone saw cannot be used again.
- **Recovery codes**: 8 random codes, stored only as SHA-256 hashes; each one is deleted when used.
- **Sign-in in two steps**: after a correct password (or Google) the user is **not** signed in yet. The server keeps "waiting for the code of user X" in the session for **5 minutes**. After **5 wrong codes** this is deleted and the password must be typed again, so codes cannot be guessed.
- **Turning it on**: the new secret stays in the session until the first code works, so a half-finished setup never locks the account.
- **GDPR**: the data export says `"two_factor_enabled": true/false`, but never the secret or the recovery codes.

## Error codes

| Code | When |
|---|---|
| `INVALID_CODE` | Wrong, expired or already used code |
| `TWO_FACTOR_EXPIRED` | More than 5 minutes since the password, or no password step: sign in again |
| `TOO_MANY_ATTEMPTS` | 5 wrong codes: sign in again |
| `TWO_FACTOR_SETUP_REQUIRED` | **Confirm** without **Turn on** first (or the session expired) |
| `TWO_FACTOR_ALREADY_ENABLED` / `TWO_FACTOR_NOT_ENABLED` | Turning it on twice, or off when it is off |
| `INVALID_PASSWORD` | Wrong password when turning it off |

## API

| Request | Answer |
|---|---|
| `POST /api/auth/login/` | `200` user (no 2FA) or `202 {"two_factor_required": true}` (2FA on, not signed in yet) |
| `GET /api/auth/google/callback/` | Redirects to `/?two_factor=1` when the account has 2FA on |
| `POST /api/auth/2fa/verify/` `{"code"}` | `200` user, signed in |
| `GET /api/auth/2fa/status/` | `{"enabled", "recovery_codes_left"}` |
| `POST /api/auth/2fa/setup/` | `{"secret", "otpauth_uri", "qr_svg"}` |
| `POST /api/auth/2fa/enable/` `{"code"}` | `{"recovery_codes": [...]}` (shown once) |
| `POST /api/auth/2fa/disable/` `{"password", "code"}` | `204` |

## Files

| File | What |
|---|---|
| [backend/apps/accounts/authenticator_codes.py](../backend/apps/accounts/authenticator_codes.py) | Computes and checks the 6-digit codes; creates the secret and the recovery codes |
| [backend/apps/accounts/two_factor_api.py](../backend/apps/accounts/two_factor_api.py) | The `/api/auth/2fa/` endpoints and the "waiting for the code" step |
| [backend/apps/accounts/api.py](../backend/apps/accounts/api.py) | Login answers `202` when 2FA is on |
| [backend/apps/accounts/google.py](../backend/apps/accounts/google.py) | Google sign-in also asks for the code |
| [backend/apps/accounts/models.py](../backend/apps/accounts/models.py) | `totp_secret`, `totp_last_step`, `recovery_codes` (migration `0004_user_two_factor_fields`) |
| [backend/apps/accounts/test_two_factor_api.py](../backend/apps/accounts/test_two_factor_api.py) | Tests |
| `backend/pyproject.toml` | `segno`, a small pure-Python library that draws the QR code |
| [frontend/src/TwoFactorLogin.tsx](../frontend/src/TwoFactorLogin.tsx) | The code screen during sign-in |
| [frontend/src/TwoFactorSettings.tsx](../frontend/src/TwoFactorSettings.tsx) | The **Two-step verification** box on `/account` |
| `frontend/src/i18n/*.ts` | Texts and error messages in the five languages |

## How to verify (evaluation)

You need a phone with an authenticator app (Google Authenticator is free).

1. Sign in, go to **My account and data**, press **Turn on**, scan the QR code and confirm with the code: the recovery codes appear. Write down one.
2. Sign out and sign in with email and password: the code screen appears. Type a wrong code: "That code is not valid". Type the right one: you are in the lobby.

   ![Wrong code on the sign-in code screen, in Spanish](.img/two_factor_doc/login_wrong_code_es.png)
3. Sign out, sign in again and use the recovery code: you are in. On **My account and data** it says 7 recovery codes left. Using the same recovery code again fails.

   ![Signing in with a recovery code](.img/two_factor_doc/login_recovery_code_en.png)
4. Sign out, sign in and type 5 wrong codes: you are sent back to the password with "Too many wrong codes".

   ![Back to the sign-in form after 5 wrong codes](.img/two_factor_doc/too_many_attempts_en.png)
5. **Turn off** with the password and a code: signing in no longer asks for a code.
6. Tests:

   ```bash
   docker compose exec backend python manage.py test apps.accounts
   ```
