#!/usr/bin/env python3
"""What a device without Umbrella gets: dist/Kodi-POV-IL-Umbrella-pack.zip, made from the developers' own packages.

The Wizard fetches this one file for whoever adds Umbrella from the build's menu (wizard.install_umbrella_pilot). From
then on both add-ons follow their developers; the pack only decides what a device begins with. It stood as it was made
in August 2026 while they went on: on 30 Dec 2026 a new Umbrella still began with CocoScrapers 1.0.39, and one of the
places which that asked, EZTV, had been broken into and gave out Windows malware (1.0.46 no longer asks it).

    python3 tools/build_umbrella_pack.py UMBRELLA.zip COCOSCRAPERS.zip [--repository ADDON.XML]

- Umbrella has to be the package of .github/umbrella-pin.json, by its checksum: the one the build's hooks were tried on.
- CocoScrapers is its developer's package, never older than the one in the pack. Its git blob id is printed, to be
  compared with the list of github.com/not-coco-joe/repository.cocoscrapers (zips/script.module.cocoscrapers).
- The two repositories stay as they are; --repository gives repository.umbrella a newer addon.xml of its developer.

Nothing is downloaded here, and the same packages always make the same file."""
import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'dist' / 'Kodi-POV-IL-Umbrella-pack.zip'
PIN = ROOT / '.github' / 'umbrella-pin.json'
UMBRELLA, COCO = 'plugin.video.umbrella', 'script.module.cocoscrapers'
UMBRELLA_REPO, COCO_REPO = 'repository.umbrella', 'repository.cocoscrapers'
ADDONS = (UMBRELLA, COCO, UMBRELLA_REPO, COCO_REPO)


def about(addon_xml):
    """(id, version) of an addon.xml; the XML declaration has a version of its own."""
    tag = re.search(r'<addon\b[^>]*>', addon_xml.decode('utf-8', 'replace'))
    said = dict(re.findall(r'\b(id|version)\s*=\s*"([^"]*)"', tag.group(0))) if tag else {}
    return said.get('id', ''), said.get('version', '')


def key(version):
    if not re.fullmatch(r'\d+(?:\.\d+)*', version):
        raise ValueError('not a plain release version: %r' % version)
    return tuple(int(part) for part in version.split('.'))


def files_of(package, ident, under=''):
    """{path inside the add-on: bytes}. Refuses whatever does not lie inside the add-on's own folder."""
    root, found = under + ident + '/', {}
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        for item in archive.infolist():
            name = item.filename
            if item.is_dir() or (under and not name.startswith(root)):
                continue
            inside = name[len(root):]
            if not name.startswith(root) or '\\' in name or ':' in name or not all(
                    part not in ('', '.', '..') for part in inside.split('/')):
                raise ValueError('%s: a path outside its folder: %r' % (ident, name))
            if inside.lower() in (known.lower() for known in found):
                raise ValueError('%s: twice in the package: %r' % (ident, name))
            found[inside] = archive.read(item)
    if about(found.get('addon.xml', b''))[0] != ident:
        raise ValueError('this package is not %s' % ident)
    return found


def make(umbrella, coco, present, pin, repository=None):
    """The new pack as bytes, and the version of each add-on in it."""
    if hashlib.sha256(umbrella).hexdigest() != pin['sha256'].lower():
        raise ValueError('this Umbrella is not the one of the pin (%s)' % pin['version'])
    parts = {UMBRELLA: files_of(umbrella, UMBRELLA), COCO: files_of(coco, COCO)}
    for ident in (UMBRELLA_REPO, COCO_REPO):
        parts[ident] = files_of(present, ident, 'addons/')
    if repository is not None:
        if about(repository)[0] != UMBRELLA_REPO:
            raise ValueError('this addon.xml is not of %s' % UMBRELLA_REPO)
        parts[UMBRELLA_REPO]['addon.xml'] = repository
    versions = {ident: about(parts[ident]['addon.xml'])[1] for ident in ADDONS}
    for ident in ADDONS:
        before = about(files_of(present, ident, 'addons/')['addon.xml'])[1]
        if key(versions[ident]) < key(before):
            raise ValueError('%s %s is older than the %s in the pack' % (ident, versions[ident], before))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for ident in ADDONS:
            for inside in sorted(parts[ident]):
                item = zipfile.ZipInfo('addons/%s/%s' % (ident, inside), (2026, 1, 1, 0, 0, 0))
                item.create_system, item.external_attr, item.compress_type = 3, 0o100644 << 16, zipfile.ZIP_DEFLATED
                archive.writestr(item, parts[ident][inside])
    return out.getvalue(), versions


def main(argv=None):
    ask = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ask.add_argument('umbrella', type=Path)
    ask.add_argument('coco', type=Path)
    ask.add_argument('--repository', type=Path)
    said = ask.parse_args(argv)
    coco = said.coco.read_bytes()
    pack, versions = make(said.umbrella.read_bytes(), coco, PACK.read_bytes(),
                          json.loads(PIN.read_text(encoding='utf-8')),
                          said.repository.read_bytes() if said.repository else None)
    PACK.write_bytes(pack)
    for ident in ADDONS:
        print('%-28s %s' % (ident, versions[ident]))
    print('git blob of the CocoScrapers package: %s' % hashlib.sha1(b'blob %d\0' % len(coco) + coco).hexdigest())
    print('%s: %d bytes, sha256 %s' % (PACK.name, len(pack), hashlib.sha256(pack).hexdigest()))


if __name__ == '__main__':
    sys.exit(main())
