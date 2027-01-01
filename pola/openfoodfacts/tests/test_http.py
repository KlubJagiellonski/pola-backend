from pathlib import Path

from pola.openfoodfacts import http


def test_complete_download_is_kept(tmp_path: Path, monkeypatch):
    dest = tmp_path / 'products.csv.gz'
    dest.write_bytes(b'abc')
    (tmp_path / 'products.csv.gz.etag').write_text('etag-1\n', encoding='utf-8')
    monkeypatch.setattr(http, 'remote_file', lambda url: http.RemoteFile(size=3, etag='etag-1'))

    def fail_fetch(url, dest):
        raise AssertionError('complete file must not be downloaded again')

    monkeypatch.setattr(http, '_fetch_once', fail_fetch)

    http.fetch_bytes('https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz', dest)

    assert dest.read_bytes() == b'abc'
