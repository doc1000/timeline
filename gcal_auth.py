"""Google Calendar OAuth token storage and refresh (system keyring)."""

from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from base64 import urlsafe_b64encode
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import keyring

PROJECT_ROOT = Path(__file__).resolve().parent

KEYRING_SERVICE = "timeline-gcal"
KEYRING_USER = "google-calendar-oauth"
SCOPES = "https://www.googleapis.com/auth/calendar"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EXPIRY_SKEW_SEC = 60


@dataclass(frozen=True)
class OAuthClients:
    desktop_id: str | None = None
    desktop_secret: str | None = None
    web_id: str | None = None
    web_secret: str | None = None

    def default_client_id(self) -> str | None:
        return self.desktop_id or self.web_id

    def secret_for(self, client_id: str) -> str | None:
        if client_id and client_id == self.desktop_id:
            return self.desktop_secret
        if client_id and client_id == self.web_id:
            return self.web_secret
        return None


_oauth_clients: OAuthClients | None = None


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def _load_from_installed_json() -> OAuthClients:
    for path in sorted(PROJECT_ROOT.glob("client_secret_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        block = data.get("installed") or data.get("web") or {}
        cid = block.get("client_id")
        secret = block.get("client_secret")
        if not cid:
            continue
        if data.get("installed"):
            return OAuthClients(desktop_id=cid, desktop_secret=secret)
        return OAuthClients(web_id=cid, web_secret=secret)
    return OAuthClients()


def load_oauth_clients() -> OAuthClients:
    global _oauth_clients
    if _oauth_clients is not None:
        return _oauth_clients
    env = _parse_env_file(PROJECT_ROOT / ".env")
    desktop_id = env.get("Google_Client_Id_desktop") or env.get("GOOGLE_CLIENT_ID_DESKTOP")
    desktop_secret = env.get("Google_Client_Secret_desktop") or env.get("GOOGLE_CLIENT_SECRET_DESKTOP")
    web_id = env.get("Google_Client_Id_webapp") or env.get("GOOGLE_CLIENT_ID_WEBAPP")
    web_secret = env.get("Google_Client_Secret_webapp") or env.get("GOOGLE_CLIENT_SECRET_WEBAPP")
    if desktop_id or web_id:
        _oauth_clients = OAuthClients(
            desktop_id=desktop_id or None,
            desktop_secret=desktop_secret or None,
            web_id=web_id or None,
            web_secret=web_secret or None,
        )
    else:
        _oauth_clients = _load_from_installed_json()
    return _oauth_clients


def resolve_client_id(preferred: str | None) -> str:
    preferred = (preferred or "").strip()
    if preferred:
        return preferred
    clients = load_oauth_clients()
    default = clients.default_client_id()
    if default:
        return default
    stored = get_stored_client_id()
    if stored:
        return stored
    raise RuntimeError("client_id required (set in .env or paste in the app)")


def _token_client_fields(client_id: str) -> dict[str, str]:
    fields: dict[str, str] = {"client_id": client_id}
    secret = load_oauth_clients().secret_for(client_id)
    if secret:
        fields["client_secret"] = secret
    return fields


@dataclass
class TokenBundle:
    client_id: str
    access_token: str
    refresh_token: str
    expires_at: float  # unix seconds

    def is_access_valid(self) -> bool:
        return bool(self.access_token) and time.time() < (self.expires_at - EXPIRY_SKEW_SEC)


def _load_raw() -> dict[str, Any] | None:
    raw = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def load_tokens() -> TokenBundle | None:
    data = _load_raw()
    if not data:
        return None
    try:
        return TokenBundle(
            client_id=data["client_id"],
            access_token=data.get("access_token") or "",
            refresh_token=data.get("refresh_token") or "",
            expires_at=float(data.get("expires_at") or 0),
        )
    except (KeyError, TypeError, ValueError):
        return None


def save_tokens(bundle: TokenBundle) -> None:
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, json.dumps(asdict(bundle)))


def clear_tokens() -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except keyring.errors.PasswordDeleteError:
        pass


def save_client_id(client_id: str) -> None:
    bundle = load_tokens()
    if bundle:
        bundle.client_id = client_id
        save_tokens(bundle)
        return
    save_tokens(
        TokenBundle(
            client_id=client_id,
            access_token="",
            refresh_token="",
            expires_at=0,
        )
    )


def get_stored_client_id() -> str | None:
    bundle = load_tokens()
    return bundle.client_id if bundle and bundle.client_id else None


def pkce_pair() -> tuple[str, str]:
    verifier = urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    challenge = urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    return verifier, challenge


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    force_consent: bool = False,
) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent" if force_consent else "select_account",
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(params)}"


def _post_token(body: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(body).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Token request failed ({e.code}): {detail}") from e


def exchange_code(
    *,
    client_id: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> TokenBundle:
    body = {
        **_token_client_fields(client_id),
        "code": code,
        "code_verifier": code_verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }
    payload = _post_token(body)
    refresh = payload.get("refresh_token") or ""
    existing = load_tokens()
    if not refresh and existing:
        refresh = existing.refresh_token
    if not refresh:
        raise RuntimeError("No refresh token returned; try signing in again with consent.")
    expires_in = int(payload.get("expires_in") or 3600)
    return TokenBundle(
        client_id=client_id,
        access_token=payload["access_token"],
        refresh_token=refresh,
        expires_at=time.time() + expires_in,
    )


def refresh_access_token(bundle: TokenBundle) -> TokenBundle:
    if not bundle.refresh_token:
        raise RuntimeError("No refresh token stored.")
    try:
        payload = _post_token(
            {
                **_token_client_fields(bundle.client_id),
                "refresh_token": bundle.refresh_token,
                "grant_type": "refresh_token",
            }
        )
    except RuntimeError as e:
        if "invalid_grant" in str(e).lower():
            clear_tokens()
        raise
    expires_in = int(payload.get("expires_in") or 3600)
    bundle.access_token = payload["access_token"]
    bundle.expires_at = time.time() + expires_in
    if payload.get("refresh_token"):
        bundle.refresh_token = payload["refresh_token"]
    save_tokens(bundle)
    return bundle


def get_valid_access_token() -> str:
    bundle = load_tokens()
    if not bundle:
        raise RuntimeError("Not connected.")
    if not bundle.refresh_token:
        raise RuntimeError("Not connected.")
    if bundle.is_access_valid():
        return bundle.access_token
    bundle = refresh_access_token(bundle)
    return bundle.access_token
