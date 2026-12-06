#!/usr/bin/env python3
"""Build MoranSubs' own Telegram library bundle (telethon and what it needs) as one importable zip.

Why: MoranSubs' Telegram source took telethon -- and the Telegram app it connects as -- from DarkSubs
(service.subtitles.All_Subs), which the build left on purpose for MoranSubs. Without DarkSubs every
"התחבר לטלגרם" said "לא ניתן לטעון את רכיב הטלגרם" (a viewer, 6 Dec 2026). The owner: "תדאג שזה יעבוד".

The four official PyPI releases below are the exact versions DarkSubs ships (198 files, byte-identical to its
copy, checked 6 Dec 2026), so the code is the one that already runs in Kodi on viewers' devices. One zip on
sys.path is imported by Python's zipimport (all four are pure Python); the repository keeps one file instead
of 198. Each archive is checked against the sha256 PyPI publishes; nothing is run or installed.

Usage:  python3 tools/build_telethon_bundle.py [DOWNLOAD_DIR]
        (DOWNLOAD_DIR: the four archives already downloaded; otherwise they are fetched from PyPI)
Writes: service.subtitles.kodipovilai/resources/lib/vendor/telethon_bundle.zip (deterministic)
"""
import hashlib
import io
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'service.subtitles.kodipovilai' / 'resources' / 'lib' / 'vendor' / 'telethon_bundle.zip'

# (archive, sha256, package folder inside it, license file inside it, license name)
SOURCES = (
    ('Telethon-1.34.0.tar.gz', '55290809a30081fa0bb5052abb7547cbb25d7fbca94f32f13c147504d521804f',
     'Telethon-1.34.0/telethon/', 'Telethon-1.34.0/LICENSE', 'telethon-MIT.txt'),
    ('pyaes-1.6.1.tar.gz', '02c1b1405c38d3c370b085fb952dd8bea3fadcee6411ad99f312cc129c536d8f',
     'pyaes-1.6.1/pyaes/', 'pyaes-1.6.1/LICENSE.txt', 'pyaes-MIT.txt'),
    ('pyasn1-0.5.1-py2.py3-none-any.whl', '4439847c58d40b1d0a573d07e3856e95333f1976294494c325775aeca506eb58',
     'pyasn1/', 'pyasn1-0.5.1.dist-info/LICENSE.rst', 'pyasn1-BSD-2-Clause.txt'),
    ('rsa-4.9-py3-none-any.whl', '90260d9058e514786967344d0ef75fa8727eed8a7d2e43ce9f4bcf1b536174f7',
     'rsa/', 'rsa-4.9.dist-info/LICENSE', 'rsa-Apache-2.0.txt'),
)
PYPI = 'https://files.pythonhosted.org/packages/source/%s/%s/%s'


def _fetch(name):
    """The archive's bytes from PyPI (its JSON names the file's address)."""
    import json
    project, version = (name.split('-')[0].lower(), name.split('-')[1].replace('.tar.gz', ''))
    meta = json.load(urllib.request.urlopen('https://pypi.org/pypi/%s/%s/json' % (project, version), timeout=30))
    url = next(f['url'] for f in meta['urls'] if f['filename'] == name)
    return urllib.request.urlopen(url, timeout=60).read()


def _members(name, data):
    """{path inside the archive: bytes} of its files."""
    out = {}
    if name.endswith('.tar.gz'):
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for m in tar.getmembers():
                if m.isfile():
                    out[m.name] = tar.extractfile(m).read()
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as whl:
            for n in whl.namelist():
                if not n.endswith('/'):
                    out[n] = whl.read(n)
    return out


def build(download_dir=None, out=OUT):
    files = {}
    for name, sha, package, license_file, license_name in SOURCES:
        data = (Path(download_dir) / name).read_bytes() if download_dir else _fetch(name)
        if hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit('%s: sha256 is not the pinned one' % name)
        members = _members(name, data)
        prefix = package[:package.index('/') + 1] if package.count('/') > 1 else ''
        for path, body in members.items():
            if path.startswith(package) and '__pycache__' not in path and not path.endswith(('.pyc', '.pyo')):
                files[path[len(prefix):]] = body
        files['licenses/' + license_name] = members[license_file]
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[path])
    out.write_bytes(buf.getvalue())
    return len(files), len(buf.getvalue())


if __name__ == '__main__':
    count, size = build(sys.argv[1] if len(sys.argv) > 1 else None)
    print('telethon_bundle.zip: %d files, %d bytes' % (count, size))
