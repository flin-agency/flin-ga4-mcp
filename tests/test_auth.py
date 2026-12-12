from __future__ import annotations

import os
from pathlib import Path
import stat
import json

import pytest

from flin_ga4_mcp.config import Settings
from flin_ga4_mcp import auth


@pytest.fixture(autouse=True)
def private_test_files():
    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


class FakeCredentials:
    def __init__(
        self,
        *,
        valid: bool,
        expired: bool = False,
        refresh_token: str | None = None,
        payload: dict[str, str] | None = None,
    ) -> None:
        self.valid = valid
        self.expired = expired
        self.refresh_token = refresh_token
        self.payload = payload or {"token": "serialized"}
        self.refresh_calls = 0

    def refresh(self, request: object) -> None:
        self.refresh_calls += 1
        self.valid = True
        self.expired = False

    def to_json(self) -> str:
        return json.dumps(self.payload)


def _settings(token_path: Path) -> Settings:
    return Settings(
        client_id="client-id",
        client_secret="client-secret",
        default_property_id="123456789",
        token_path=token_path,
        token_dir=token_path.parent,
        oauth_port=0,
    )


def test_get_credentials_loads_valid_credentials_from_token_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_path = tmp_path / "token.json"
    token_path.write_text('{"token":"cached"}', encoding="utf-8")
    credentials = FakeCredentials(valid=True)

    monkeypatch.setattr(
        auth,
        "_build_credentials_from_info",
        lambda info, scopes: credentials,
    )

    result = auth.get_credentials(settings=_settings(token_path), interactive=False)

    assert result is credentials


def test_get_credentials_loads_named_account_credentials_from_token_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default_token_path = tmp_path / "token.json"
    named_token_path = tmp_path / "work.json"
    default_token_path.write_text('{"token":"default"}', encoding="utf-8")
    named_token_path.write_text('{"token":"work"}', encoding="utf-8")
    credentials = FakeCredentials(valid=True)
    captured: dict[str, object] = {}

    def fake_build(info: dict[str, object], scopes: tuple[str, ...]) -> FakeCredentials:
        captured["info"] = info
        return credentials

    monkeypatch.setattr(auth, "_build_credentials_from_info", fake_build)

    result = auth.get_credentials(
        settings=_settings(default_token_path),
        account="work",
        interactive=False,
    )

    assert result is credentials
    assert captured["info"] == {"token": "work"}


def test_get_credentials_refreshes_expired_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_path = tmp_path / "token.json"
    token_path.write_text('{"token":"expired"}', encoding="utf-8")
    credentials = FakeCredentials(
        valid=False,
        expired=True,
        refresh_token="refresh-token",
        payload={"token": "refreshed"},
    )

    monkeypatch.setattr(
        auth,
        "_build_credentials_from_info",
        lambda info, scopes: credentials,
    )
    monkeypatch.setattr(auth, "_refresh_credentials", lambda creds: creds.refresh(None))

    result = auth.get_credentials(settings=_settings(token_path), interactive=False)

    assert result is credentials
    assert credentials.refresh_calls == 1
    assert json.loads(token_path.read_text(encoding="utf-8")) == {"token": "refreshed"}


def test_get_credentials_requires_interactive_auth_when_token_file_is_missing(
    tmp_path: Path,
) -> None:
    token_path = tmp_path / "missing-token.json"

    with pytest.raises(auth.AuthenticationRequiredError):
        auth.get_credentials(settings=_settings(token_path), interactive=False)


def test_get_credentials_raises_clean_error_for_corrupted_token_file(
    tmp_path: Path,
) -> None:
    token_path = tmp_path / "token.json"
    token_path.write_text("{not-json", encoding="utf-8")

    with pytest.raises(auth.AuthenticationError):
        auth.get_credentials(settings=_settings(token_path), interactive=False)


def test_get_credentials_runs_installed_app_flow_when_interactive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_path = tmp_path / "missing-token.json"
    credentials = FakeCredentials(valid=True, payload={"token": "interactive"})

    monkeypatch.setattr(
        auth,
        "_run_installed_app_flow",
        lambda settings: credentials,
    )

    result = auth.get_credentials(settings=_settings(token_path), interactive=True)

    assert result is credentials
    assert json.loads(token_path.read_text(encoding="utf-8")) == {"token": "interactive"}


