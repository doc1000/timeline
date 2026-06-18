#!/usr/bin/env python3
"""Local OAuth helper: stores Google Calendar tokens in the OS keyring."""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import gcal_auth

PROJECT_ROOT = Path(__file__).resolve().parent
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "gcal_auth.log"
LOG_MAX_BYTES = 512 * 1024
LOG_BACKUP_COUNT = 3

HOST = "127.0.0.1"
PORT = 5174
REDIRECT_URI = f"http://{HOST}:{PORT}/oauth/callback"
APP_RETURN_URL = "http://127.0.0.1:5173/time_rings_gcal_mvp.html"
ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
}

_pending: dict[str, dict] = {}


def _setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(exist_ok=True)
    logger = logging.getLogger("timeline.gcal_auth")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


_logger = _setup_logger()


def _log(msg: str) -> None:
    _logger.info(msg)


def _cors_origin(handler: BaseHTTPRequestHandler) -> str | None:
    origin = handler.headers.get("Origin")
    if origin in ALLOWED_ORIGINS:
        return origin
    return None


def _send_json(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    origin = _cors_origin(handler)
    if origin:
        handler.send_header("Access-Control-Allow-Origin", origin)
        handler.send_header("Vary", "Origin")
    handler.end_headers()
    handler.wfile.write(body)


def _client_id_suffix(client_id: str) -> str:
    return client_id[-20:] if len(client_id) > 20 else client_id


class AuthHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        _log(f"{self.address_string()} - {fmt % args}")

    def do_OPTIONS(self) -> None:
        origin = _cors_origin(self)
        self.send_response(204)
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Vary", "Origin")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            _send_json(self, 200, {"ok": True})
            return

        if path == "/api/config":
            clients = gcal_auth.load_oauth_clients()
            client_id = clients.default_client_id() or gcal_auth.get_stored_client_id()
            _send_json(
                self,
                200,
                {
                    "client_id": client_id,
                    "redirect_uri": REDIRECT_URI,
                    "has_desktop": bool(clients.desktop_id),
                    "has_web": bool(clients.web_id),
                },
            )
            return

        if path == "/api/status":
            bundle = gcal_auth.load_tokens()
            connected = bool(bundle and bundle.refresh_token)
            _send_json(
                self,
                200,
                {
                    "connected": connected,
                    "client_id_set": bool(gcal_auth.get_stored_client_id()),
                    "access_valid": bool(bundle and bundle.is_access_valid()),
                },
            )
            return

        if path == "/api/token":
            try:
                token = gcal_auth.get_valid_access_token()
            except RuntimeError as e:
                _log(f"token: {e}")
                _send_json(self, 401, {"error": str(e)})
                return
            _send_json(self, 200, {"access_token": token})
            return

        if path == "/oauth/start":
            qs = parse_qs(parsed.query)
            raw_id = (qs.get("client_id") or [""])[0].strip()
            try:
                client_id = gcal_auth.resolve_client_id(raw_id or None)
            except RuntimeError as e:
                _log(f"oauth/start: {e}")
                _send_json(self, 400, {"error": str(e)})
                return
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            has_secret = bool(gcal_auth.load_oauth_clients().secret_for(client_id))
            _log(
                f"oauth/start client=...{_client_id_suffix(client_id)} "
                f"force={force} secret={'yes' if has_secret else 'no'}"
            )
            gcal_auth.save_client_id(client_id)
            verifier, challenge = gcal_auth.pkce_pair()
            state = secrets.token_urlsafe(24)
            _pending[state] = {
                "code_verifier": verifier,
                "client_id": client_id,
                "created_at": time.time(),
            }
            url = gcal_auth.build_authorize_url(
                client_id=client_id,
                redirect_uri=REDIRECT_URI,
                state=state,
                code_challenge=challenge,
                force_consent=force,
            )
            self.send_response(302)
            self.send_header("Location", url)
            self.end_headers()
            return

        if path == "/oauth/callback":
            qs = parse_qs(parsed.query)
            err = (qs.get("error") or [None])[0]
            if err:
                _log(f"oauth/callback error from Google: {err}")
                self.send_response(302)
                self.send_header("Location", f"{APP_RETURN_URL}?auth=error&reason={err}")
                self.end_headers()
                return
            code = (qs.get("code") or [""])[0]
            state = (qs.get("state") or [""])[0]
            pending = _pending.pop(state, None)
            if not pending or not code:
                _log("oauth/callback invalid_state (missing code or expired session)")
                self.send_response(302)
                self.send_header("Location", f"{APP_RETURN_URL}?auth=error&reason=invalid_state")
                self.end_headers()
                return
            _log(f"oauth/callback exchanging code for ...{_client_id_suffix(pending['client_id'])}")
            try:
                bundle = gcal_auth.exchange_code(
                    client_id=pending["client_id"],
                    code=code,
                    redirect_uri=REDIRECT_URI,
                    code_verifier=pending["code_verifier"],
                )
                gcal_auth.save_tokens(bundle)
                _log("oauth/callback success — tokens saved to keyring")
            except RuntimeError as e:
                _log(f"OAuth exchange failed: {e}")
                self.send_response(302)
                self.send_header("Location", f"{APP_RETURN_URL}?auth=error&reason=exchange")
                self.end_headers()
                return
            self.send_response(302)
            self.send_header("Location", f"{APP_RETURN_URL}?auth=ok")
            self.end_headers()
            return

        _send_json(self, 404, {"error": "not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            _send_json(self, 400, {"error": "invalid json"})
            return

        if parsed.path == "/api/client-id":
            client_id = str(body.get("client_id") or "").strip()
            if not client_id:
                _send_json(self, 400, {"error": "client_id required"})
                return
            gcal_auth.save_client_id(client_id)
            _send_json(self, 200, {"ok": True})
            return

        if parsed.path == "/api/logout":
            gcal_auth.clear_tokens()
            _log("logout — keyring tokens cleared")
            _send_json(self, 200, {"ok": True})
            return

        _send_json(self, 404, {"error": "not found"})


def main() -> None:
    clients = gcal_auth.load_oauth_clients()
    default = clients.default_client_id()
    server = ThreadingHTTPServer((HOST, PORT), AuthHandler)
    _log(f"Calendar auth server pid={os.getpid()} on http://{HOST}:{PORT}")
    _log(f"Log file: {LOG_FILE} (max {LOG_MAX_BYTES // 1024} KiB, {LOG_BACKUP_COUNT} backups)")
    _log(f"Redirect URI (Desktop/Web): {REDIRECT_URI}")
    if default:
        _log(f"Default client from .env: ...{_client_id_suffix(default)}")
    else:
        _log("No .env client id — paste Client ID in the app or add Google_Client_Id_desktop to .env")
    server.serve_forever()


if __name__ == "__main__":
    main()
