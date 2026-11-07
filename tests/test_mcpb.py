from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

import pytest

from scripts.build_mcpb import PACKAGE, ROOT, release_version, stage_bundle, build_bundle, validate_manifest


@pytest.fixture
def bundle_source(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    root.mkdir()
    for filename in ("pyproject.toml", "uv.lock", "README.md", "PRIVACY.md", "LICENSE", "SUPPORT.md", "SECURITY.md"):
        shutil.copyfile(ROOT / filename, root / filename)
    shutil.copytree(ROOT / "assets", root / "assets")
    shutil.copytree(ROOT / "mcpb", root / "mcpb")
    shutil.copytree(ROOT / "src" / PACKAGE, root / "src" / PACKAGE, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_bundle_excludes_credentials_and_development_files(bundle_source: Path, tmp_path: Path) -> None:
    forbidden_files = [
        ".env", "token.json", "work.json", "tests/secrets.py", ".git/config",
        ".venv/token.json", f"src/{PACKAGE}/token.json",
        f"src/{PACKAGE}/__pycache__/server.pyc",
    ]
    for filename in forbidden_files:
        path = bundle_source / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("credential-marker", encoding="utf-8")
    staging = tmp_path / "staged"

    manifest = stage_bundle(bundle_source, staging, auto_update=False)

    expected = {"manifest.json", "pyproject.toml", "uv.lock", "README.md", "server.py", "PRIVACY.md", "LICENSE", "SUPPORT.md", "SECURITY.md", "icon.png"}
    expected.update(path.relative_to(bundle_source).as_posix() for path in (bundle_source / "src").rglob("*.py"))
    assert {path.relative_to(staging).as_posix() for path in staging.rglob("*") if path.is_file()} == expected
    assert all(b"credential-marker" not in path.read_bytes() for path in staging.rglob("*") if path.is_file())
    assert manifest["version"] == release_version(bundle_source)
    assert manifest["user_config"]["google_client_secret"]["sensitive"] is True
    assert "--locked" in manifest["server"]["mcp_config"]["args"]


def test_bundle_version_matches_tag_and_package(bundle_source: Path) -> None:
    version = release_version(bundle_source)
    assert release_version(bundle_source, f"v{version}") == version
    with pytest.raises(ValueError, match="Release tag must"):
        release_version(bundle_source, "v9.9.9")


@pytest.mark.parametrize("changed_file", ["uv.lock", f"src/{PACKAGE}/__init__.py"])
def test_bundle_rejects_inconsistent_versions(bundle_source: Path, changed_file: str) -> None:
    version = release_version(bundle_source)
    path = bundle_source / changed_file
    path.write_text(path.read_text(encoding="utf-8").replace(f'"{version}"', '"9.9.9"'), encoding="utf-8")

    with pytest.raises(ValueError, match="versions must match"):
        release_version(bundle_source)


@pytest.mark.skipif(os.name == "nt", reason="Creating symlinks may require Windows developer mode")
def test_bundle_refuses_symlinked_runtime_files(bundle_source: Path, tmp_path: Path) -> None:
    secret = tmp_path / "private-file"
    secret.write_text("credential-marker", encoding="utf-8")
    (bundle_source / "src" / PACKAGE / "leak.py").symlink_to(secret)

    with pytest.raises(ValueError, match="Symlinks"):
        stage_bundle(bundle_source, tmp_path / "staged", auto_update=False)


def test_staged_manifest_references_existing_entrypoint(bundle_source: Path, tmp_path: Path) -> None:
    staging = tmp_path / "staged"
    stage_bundle(bundle_source, staging, auto_update=False)
    manifest = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
    assert (staging / manifest["server"]["entry_point"]).is_file()


def test_auto_update_bundle_has_no_pinned_server(bundle_source: Path, tmp_path: Path) -> None:
    staging = tmp_path / 'auto'
    manifest = stage_bundle(bundle_source, staging, auto_update=True)
    assert {p.name for p in staging.iterdir()} == {
        'manifest.json', 'server.py', 'README.md', 'PRIVACY.md', 'LICENSE', 'SUPPORT.md', 'SECURITY.md', 'icon.png',
    }
    args = manifest['server']['mcp_config']['args']
    assert '--no-project' in args and '--script' in args
    assert args[args.index('--upgrade-package') + 1] == 'flin-ga4-mcp'
    assert args[args.index('--default-index') + 1] == 'https://pypi.org/simple'
    assert '--locked' not in args
    assert manifest['tools_generated'] is True
    assert 'flin-ga4-mcp>=0.2.3,<0.3' in (staging / 'server.py').read_text()
    assert manifest['name'] == 'flin-ga4-mcp'  # replaces existing extension, not a duplicate login


def test_auto_update_picks_new_release_on_next_start(bundle_source: Path, tmp_path: Path) -> None:
    """Reuse one installation/cache/settings across upgrades and rejected releases."""
    import subprocess
    import sys
    import zipfile
    if sys.version_info < (3, 12):
        pytest.skip('The desktop launcher requires Python 3.12 or newer')
    uv = shutil.which('uv')
    if not uv:
        pytest.skip('uv is required for the offline update integration test')
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    def release(version):
        info = f'flin_ga4_mcp-{version}.dist-info'
        files = {
            'flin_ga4_mcp/__init__.py': '',
            'flin_ga4_mcp/server.py': (
                'import os\nfrom pathlib import Path\n'
                'def main():\n'
                '    assert os.environ["GOOGLE_CLIENT_ID"] == "fixture-id"\n'
                '    assert os.environ["GOOGLE_GA4_PROPERTY_ID"] == "123"\n'
                '    assert Path(os.environ["GOOGLE_GA4_TOKEN_PATH"]).read_text() == "fixture-token"\n'
                f'    print("running {version}")\n'
            ),
            f'{info}/METADATA': f'Metadata-Version: 2.1\nName: flin-ga4-mcp\nVersion: {version}\n',
            f'{info}/WHEEL': 'Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        }
        files[f'{info}/RECORD'] = ''.join(f'{name},,\n' for name in files) + f'{info}/RECORD,,\n'
        with zipfile.ZipFile(wheels / f'flin_ga4_mcp-{version}-py3-none-any.whl', 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
    staging = tmp_path / 'auto'
    manifest = stage_bundle(bundle_source, staging, auto_update=True)
    args = [a.replace('${__dirname}', str(staging)) for a in manifest['server']['mcp_config']['args']]
    args[args.index('--python') + 1] = sys.executable
    args[1:1] = ['--no-index', '--find-links', str(wheels)]
    env = {k: v for k, v in os.environ.items() if not k.startswith(('UV_', 'GOOGLE_', 'PYTHON'))}
    env['UV_CACHE_DIR'] = str(tmp_path / 'uv-cache')
    token = tmp_path / 'login.json'
    token.write_text('fixture-token')
    env.update(GOOGLE_CLIENT_ID='fixture-id', GOOGLE_GA4_PROPERTY_ID='123', GOOGLE_GA4_TOKEN_PATH=str(token))
    original_launcher = (staging / 'server.py').read_bytes()
    for version, expected in [('0.2.3', '0.2.3'), ('0.2.4', '0.2.4'), ('0.2.5rc1', '0.2.4'),
                              ('0.3.0', '0.2.4'), ('1.0.0', '0.2.4')]:
        release(version)
        result = subprocess.run([uv, *args], env=env, capture_output=True, text=True, check=True, timeout=30)
        assert result.stdout.strip() == f'running {expected}'
        assert f'flin-ga4-mcp {expected} (PyPI auto-update)' in result.stderr
        assert (staging / 'server.py').read_bytes() == original_launcher
        assert token.read_text() == 'fixture-token'


def test_default_installer_updates_and_build_is_reproducible_without_node(bundle_source, tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setenv('PATH', '')
    first = build_bundle(bundle_source, tmp_path / 'first')
    second = build_bundle(bundle_source, tmp_path / 'second')
    assert first.read_bytes() == second.read_bytes()
    assert (first.parent / 'flin-ga4-mcp.mcpb').read_bytes() == first.read_bytes()
    with zipfile.ZipFile(first) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['tools_generated'] is True
        assert '--upgrade-package' in manifest['server']['mcp_config']['args']
        assert 'uv.lock' not in archive.namelist()
    fixed = build_bundle(bundle_source, tmp_path / 'fixed', auto_update=False)
    assert fixed.name.endswith('-fixed.mcpb')
    with zipfile.ZipFile(fixed) as archive:
        assert 'uv.lock' in archive.namelist()


def test_schema_rejects_invalid_manifest(bundle_source, tmp_path):
    from jsonschema import ValidationError
    manifest = stage_bundle(bundle_source, tmp_path / 'staged')
    manifest['server']['type'] = 'unsupported-runtime'
    with pytest.raises(ValidationError):
        validate_manifest(bundle_source, manifest)
    manifest['description'] = 'x' * 65537
    with pytest.raises(ValueError, match='64 KiB'):
        validate_manifest(bundle_source, manifest)
