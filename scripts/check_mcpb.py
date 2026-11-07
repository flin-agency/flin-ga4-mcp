"""Smoke-test a locally built bundle using its actual manifest command and real MCP stdio."""
from __future__ import annotations

import argparse
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import tempfile
import zipfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check_bundle(bundle: Path, *, fixed_only: bool = False, expected_version: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix='flin-ga4-smoke-') as directory:
        root = Path(directory)
        with zipfile.ZipFile(bundle) as archive:
            for name in archive.namelist():
                if Path(name).is_absolute() or '..' in Path(name).parts:
                    raise ValueError('Unsafe archive path')
            archive.extractall(root)
        manifest = json.loads((root / 'manifest.json').read_text())
        if fixed_only and manifest.get('tools_generated'):
            return
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('GOOGLE_', 'UV_', 'PYTHON')) and key != 'VIRTUAL_ENV'}
        env['UV_CACHE_DIR'] = str(root / '.uv-cache')
        env['PYTHONNOUSERSITE'] = '1'
        config = manifest['server']['mcp_config']
        params = StdioServerParameters(
            command=config['command'],
            args=[arg.replace('${__dirname}', str(root)) for arg in config['args']], env=env, cwd=str(root),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=300)) as session:
                await session.initialize()
                listing = await session.list_tools()
                actual = {t.name for t in listing.tools}
                expected = {t['name'] for t in manifest['tools']}
                if (not expected <= actual if manifest.get('tools_generated') else actual != expected):
                    raise RuntimeError('Bundle manifest and discovered tools differ')
                result = await session.call_tool('health_check', {})
                if result.isError or result.structuredContent['status'] != 'missing_configuration':
                    raise RuntimeError('Bundle health check failed')
                actual_version = result.structuredContent.get('server_version')
                if expected_version is not None and actual_version != expected_version:
                    raise RuntimeError(f'Expected server {expected_version}, received {actual_version}')
                status = await session.call_tool('connection_status', {})
                data = status.structuredContent
                if status.isError or data['configuration_status'] != 'incomplete' or data['live_access'] != 'not_checked':
                    raise RuntimeError('Safe connection status check failed')
                if data['auth_status'] != 'unknown' or data['server_version'] != actual_version:
                    raise RuntimeError('Connection status must report the running version without claiming authentication')
        print(f'Bundle startup, tool discovery and offline health check passed: {bundle.name} (server {actual_version})')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, nargs='+')
    parser.add_argument('--fixed-only', action='store_true', help='Skip PyPI launchers before publication')
    parser.add_argument('--expected-version', help='Require this version from the running server')
    args = parser.parse_args()
    for bundle in args.bundle:
        asyncio.run(check_bundle(bundle, fixed_only=args.fixed_only, expected_version=args.expected_version))
