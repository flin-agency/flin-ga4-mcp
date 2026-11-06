import hashlib

import pytest

from scripts.check_pypi import verify_files


@pytest.mark.parametrize('fault', [None, 'missing', 'modified', 'yanked', 'version'])
def test_pypi_gate_requires_exact_published_artifacts(tmp_path, fault):
    version = '0.2.2'
    names = [f'flin_ga4_mcp-{version}-py3-none-any.whl', f'flin_ga4_mcp-{version}.tar.gz']
    urls = []
    for name in names:
        (tmp_path / name).write_bytes(b'release artifact')
        urls.append({'filename': name, 'digests': {'sha256': hashlib.sha256(b'release artifact').hexdigest()}, 'yanked': False})
    metadata = {'info': {'version': version}, 'urls': urls}
    if fault == 'missing':
        urls.pop()
    elif fault == 'modified':
        urls[0]['digests']['sha256'] = 'invalid'
    elif fault == 'yanked':
        urls[0]['yanked'] = True
    elif fault == 'version':
        metadata['info']['version'] = '0.2.1'
    if fault:
        with pytest.raises(ValueError):
            verify_files(metadata, tmp_path, version)
    else:
        verify_files(metadata, tmp_path, version)
