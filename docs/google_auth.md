# Sign in with Google (OAuth 2.0)

Minor module (User Management, "Remote authentication with OAuth 2.0"). Users can sign in with their Google account instead of creating a password. The result is the same Django session cookie as a normal login, so the rest of the app (REST, WebSockets) does not change.

## Setup (once per team)

1. Open the [Google Cloud console](https://console.cloud.google.com/), create a project, and configure the **OAuth consent screen** (type *External*, app name, support email). While it is in *Testing*, add the Google accounts of the team and the evaluators as **test users**.
2. **APIs & Services > Credentials > Create credentials > OAuth client ID**, type **Web application**.
3. **Authorized redirect URIs**: add exactly
   ```
   https://localhost:8443/api/auth/google/callback/
   https://<HOST_IP>.nip.io:8443/api/auth/google/callback/
   ```
   The second line is for other computers; `make up` prints `HOST_IP` (e.g. `https://10.12.19.3.nip.io:8443/api/auth/google/callback/`). Add it again whenever the IP changes.
4. Put the **Client ID** in `.env`:
   ```
   GOOGLE_CLIENT_ID=1234-abc.apps.googleusercontent.com
   ```
5. Run `make up`, then store the **Client secret** in Vault (never in `.env`):
   ```bash
   make google-secret
   ```
   It persists in Vault's `vault_data` volume across restarts (only `make fclean` clears it).

Never commit the client secret: it only lives in Vault.

**Other computers:** Google only accepts `localhost` or a public domain as redirect URI, not a private IP such as `https://10.12.19.3:8443`. So when someone opens the game by IP and clicks "Continue with Google", `start/` first moves them to `https://<HOST_IP>.nip.io:8443` ([nip.io](https://nip.io) is a public DNS name that resolves to that IP) and the flow continues there. Requirements: the nip.io redirect URI above is registered, and the other computer can resolve public DNS (internet access). They will see the self-signed certificate warning once more for the new name.

## How it works

```
Browser                      Django (/api/auth/google/)                 Google
   | click "Continue with Google"                                           |
   |--- GET start/ ------------->| state, nonce, PKCE verifier -> session    |
   |<-- 302 accounts.google.com -|                                          |
   |------------------------------- user picks an account ----------------->|
   |<-- 302 callback/?code&state -------------------------------------------|
   |--- GET callback/ ---------->| checks state                             |
   |                             |--- POST code + secret + verifier ------->|
   |                             |<-- ID token (sub, email, verified) ------|
   |                             | checks claims, finds or creates the user |
   |<-- 302 / (session cookie) --|                                          |
```

- **state** (CSRF protection), **nonce** (replay protection) and **PKCE** (S256) are random per attempt and kept in the server session.
- The code is exchanged server to server, over TLS and with the client secret, so the ID token comes straight from Google (OpenID Connect Core 3.1.3.7). Its claims are checked: issuer, audience (our client ID), expiry, nonce, and `email_verified`.
- **Which account:** first by Google ID (`sub`). If none, an existing account with the same verified email is linked (it keeps its password too). Otherwise a new account is created: the username comes from the Google first name (letters and numbers, 3-12 characters, a number is added if taken) and it has **no password**.
- Errors send the browser to `/?auth_error=<CODE>`; the sign-in page shows the message in the current language.

| Code | When |
|---|---|
| `GOOGLE_NOT_CONFIGURED` | `GOOGLE_CLIENT_ID` or `GOOGLE_CLIENT_SECRET` is empty |
| `GOOGLE_CANCELLED` | The user pressed Cancel on Google's page |
| `GOOGLE_FAILED` | Wrong state, failed code exchange or invalid token |
| `GOOGLE_EMAIL_UNVERIFIED` | The Google email is not verified |
| `GOOGLE_EMAIL_TAKEN` | The email is already linked to a different Google account |

**GDPR:** accounts without a password can delete themselves with the confirmation checkbox only (they are already signed in). The data export includes `has_password` and `google_account_id`.

## Files

| File | What |
|---|---|
| [backend/apps/accounts/google.py](../backend/apps/accounts/google.py) | `GET /api/auth/google/start/` and `GET /api/auth/google/callback/` |
| [backend/apps/accounts/models.py](../backend/apps/accounts/models.py) | `User.google_sub` (migration `0003_user_google_sub`) |
| [backend/config/settings.py](../backend/config/settings.py) | `GOOGLE_CLIENT_ID` from `.env`, `GOOGLE_CLIENT_SECRET` from `/run/secrets/google_client_secret` (Vault) |
| [backend/config/urls.py](../backend/config/urls.py) | Mounts the router at `/api/auth/google/` |
| [backend/apps/accounts/test_google.py](../backend/apps/accounts/test_google.py) | Tests (Google is mocked) |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | **Continue with Google** button and `auth_error` message |
| [frontend/src/Account.tsx](../frontend/src/Account.tsx) | No password field when deleting a Google-only account |

## How to verify (evaluation)

1. Open `https://localhost:8443`, press **Continue with Google**, pick an account: you land in the lobby, signed in.
2. Open the account menu > **My account and data**: the email is the Google one; the delete form asks for no password.
3. Sign out and sign in with Google again: same account, no duplicate.
4. Press **Continue with Google** and cancel on Google's page: back on the sign-in page with "Google sign-in was cancelled."

   The message follows the selected language; here, Spanish:

   ![Sign-in page after cancelling on Google's page](.img/google_doc/login_cancelled_es.png)

5. Tests: `docker compose exec backend python manage.py test apps.accounts`.
