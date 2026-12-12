from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys

import httplib2
import pytest
from googleapiclient.errors import HttpError
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp.exceptions import ToolError

from flin_ga4_mcp import server
from flin_ga4_mcp import __version__


TOOLS = {'start_google_login', 'google_login_status', 'connection_status', 'health_check', 'list_properties', 'get_property', 'get_metadata', 'check_compatibility',
         'run_report', 'run_realtime_report', 'get_summary', 'get_traffic_sources', 'get_top_pages', 'get_events', 'get_property_configuration', 'list_property_annotations',
         'batch_run_reports', 'run_funnel_report', 'search_change_history', 'run_access_report'}


def test_health_without_config(monkeypatch):
    monkeypatch.delenv('GOOGLE_CLIENT_ID', raising=False)
    monkeypatch.delenv('GOOGLE_CLIENT_SECRET', raising=False)
    result = server.health_check()
    assert result['ok'] is False
    assert result['status'] == 'missing_configuration'
    assert result['server_version'] == __version__


def test_health_is_offline(monkeypatch, tmp_path):
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'id')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET', 'secret')
    monkeypatch.setenv('GOOGLE_GA4_TOKEN_PATH', str(tmp_path / 'token.json'))
    result = server.health_check()
    assert result['ok'] is False
    assert result['status'] == 'oauth_required'
    assert 'secret' not in json.dumps(result)
    assert str(tmp_path) not in json.dumps(result)


@pytest.mark.parametrize('status,code', [(400, 'google_request_failed'), (401, 'oauth_required'),
    (403, 'permission_denied'), (429, 'quota_exceeded'), (503, 'service_unavailable')])
def test_google_errors_are_sanitized(monkeypatch, status, code):
    def fail(**kwargs):
        raise HttpError(httplib2.Response({'status': str(status)}), b'{"error":{"message":"private-secret"}}', uri='https://example.com/?key=private-secret')
    monkeypatch.setattr(server.analytics, 'list_properties', fail)
    with pytest.raises(ToolError, match=code) as caught:
        server.list_properties()
    assert 'private-secret' not in str(caught.value)


def test_wrapper_forwards_all_report_options(monkeypatch):
    captured = {}
    def report(**kwargs):
        captured.update(kwargs)
        return {'rows': []}
    monkeypatch.setattr(server.analytics, 'run_report', report)
    result = server.run_report('7daysAgo', 'yesterday', ['sessions'], property_id='2', account='work', offset=10)
    assert result == {'ok': True, 'rows': []}
    assert captured['account'] == 'work'
    assert captured['property_id'] == '2'
    assert captured['offset'] == 10


