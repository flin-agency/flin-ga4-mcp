from __future__ import annotations

import asyncio
import os
import sys
from time import monotonic, sleep, time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

import pytest
from google_auth_oauthlib.flow import InstalledAppFlow
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from flin_ga4_mcp import manual_login


def flow():
    return InstalledAppFlow.from_client_config(
        {"installed": {
            "client_id": "fixture-client",
            "client_secret": "private-client-secret",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }},
        ["fixture-scope"], autogenerate_code_verifier=True,
    )


def parameters(result):
    parts = urlsplit(result["authorization_url"])
    params = parse_qs(parts.query)
    assert (parts.scheme, parts.hostname) == ("https", "accounts.google.com")
    assert set(params["prompt"][0].split()) == {"consent", "select_account"}
    assert params["code_challenge_method"] == ["S256"]
    assert "code_challenge" in params and "code_verifier" not in params
    assert "private-client-secret" not in str(result)
    assert urlsplit(params["redirect_uri"][0]).hostname == "127.0.0.1"
    assert result["expires_in"] == manual_login.LOGIN_LIFETIME
    return params["redirect_uri"][0], params["state"][0]


def callback(url, **params):
    with urlopen(url + "?" + urlencode(params), timeout=2) as response:
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        return response.read().decode()


def wait_for_status(check, expected):
    until = monotonic() + 4
    while monotonic() < until:
        if (state := check())["status"] == expected:
            return state
        sleep(0.02)
    pytest.fail(f"Expected {expected}, got {state}")


def test_manual_flow_rejects_wrong_state_and_exchanges_once_without_browser(monkeypatch, capsys):
    import webbrowser

    def forbidden(*args, **kwargs):
        pytest.fail("OAuth must not launch a browser")

    monkeypatch.setattr(webbrowser, "open", forbidden)
    f = flow()
    writes, exchanges = [], []

    def fetch(*, code, timeout):
        exchanges.append((code, timeout))
        f.oauth2session.token = {"access_token": "private-token", "expires_at": time() + 120}

    monkeypatch.setattr(f, "fetch_token", fetch)
    manager = manual_login.GoogleLogin()
    initial = manager.start(flow=f, port=0, account="work", account_key="work", store=writes.append)
    url, state = parameters(initial)

    def status():
        return manager.status(initial["login_id"])

    assert status() == {"ok": True, "status": "pending", "account": "work"}
    with pytest.raises(HTTPError) as error:
        callback(url, state="invalid", code="fake-code")
    assert error.value.code == 400
    assert status()["status"] == "pending"
    assert not writes and not exchanges
    assert "fake-code" not in callback(url, state=state, code="fake-code")
    assert wait_for_status(status, "authenticated") == {
        "ok": True, "status": "authenticated", "account": "work",
    }
    assert exchanges == [("fake-code", 30)]
    assert writes[0].token == "private-token"
    assert "fake-code" not in capsys.readouterr().err


def test_pending_sign_in_expires_and_releases_listener(monkeypatch):
    monkeypatch.setattr(manual_login, "LOGIN_LIFETIME", 1)
    manager = manual_login.GoogleLogin()
    first = manager.start(flow=flow(), port=0, account="work", account_key="work", store=lambda _: None)
    with pytest.raises(ValueError, match="pending"):
        manager.start(flow=flow(), port=0, account="Work", account_key="work", store=lambda _: None)
    url, _ = parameters(first)
    wait_for_status(lambda: manager.status(first["login_id"]), "expired")
    with pytest.raises(OSError):
        callback(url, state="invalid", code="test")
    assert manager.status("unrelated-login") == {"ok": False, "status": "unknown_login"}


def test_real_stdio_entrypoint_returns_url_and_polls_denial_without_google(tmp_path):
    async def run():
        env = {k: v for k, v in os.environ.items() if not k.startswith("GOOGLE_")}
        env.update(
            GOOGLE_CLIENT_ID="fixture-client",
            GOOGLE_CLIENT_SECRET="private-client-secret",
            GOOGLE_GA4_TOKEN_PATH=str(tmp_path / "token.json"),
            GOOGLE_GMP_TOKEN_DIR=str(tmp_path / "gmp"),
        )
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "flin_ga4_mcp.server"], env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                result = await client.call_tool("start_google_login", {"account": "work"})
                assert not result.isError
                payload = result.structuredContent
                url, state = parameters(payload)
                assert "Return to" in callback(url, state=state, error="access_denied")
                for _ in range(50):
                    result = await client.call_tool("google_login_status", {
                        "login_id": payload["login_id"]
                    })
                    assert not result.isError
                    status = result.structuredContent
                    if status["status"] != "pending":
                        break
                    await asyncio.sleep(0.02)
                assert status == {"ok": False, "account": "work", "status": "denied"}
        assert not list(tmp_path.rglob("*.json"))

    asyncio.run(run())