def test_save_credentials_writes_private_file_and_directory_permissions(
    tmp_path: Path,
) -> None:
    token_path = tmp_path / "tokens" / "token.json"
    credentials = FakeCredentials(
        valid=True,
        payload={
            "token": "interactive",
            "refresh_token": "refresh-token",
            "client_id": "client-id",
            "client_secret": "client-secret",
        },
    )

    auth.save_credentials(credentials, token_path)

    assert json.loads(token_path.read_text(encoding="utf-8")) == credentials.payload
    if os.name != "nt":
        assert stat.S_IMODE(token_path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(token_path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_save_credentials_preserves_existing_directory_permissions(tmp_path: Path) -> None:
    token_dir = tmp_path / "existing-directory"
    token_dir.mkdir()
    token_dir.chmod(0o755)
    token_path = token_dir / "token.json"

    auth.save_credentials(FakeCredentials(valid=True), token_path)

    assert stat.S_IMODE(token_dir.stat().st_mode) == 0o755
    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
@pytest.mark.parametrize("mode", [0o777, 0o770, 0o702])
def test_save_credentials_rejects_shared_writable_directory_without_changing_it(
    tmp_path: Path, mode: int,
) -> None:
    token_dir = tmp_path / "shared-directory"
    token_dir.mkdir()
    token_dir.chmod(mode)
    token_path = token_dir / "token.json"
    token_path.write_text('{"token":"original"}', encoding="utf-8")

    with pytest.raises(auth.AuthenticationError, match="writable by other users"):
        auth.save_credentials(FakeCredentials(valid=True), token_path)

    assert stat.S_IMODE(token_dir.stat().st_mode) == mode
    assert json.loads(token_path.read_text(encoding="utf-8")) == {"token": "original"}


@pytest.mark.skipif(os.name == "nt", reason="POSIX ownership")
def test_save_credentials_rejects_directory_owned_by_another_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = tmp_path.stat().st_uid
    monkeypatch.setattr(auth.os, "getuid", lambda: owner + 1)

    with pytest.raises(auth.AuthenticationError, match="owned by the current user"):
        auth.save_credentials(FakeCredentials(valid=True), tmp_path / "token.json")

    assert not (tmp_path / "token.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="symlink semantics differ on Windows")
def test_save_credentials_rejects_symlink_directory_without_changing_target(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    target.chmod(0o755)
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)

    with pytest.raises(auth.AuthenticationError, match="symlinked directory"):
        auth.save_credentials(FakeCredentials(valid=True), link / "token.json")

    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert not (target / "token.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="symlink semantics differ on Windows")
def test_save_credentials_rejects_symlink_token_paths(tmp_path: Path) -> None:
    token_target = tmp_path / "outside-token.json"
    token_target.write_text('{"token":"original"}', encoding="utf-8")
    token_path = tmp_path / "token.json"
    token_path.symlink_to(token_target)
    credentials = FakeCredentials(valid=True, payload={"token": "replacement"})

    with pytest.raises(auth.AuthenticationError, match="symlink"):
        auth.save_credentials(credentials, token_path)

    assert json.loads(token_target.read_text(encoding="utf-8")) == {"token": "original"}


def test_run_installed_app_flow_suppresses_stdout_authorization_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import google_auth_oauthlib.flow as oauth_flow

    captured: dict[str, object] = {}

    class FakeFlow:
        def run_local_server(self, **kwargs: object) -> str:
            captured["kwargs"] = kwargs
            return "credentials"

    class FakeInstalledAppFlow:
        @staticmethod
        def from_client_config(client_config: dict[str, object], scopes: tuple[str, ...], **kwargs) -> FakeFlow:
            captured["client_config"] = client_config
            captured["scopes"] = scopes
            captured["flow_options"] = kwargs
            return FakeFlow()

    monkeypatch.setattr(oauth_flow, "InstalledAppFlow", FakeInstalledAppFlow)

    result = auth._run_installed_app_flow(_settings(tmp_path / "token.json"))

    assert result == "credentials"
    assert captured["scopes"] == auth.GA4_SCOPES
    assert captured["flow_options"]["autogenerate_code_verifier"] is True
    assert captured["kwargs"]["open_browser"] is False
    assert captured["kwargs"]["host"] == "127.0.0.1"
    assert captured["kwargs"]["timeout_seconds"] == 180
    assert captured["kwargs"]["prompt"] == "consent select_account"
    assert captured["kwargs"]["authorization_prompt_message"].endswith("{url}")


def test_describe_auth_state_omits_token_path_when_oauth_is_required(
    tmp_path: Path,
) -> None:
    state = auth.describe_auth_state(settings=_settings(tmp_path / "missing-token.json"))

    assert state == {
        "status": "oauth_required",
        "has_token_file": False,
    }


def test_describe_auth_state_uses_named_account_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default_token_path = tmp_path / "token.json"
    named_token_path = tmp_path / "work.json"
    named_token_path.write_text('{"token":"work"}', encoding="utf-8")

    monkeypatch.setattr(
        auth,
        "_build_credentials_from_info",
        lambda info, scopes: FakeCredentials(valid=True),
    )

    state = auth.describe_auth_state(
        settings=_settings(default_token_path),
        account="work",
    )

    assert state == {
        "status": "ready",
        "has_token_file": True,
    }


def test_describe_auth_state_omits_token_path_from_invalid_token_errors(
    tmp_path: Path,
) -> None:
    token_path = tmp_path / "token.json"
    token_path.write_text("{not-json", encoding="utf-8")

    state = auth.describe_auth_state(settings=_settings(token_path))

    assert state["status"] == "invalid_token_file"
    assert state["has_token_file"] is True
    assert "token_path" not in state
    assert str(token_path) not in state["error"]


@pytest.mark.parametrize('payload', ['[]', 'null', '"text"', '123'])
def test_token_file_requires_object(tmp_path, payload):
    path = tmp_path / 'token.json'
    path.write_text(payload)
    with pytest.raises(auth.AuthenticationError, match='JSON object'):
        auth._load_token_info(path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX filesystem protection")
@pytest.mark.parametrize("kind", ["symlink", "dangling", "hardlink", "fifo", "readable", "writable", "directory"])
def test_rejects_unsafe_token_reads(tmp_path, kind):
    path = tmp_path / "token.json"
    target = tmp_path / "target.json"
    target.write_text('{"token":"private-marker"}')
    if kind in {"symlink", "dangling"}:
        path.symlink_to(target if kind == "symlink" else tmp_path / "missing")
    elif kind == "hardlink":
        os.link(target, path)
    elif kind == "fifo":
        os.mkfifo(path)
    elif kind == "directory":
        path.mkdir()
    else:
        path.write_text(target.read_text())
        path.chmod(0o644 if kind == "readable" else 0o620)
    with pytest.raises(auth.AuthenticationError):
        auth._load_token_info(path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX filesystem protection")
def test_reads_reject_unsafe_parent_without_starting_oauth(tmp_path, monkeypatch):
    path = tmp_path / "token.json"
    path.write_text('{"token":"private-marker"}')
    tmp_path.chmod(0o777)
    monkeypatch.setattr(auth, "_run_installed_app_flow", lambda _: pytest.fail("Unexpected OAuth"))
    with pytest.raises(auth.AuthenticationError, match="writable by other users"):
        auth.get_credentials(settings=_settings(path))


@pytest.mark.parametrize("payload", [b"\xff", b" " * (auth.MAX_TOKEN_BYTES + 1)])
def test_rejects_invalid_or_oversized_token_data(tmp_path, payload):
    path = tmp_path / "token.json"
    path.write_bytes(payload)
    with pytest.raises(auth.AuthenticationError):
        auth._load_token_info(path)


@pytest.mark.parametrize("scopes", [None, [], ["https://www.googleapis.com/auth/analytics"],
    [*auth.GA4_SCOPES, "https://www.googleapis.com/auth/analytics.edit"]])
def test_rejects_missing_or_broader_cached_scopes(scopes):
    with pytest.raises(auth.AuthenticationError, match="read-only scope"):
        auth._build_credentials_from_info({"scopes": scopes}, auth.GA4_SCOPES)


def test_loads_real_readonly_credentials_with_fixed_google_endpoint():
    info = {"client_id": "id", "client_secret": "secret", "refresh_token": "refresh",
            "scopes": list(auth.GA4_SCOPES), "token_uri": "https://example.invalid/token"}
    credentials = auth._build_credentials_from_info(info, auth.GA4_SCOPES)
    assert credentials.token_uri == "https://oauth2.googleapis.com/token"
    assert credentials.scopes == auth.GA4_SCOPES


def test_rejects_token_for_different_oauth_client(tmp_path, monkeypatch):
    path = tmp_path / "token.json"
    path.write_text(json.dumps({"client_id": "other-client"}))
    monkeypatch.setattr(auth, "_build_credentials_from_info", lambda *_: pytest.fail("Token must be rejected first"))
    with pytest.raises(auth.AuthenticationError, match="another OAuth client"):
        auth.get_credentials(settings=_settings(path), interactive=False)
    assert auth.describe_auth_state(settings=_settings(path))["status"] == "invalid_token_file"
