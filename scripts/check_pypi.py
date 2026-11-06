"""Gate GitHub releases on the exact wheel and sdist being available on PyPI."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def verify_files(metadata: dict, dist: Path, version: str) -> None:
    if metadata.get("info", {}).get("version") != version:
        raise ValueError("PyPI returned a different release version.")
    published = {item["filename"]: item for item in metadata.get("urls", [])}
    names = (f"flin_ga4_mcp-{version}-py3-none-any.whl", f"flin_ga4_mcp-{version}.tar.gz")
    for name in names:
        item = published.get(name)
        if item is None or item.get("yanked"):
            raise ValueError(f"PyPI artifact is missing or yanked: {name}")
        if item.get("digests", {}).get("sha256") != hashlib.sha256((dist / name).read_bytes()).hexdigest():
            raise ValueError(f"PyPI artifact differs from this build: {name}")


def check_pypi(dist: Path, version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a stable major.minor.patch version.")
    for attempt in range(12):
        try:
            with urlopen(f"https://pypi.org/pypi/flin-ga4-mcp/{version}/json", timeout=15) as response:
                metadata = json.load(response)
            verify_files(metadata, dist, version)
            print(f"PyPI {version}: wheel and source archive hashes match the release build")
            return
        except (HTTPError, URLError, TimeoutError, ValueError):
            if attempt == 11:
                raise
            time.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    check_pypi(args.dist, args.version)
