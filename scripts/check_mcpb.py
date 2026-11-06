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


async def check_bundle(bundle: Path) -> None:
    with tempfile.TemporaryDirectory(prefix='flin-ga4-smoke-') as directory:
        root = Path(directory)
        with zipfile.ZipFile(bundle) as archive:
            for name in archive.namelist():
                if Path(name).is_absolute() or '..' in Path(name).parts:
                    raise ValueError('Unsafe archive path')
            archive.extractall(root)
        manifest = json.loads((root / 'manifest.json').read_text())
        env = {key: value for key, value in os.environ.items() if not key.startswith('GOOGLE_')}
        config = manifest['server']['mcp_config']
        params = StdioServerParameters(
            command=config['command'],
            args=[arg.replace('${__dirname}', str(root)) for arg in config['args']], env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=120)) as session:
                await session.initialize()
                listing = await session.list_tools()
                actual = {t.name for t in listing.tools}
                expected = {t['name'] for t in manifest['tools']}
                if (not expected <= actual if manifest.get('tools_generated') else actual != expected):
                    raise RuntimeError('Bundle manifest and discovered tools differ')
                result = await session.call_tool('health_check', {})
                if result.isError or result.structuredContent['status'] != 'missing_configuration':
                    raise RuntimeError('Bundle health check failed')
        print(f'Bundle startup, tool discovery and offline health check passed: {bundle.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, nargs='+')
    parser.add_argument('--fixed-only', action='store_true', help='Skip PyPI launchers before publication')
    args = parser.parse_args()
    for bundle in args.bundle:
        if args.fixed_only and bundle.name.endswith('-auto-update.mcpb'):
            continue
        asyncio.run(check_bundle(bundle))