def test_actual_stdio_protocol_and_tool_schemas(tmp_path):
    async def check():
        env = dict(os.environ)
        for key in list(env):
            if key.startswith('GOOGLE_'):
                env.pop(key)
        params = StdioServerParameters(command=sys.executable,
            args=['-m', 'flin_ga4_mcp.server'], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listing = await session.list_tools()
                assert {tool.name for tool in listing.tools} == TOOLS
                for tool in listing.tools:
                    assert tool.annotations.readOnlyHint is (tool.name != "start_google_login")
                    assert tool.annotations.destructiveHint is False
                    assert tool.annotations.openWorldHint is (tool.name not in {'health_check', 'connection_status', 'start_google_login', 'google_login_status'})
                report = next(t for t in listing.tools if t.name == 'run_report')
                assert set(report.inputSchema['required']) == {'start_date', 'end_date', 'metrics'}
                result = await session.call_tool('health_check', {})
                assert not result.isError
                assert result.structuredContent['status'] == 'missing_configuration'
                assert result.structuredContent['server_version'] == __version__
                invalid = await session.call_tool('run_report', {'start_date': 'today', 'end_date': 'yesterday', 'metrics': ['sessions']})
                assert invalid.isError
                assert 'invalid_arguments' in invalid.content[0].text
    asyncio.run(check())


@pytest.mark.parametrize('name,kwargs,hint', [
    ('run_access_report', {'start_date': 'today', 'end_date': 'today', 'dimensions': ['userEmail'], 'metrics': ['accessCount']}, 'Administrator'),
    ('search_change_history', {'ga_account_id': '123'}, 'Editor'),
])
def test_audit_permission_hints_are_sanitized(monkeypatch, name, kwargs, hint):
    def fail(**kwargs):
        raise HttpError(httplib2.Response({'status': '403'}), b'private-secret')
    monkeypatch.setattr(server.analytics, name, fail)
    with pytest.raises(ToolError, match=hint) as caught:
        getattr(server, name)(**kwargs)
    assert 'private-secret' not in str(caught.value)


def test_desktop_manifest_matches_live_tool_inventory():
    manifest = json.loads((Path(__file__).parents[1] / 'mcpb' / 'manifest.template.json').read_text())
    assert {tool['name'] for tool in manifest['tools']} == TOOLS


def test_existing_022_tool_inputs_are_unchanged():
    baseline = json.loads((Path(__file__).parent / 'fixtures/tools-0.2.2.json').read_text())
    current = {tool.name: tool.inputSchema for tool in asyncio.run(server.mcp.list_tools())}
    assert {name: current[name] for name in baseline} == baseline


@pytest.fixture
def offline_connection(monkeypatch, tmp_path):
    from flin_ga4_mcp import auth
    import socket
    import webbrowser
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'fixture-client')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET', 'private-marker')
    monkeypatch.setenv('GOOGLE_GA4_TOKEN_PATH', str(tmp_path / 'token.json'))
    monkeypatch.setenv('GOOGLE_GA4_TOKEN_DIR', str(tmp_path))
    monkeypatch.delenv('GOOGLE_GA4_OAUTH_PORT', raising=False)
    monkeypatch.delenv('GOOGLE_GA4_PROPERTY_ID', raising=False)
    def forbidden(*args, **kwargs):
        pytest.fail('Status must not use network, browser, token refresh or write credentials')
    for name in ('_run_installed_app_flow', '_refresh_credentials', 'save_credentials'):
        monkeypatch.setattr(auth, name, forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(webbrowser, 'open', forbidden)
    return tmp_path


@pytest.mark.parametrize('state', ['missing_config', 'absent', 'valid', 'expired', 'invalid', 'invalid_property', 'invalid_account'])
def test_connection_status_is_offline_and_never_claims_live_auth(offline_connection, monkeypatch, state):
    root = offline_connection
    path = root / 'token.json'
    if state == 'missing_config':
        monkeypatch.delenv('GOOGLE_CLIENT_SECRET')
    if state in {'valid', 'expired', 'invalid'}:
        payload = {'token': 'private-marker', 'refresh_token': 'private-marker',
                   'client_id': 'fixture-client', 'client_secret': 'private-marker',
                   'scopes': ['https://www.googleapis.com/auth/analytics.readonly'],
                   'expiry': '2099-01-01T00:00:00Z' if state == 'valid' else '2020-01-01T00:00:00Z'}
        path.write_text(json.dumps(payload) if state != 'invalid' else '{broken private-marker')
        path.chmod(0o600)
    if state == 'invalid_property':
        monkeypatch.setenv('GOOGLE_GA4_PROPERTY_ID', 'G-private-marker')
    before = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    result = server.connection_status(account='../private-marker' if state == 'invalid_account' else None)
    incomplete = state in {'missing_config', 'invalid_property', 'invalid_account'}
    assert result['configuration_status'] == ('incomplete' if incomplete else 'configured')
    assert result['auth_status'] == ('unauthenticated' if state == 'absent' else 'unknown')
    assert result['live_access'] == 'not_checked'
    assert result['server_version'] == __version__
    assert result['next_step']
    assert 'private-marker' not in json.dumps(result) and str(root) not in json.dumps(result)
    assert before == {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}


def test_connection_status_respects_named_login_and_unreadable_storage(offline_connection, monkeypatch):
    from flin_ga4_mcp.auth import AuthenticationError
    calls = []
    def inspect(**kwargs):
        calls.append(kwargs['account'])
        raise AuthenticationError('private-marker')
    monkeypatch.setattr(server, 'describe_auth_state', inspect)
    result = server.connection_status(account='work')
    assert calls == ['work']
    assert result['auth_status'] == 'unknown' and result['live_access'] == 'not_checked'
    assert 'private-marker' not in json.dumps(result)
