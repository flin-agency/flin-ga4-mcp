from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import os
import stat
import tempfile

from .config import Settings, load_settings, resolve_token_path
from .manual_login import GoogleLogin

_google_login = GoogleLogin()


GA4_SCOPES = (
    "https://www.googleapis.com/auth/analytics.readonly",
)
MAX_TOKEN_BYTES = 128 * 1024


class AuthenticationError(RuntimeError):
    """Raised when credential loading or refresh fails."""


class AuthenticationRequiredError(AuthenticationError):
    """Raised when interactive OAuth is required to continue."""


def _load_token_info(token_path: Path) -> dict[str, Any]:
    try:
        _validate_token_dir(token_path.parent)
        if token_path.is_symlink():
            raise AuthenticationError("Refusing to read a symlinked token file.")
        # Check the opened file, not just its path; nonblocking mode also prevents
        # a substituted FIFO from hanging the server before it can be rejected.
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(token_path, flags)
        try:
            token_stat = os.fstat(fd)
            if not stat.S_ISREG(token_stat.st_mode) or token_stat.st_nlink != 1:
                raise AuthenticationError("Token storage must be a regular, unshared file.")
            if os.name != "nt" and (
                token_stat.st_uid != os.getuid() or token_stat.st_mode & 0o077
            ):
                raise AuthenticationError("Token files must be owned by you with owner-only permissions (0600).")
            with os.fdopen(fd, "rb", closefd=False) as handle:
                raw = handle.read(MAX_TOKEN_BYTES + 1)
        finally:
            os.close(fd)
        if len(raw) > MAX_TOKEN_BYTES:
            raise AuthenticationError("Token file exceeds the supported size.")
        info = json.loads(raw.decode("utf-8"))
        if not isinstance(info, dict):
            raise AuthenticationError("Token file must contain a JSON object.")
        return info
    except FileNotFoundError as exc:
        raise AuthenticationRequiredError("No token file found.") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AuthenticationError("Token file is not valid JSON.") from exc
    except OSError as exc:
        raise AuthenticationError("Cannot securely read the token file. Check storage permissions.") from exc


def _build_credentials_from_info(
    info: dict[str, Any], scopes: tuple[str, ...]
) -> Any:
    saved_scopes = info.get("scopes")
    if not isinstance(saved_scopes, list) or saved_scopes != list(scopes):
        raise AuthenticationError("Stored credentials must have only the Analytics read-only scope. Sign in again.")
    if info.get("universe_domain", "googleapis.com") != "googleapis.com":
        raise AuthenticationError("Stored credentials must use Google's public API domain.")
    try:
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise AuthenticationError(
            "Google auth dependencies are not installed. Install project dependencies first."
        ) from exc

    try:
        return Credentials.from_authorized_user_info(info, scopes=scopes)
    except Exception as exc:
        raise AuthenticationError("Failed to load credentials from token data.") from exc


def _refresh_credentials(credentials: Any) -> None:
    try:
        from google.auth.transport.requests import Request
    except ImportError as exc:
        raise AuthenticationError(
            "Google auth transport dependency is not installed. Install project dependencies first."
        ) from exc

    credentials.refresh(lambda **kwargs: Request()(**{"timeout": 60, **kwargs}))


