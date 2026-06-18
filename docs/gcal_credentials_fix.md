# Fixing Google Calendar credentials (Time Rings)

Use this when sign-in works but **moves, edits, or creates** fail, or when the status bar shows auth/API errors.

## Quick checks (our side)

1. **Both servers running** (from project root):
   - `python gcal_auth_server.py` → `http://127.0.0.1:5174`
   - `python -m http.server 5173` → open `http://127.0.0.1:5173/time_rings_gcal_mvp.html`
   - Or run `bash.bat` / `start_timeline.bat` if you use those.

2. **Auth server health**: visit `http://127.0.0.1:5174/health` — should return `{"ok": true}`.

3. **Token status**: visit `http://127.0.0.1:5174/api/status` — `connected` and `access_valid` should be `true` after sign-in.

4. **Logs**: `logs/gcal_auth.log` (rotating). Look for `token:`, `OAuth exchange failed`, or `invalid_grant`.

5. **App scope**: OAuth uses `https://www.googleapis.com/auth/calendar` (read/write). Read-only calendar sharing in Google Calendar can still block edits on shared calendars.

## Google Cloud Console

1. [Google Cloud Console](https://console.cloud.google.com/) → your project → **APIs & Services** → **Library** → enable **Google Calendar API**.

2. **Credentials** → OAuth 2.0 Client ID (type **Web application** recommended for this app):
   - **Authorized JavaScript origins** (must match how you open the app):
     - `http://127.0.0.1:5173`
     - `http://localhost:5173`
   - **Authorized redirect URIs** (auth server, not the static server):
     - `http://127.0.0.1:5174/oauth/callback`

3. Copy the **Client ID** into the app (Settings → Save) or set in `.env`:
   - `Google_Client_Id_desktop=....apps.googleusercontent.com`
   - If Google issued a **client secret** for a desktop/installed client, also set:
     - `Google_Client_Secret_desktop=...`
   - Alternatively place `client_secret_*.json` from Google in the project root (see `gcal_auth.py`).

4. **OAuth consent screen**: add your Google account as a **test user** if the app is in "Testing" mode.

## Common failure patterns

| Symptom | Likely cause | Fix |
|--------|----------------|-----|
| `Auth server not reachable` | `gcal_auth_server.py` not running | Start auth server on port 5174 |
| `redirect_uri_mismatch` | Redirect URI missing/wrong in Cloud Console | Add `http://127.0.0.1:5174/oauth/callback` exactly |
| `invalid_client` / exchange errors | Wrong client ID or missing secret for that client type | Match `.env` / Settings to the OAuth client; add secret if required |
| `invalid_grant` after working before | Revoked refresh token or changed client ID | Sign out in app → Sign in again (force consent) |
| `401` on calendar calls | Expired session | Sign in again; check `gcal_auth.log` for refresh errors |
| `403` / `virtualCalendarManipulation` | Holidays, Birthdays, or other Google/subscribed read-only calendars | Edit events on **Primary** or a calendar you own; or create a new event instead |
| `403` on PATCH/POST (other) | Calendar API disabled or read-only access | Enable API; use a calendar you can edit |
| Edits “snap” to wrong time | Old UTC-only payloads | App now sends local `dateTime` + `timeZone`; reload after update |
| All-day events won’t drag | API uses `date`, not `dateTime` | Use **Add / Edit** tab to set a timed start/end |

## Clean re-auth (recommended reset)

1. In the app: **Sign out** (clears keyring tokens).
2. Optional: clear browser `localStorage` key `gcal_client_id` if you changed OAuth clients.
3. Confirm `.env` / Settings Client ID matches the Cloud Console **Web** (or desktop) client you configured.
4. **Sign in** again (uses consent; watch `logs/gcal_auth.log` for `oauth/callback success`).
5. **Refresh** events and try **Add / Edit** or **±15 min** on a timed event.

## Verify write access

1. Select a normal timed event (not all-day).
2. Use **+15 min** or edit in **Add / Edit** → **Create / Edit**.
3. If it fails, read the full message in the status ribbon — it includes the Google API status and body snippet.

Our code paths for writes: form save (`PATCH`/`POST`), dock nudge buttons (`PATCH`), and drag on the ring (`PATCH`). All require a valid access token from `GET http://127.0.0.1:5174/api/token`.
