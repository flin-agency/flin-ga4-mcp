# /// script
# requires-python = ">=3.12"
# dependencies = ["flin-ga4-mcp>=0.2.3,<0.3"]
# ///
"""PyPI-backed entry point; uv refreshes this dependency on each server start."""

import sys
from importlib.metadata import version

from flin_ga4_mcp.server import main


if __name__ == "__main__":
    # stdout belongs exclusively to MCP; version diagnostics go to stderr.
    print(f"flin-ga4-mcp {version('flin-ga4-mcp')} (PyPI auto-update)", file=sys.stderr)
    main()
