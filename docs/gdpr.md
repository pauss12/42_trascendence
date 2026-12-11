# GDPR compliance

Minor module (Data and Analytics, "GDPR compliance features"). Every user can see the personal data the project keeps about them, download it in a readable format and delete their account.

| Subject requirement | Where |
|---|---|
| Allow users to request their data | **My account** page (`/account`): username, email, member since, number of matches |
| Export user data in a readable format | **Download my data**: a JSON file with the account and every match |
| Data deletion with confirmation | **Delete my account**: password + a confirmation checkbox |
| Confirmation emails for data operations | An email after downloading the data and after deleting the account |

## How to use it

1. Sign in and click your **account circle** (your initial and username) in the header. In the menu that opens, choose **My account and data** (`/account`). **Sign out** is in the same menu. The page has a **Back to lobby** button.
2. **Your data** shows what is stored about you. **Download my data** saves `battleship-my-data.json`.
3. **Delete my account**: type your password (accounts created with Google have none and skip this), tick "I understand that my account and my matches will be deleted forever", and press the button. You are signed out and back on the sign-in page.

The page is translated into the five languages and mirrored in Arabic.

## Confirmation emails

An email is sent to the account address after **Download my data** and after **Delete my account**. If the mail server fails, the operation still works and the error is logged.

To send real emails with Gmail:

1. In the Google account used to send, turn on **2-Step Verification**.
2. Create an **app password** at https://myaccount.google.com/apppasswords.
3. In `.env`, set `EMAIL_HOST_USER` to the sender address, and run `make up`.
4. Store the app password in Vault (never in `.env`) with:
   ```bash
   make email-secret
   ```

Without these two variables nothing is sent: the email is printed in `make logs s=backend`. `EMAIL_HOST` and `EMAIL_PORT` can point to another server with STARTTLS.

## What the export contains

```json
{
  "exported_at": "2026-11-28T10:00:00+00:00",
  "account": {
    "id": 3,
    "username": "player1",
    "email": "player1@example.com",
    "date_joined": "2026-11-20T18:02:11+00:00",
    "last_login": "2026-11-28T09:55:40+00:00"
  },
  "matches": [
    {
      "id": 12,
      "mode": "ai",
      "difficulty": "easy",
      "status": "FINISHED",
      "opponent": "AI",
      "result": "won",
      "finish_reason": "VICTORY",
      "shots_fired": 31
    }
  ],
  "not_included": "Your password is stored only as a salted hash and is never exported. ..."
}
```

- `opponent`: `AI`, the other player's username, or `null` while a room waits for a second player.
- `result`: `won`, `lost`, or `null` if the match is not finished.
- The password is never exported, not even its hash. Request logs are kept 7 days in the log system and deleted automatically (see [elk_logging.md](elk_logging.md)); the export says so in `not_included`.

## Deleting an account

- The password is checked again (except for accounts created with Google, which have no password and are already signed in), and the confirmation checkbox must be ticked (checked in the frontend and the backend).
- Deleting the user deletes their matches and shots (database `CASCADE`) and ends the session.
- **Blocked during a remote match**: if the user is in an unfinished remote match with a second player, deleting it would make the match vanish under the opponent. The request is refused with `ACTIVE_REMOTE_MATCH` until the match ends (win, lose or claim the timeout). Matches against the AI and rooms still waiting for a player are deleted.

## Files

| File | What it does |
|---|---|
| [backend/apps/accounts/gdpr.py](../backend/apps/accounts/gdpr.py) | `GET /api/account/data/` (export) and `POST /api/account/delete/` (deletion) |
| [backend/config/urls.py](../backend/config/urls.py) | Mounts the router at `/api/account/` |
| [backend/apps/accounts/emails.py](../backend/apps/accounts/emails.py) | Texts and sending of the confirmation emails |
| [backend/apps/accounts/test_gdpr.py](../backend/apps/accounts/test_gdpr.py) | Tests: export, password and confirmation, remote match block, deletion |
| [frontend/src/Account.tsx](../frontend/src/Account.tsx) | The **My account and data** page |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | `/account` route; renders the account menu in the header |
| [frontend/src/UserMenu.tsx](../frontend/src/UserMenu.tsx) | Account circle in the header with a dropdown: **My account and data** and **Sign out** |
| `frontend/src/i18n/*.ts` | Texts and error messages in the five languages |

## API

| Request | Answer |
|---|---|
| `GET /api/account/data/` | `200` JSON, `401` without a session. With `?download=1`, also sends the confirmation email |
| `POST /api/account/delete/` `{"password": "...", "confirm": true}` | `204` deleted and signed out |
| | `400 INVALID_PASSWORD` / `400 CONFIRMATION_REQUIRED` |
| | `409 ACTIVE_REMOTE_MATCH` |
| | `401` without a session |

## How to verify

1. Sign in, open the account circle and choose **My account and data**: the page shows your username, email, date and number of matches.
2. **Download my data**: open the file, it contains your account and matches, no password.
3. **Delete my account** with a wrong password: "Wrong password.", the account still exists.
4. Start a remote match with a second player and try to delete: the error asks you to finish it first.
5. With no remote match in progress, delete with the right password: you are signed out, and signing in again with that email fails ("Invalid email or password.").
6. Download your data and delete a test account that uses a real address: both emails arrive.
7. Tests:

   ```bash
   docker compose exec backend python manage.py test apps.accounts
   ```