def _create_installed_app_flow(settings: Settings) -> Any:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise AuthenticationError(
            "google-auth-oauthlib is not installed. Install project dependencies first."
        ) from exc

    client_config = {
        "installed": {
            "client_id": settings.client_id,
            "client_secret": settings.client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    return InstalledAppFlow.from_client_config(
        client_config, GA4_SCOPES, autogenerate_code_verifier=True,
    )


def start_google_login(account: str | None = None) -> dict[str, Any]:
    settings = load_settings()
    token_path = resolve_token_path(settings=settings, account=account)
    _ensure_private_token_dir(token_path)

    def persist(credentials: Any) -> None:
        granted = credentials.granted_scopes or credentials.scopes or []
        if set(GA4_SCOPES) != set(granted):
            raise AuthenticationRequiredError("Required permissions were not granted.")
        save_credentials(credentials, token_path)

    return _google_login.start(
        flow=_create_installed_app_flow(settings),
        port=settings.oauth_port,
        account=account.strip() if account is not None else "default",
        account_key=str(token_path.resolve()).casefold(),
        store=persist,
    )


def google_login_status(login_id: str) -> dict[str, Any]:
    return _google_login.status(login_id)


def _run_installed_app_flow(settings: Settings) -> Any:
    # Direct, explicitly interactive Python callers can copy the link from a terminal.
    # The MCP server only uses the non-blocking start and status entry points above.
    flow = _create_installed_app_flow(settings)
    return flow.run_local_server(
        host="127.0.0.1",
        port=settings.oauth_port,
        timeout_seconds=180,
        open_browser=False,
        access_type="offline",
        prompt="consent select_account",
        authorization_prompt_message="Open this Google sign-in URL on this computer: {url}",
        success_message=(
            "Google Analytics 4 authorization complete. You can close this tab and return to Claude Desktop."
        ),
    )


def _validate_token_dir(token_dir: Path) -> None:
    if token_dir.is_symlink():
        raise AuthenticationError(
            "Refusing to store credentials in a symlinked directory."
        )

    directory_stat = token_dir.lstat()
    if not stat.S_ISDIR(directory_stat.st_mode):
        raise AuthenticationError("Token storage must be a regular directory.")
    if os.name != "nt":
        # Never chmod a caller-provided existing directory. It may be shared
        # with other applications; only newly created storage is private by default.
        if directory_stat.st_uid != os.getuid() or directory_stat.st_mode & 0o022:
            raise AuthenticationError(
                "Token storage must be owned by the current user and must not "
                "be writable by other users. Choose a dedicated private directory."
            )


def _ensure_private_token_dir(token_path: Path) -> None:
    try:
        token_path.parent.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        pass
    _validate_token_dir(token_path.parent)


def _validate_client(info: dict[str, Any], settings: Settings) -> None:
    # Missing client IDs are rejected by Google's credential parser below.
    if "client_id" in info and info["client_id"] != settings.client_id:
        raise AuthenticationError("Stored credentials belong to another OAuth client. Sign in again.")


def _write_credentials_atomically(token_json: str, token_path: Path) -> None:
    if token_path.is_symlink():
        raise AuthenticationError(
            "Refusing to write credentials through a symlinked token path."
        )

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{token_path.name}.",
        dir=token_path.parent,
    )
    tmp_path = Path(tmp_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)

        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token_json)
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(tmp_path, token_path)
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass


def save_credentials(credentials: Any, token_path: Path) -> None:
    _ensure_private_token_dir(token_path)
    _write_credentials_atomically(credentials.to_json(), token_path)


def get_credentials(
    *,
    settings: Settings | None = None,
    account: str | None = None,
    interactive: bool = False,
) -> Any:
    resolved_settings = settings or load_settings()
    token_path = resolve_token_path(settings=resolved_settings, account=account)

    try:
        info = _load_token_info(token_path)
    except AuthenticationRequiredError:
        if not interactive:
            raise
        credentials = _run_installed_app_flow(resolved_settings)
        save_credentials(credentials, token_path)
        return credentials

    _validate_client(info, resolved_settings)
    credentials = _build_credentials_from_info(info, GA4_SCOPES)

    if getattr(credentials, "valid", False):
        return credentials

    if getattr(credentials, "expired", False) and getattr(
        credentials, "refresh_token", None
    ):
        try:
            _refresh_credentials(credentials)
        except Exception as exc:
            if not interactive:
                raise AuthenticationRequiredError(
                    "Stored credentials could not be refreshed and interactive OAuth is required."
                ) from exc
            credentials = _run_installed_app_flow(resolved_settings)

        save_credentials(credentials, token_path)
        return credentials

    if not interactive:
        raise AuthenticationRequiredError(
            "Interactive OAuth is required to obtain Google Analytics 4 credentials."
        )

    credentials = _run_installed_app_flow(resolved_settings)
    save_credentials(credentials, token_path)
    return credentials


def describe_auth_state(
    *,
    settings: Settings | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    resolved_settings = settings or load_settings()
    token_path = resolve_token_path(settings=resolved_settings, account=account)

    if not token_path.exists() and not token_path.is_symlink():
        return {
            "status": "oauth_required",
            "has_token_file": False,
        }

    try:
        info = _load_token_info(token_path)
        _validate_client(info, resolved_settings)
        credentials = _build_credentials_from_info(info, GA4_SCOPES)
    except AuthenticationError as exc:
        return {
            "status": "invalid_token_file",
            "has_token_file": True,
            "error": str(exc),
        }

    if getattr(credentials, "valid", False):
        status = "ready"
    elif getattr(credentials, "expired", False) and getattr(
        credentials, "refresh_token", None
    ):
        status = "refreshable"
    else:
        status = "oauth_required"

    return {
        "status": status,
        "has_token_file": True,
    }
