"""Short-lived Google Desktop OAuth sessions, with no browser launch."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
from secrets import token_urlsafe
from threading import Lock, Thread
from time import monotonic
from typing import Any
from urllib.parse import parse_qs, urlsplit

LOGIN_LIFETIME = 180
_MAX_SESSIONS = 32
_MAX_PENDING = 4


@dataclass
class _Session:
    account: str
    deadline: float
    account_key: str
    status: str = "pending"


class GoogleLogin:
    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, _Session] = {}

    def start(
        self, *, flow: Any, port: int, account: str, account_key: str, store: Callable[[Any], None]
    ) -> dict[str, Any]:
        with self._lock:
            now = monotonic()
            self._sessions = {
                key: val for key, val in self._sessions.items()
                if val.status == "pending" or val.deadline + LOGIN_LIFETIME > now
            }
            if any(s.status == "pending" and s.account_key == account_key for s in self._sessions.values()):
                raise ValueError("A sign-in for this alias is already pending.")
            if (len(self._sessions) >= _MAX_SESSIONS or
                    sum(s.status == "pending" for s in self._sessions.values()) >= _MAX_PENDING):
                raise ValueError("Too many recent sign-ins; wait before starting another.")
            login_id = token_urlsafe(24)
            session = self._sessions[login_id] = _Session(account, now + LOGIN_LIFETIME, account_key)

        callback: tuple[str, str] | None = None
        expected_state = token_urlsafe(32)
        expected_host = ""
        manager = self

        class Callback(BaseHTTPRequestHandler):
            def setup(self) -> None:
                self.request.settimeout(2)
                super().setup()

            def log_message(self, format: str, *args: Any) -> None:
                # Standard server access logs include authorization codes.
                pass

            def do_GET(self) -> None:
                nonlocal callback
                if monotonic() >= session.deadline:
                    self.respond(410, "This sign-in expired. Start a new sign-in.")
                    return
                if self.headers.get("Host") != expected_host or len(self.path) > 8192:
                    self.respond(400, "Invalid sign-in callback.")
                    return
                try:
                    parts = urlsplit(self.path)
                    query = parse_qs(parts.query, max_num_fields=24)
                    states = query.get("state", [])
                    if (
                        parts.path != "/" or parts.netloc or len(states) != 1
                        or not states[0].isascii() or not compare_digest(states[0], expected_state)
                    ):
                        raise ValueError
                    codes, errors = query.get("code", []), query.get("error", [])
                    if len(errors) == 1 and not codes:
                        callback = ("denied", "")
                    elif len(codes) == 1 and not errors:
                        callback = ("exchange", codes[0])
                    else:
                        raise ValueError
                except ValueError:
                    self.respond(400, "Invalid sign-in callback.")
                    return
                self.respond(200, "Return to your MCP client to check Google sign-in status.")

            def respond(self, status: int, message: str) -> None:
                body = message.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

        def finish(server: HTTPServer) -> None:
            status = "expired"
            try:
                with server:
                    while callback is None and monotonic() < session.deadline:
                        server.timeout = min(1.0, max(0.0, session.deadline - monotonic()))
                        server.handle_request()
                if callback is not None:
                    status, code = callback
                    if status == "exchange":
                        flow.fetch_token(code=code, timeout=30)
                        store(flow.credentials)
                        status = "authenticated"
            except Exception:
                status = "failed"
            finally:
                with manager._lock:
                    session.status = status

        server = None
        try:
            server = HTTPServer(("127.0.0.1", port), Callback)
            expected_host = f"127.0.0.1:{server.server_port}"
            flow.redirect_uri = f"http://{expected_host}/"
            url, _state = flow.authorization_url(
                state=expected_state, access_type="offline", prompt="consent select_account"
            )
            parts = urlsplit(url)
            if (parts.scheme, parts.netloc) != ("https", "accounts.google.com"):
                raise ValueError("Unexpected OAuth authorization endpoint.")
            Thread(target=finish, args=(server,), daemon=True).start()
        except Exception:
            if server is not None:
                server.server_close()
            with self._lock:
                self._sessions.pop(login_id, None)
            raise
        return {
            "ok": True, "status": "pending", "login_id": login_id, "account": account,
            "authorization_url": url, "expires_in": LOGIN_LIFETIME,
            "next_step": (
                "Show this link only to the user. Open it in a browser on this same computer, "
                "choose the intended Google account, then call google_login_status."
            ),
        }

    def status(self, login_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(login_id)
            if session is None or (
                session.status != "pending" and monotonic() >= session.deadline + LOGIN_LIFETIME
            ):
                return {"ok": False, "status": "unknown_login"}
            return {
                "ok": session.status in {"pending", "authenticated"},
                "status": session.status, "account": session.account,
            }
