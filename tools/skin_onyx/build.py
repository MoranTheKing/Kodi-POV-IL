"""Validate the authored Onyx 5.x skin and optionally export a clean copy.

Run python tools/skin_onyx/build.py [empty-destination]. The legacy 1.x
generators in this directory overwrite edited XML and are for 1.x only.
"""
import argparse
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

SKIN = Path(__file__).resolve().parents[2] / 'skin.povil.onyx'


def validate():
    root = ET.parse(SKIN / 'addon.xml').getroot()
    if root.get('id') != SKIN.name or not root.get('version', '').startswith('5.'):
        raise ValueError('Unexpected Onyx package')
    for name in ('xml/Home.xml', 'xml/Includes_POVIL_Home.xml', 'scripts/onyx21.py',
                 'xml/View_POVIL.xml', 'xml/VideoOSD.xml', 'xml/Font.xml'):
        if not (SKIN / name).is_file():
            raise FileNotFoundError(name)
    for path in SKIN.rglob('*'):
        if path.suffix not in ('.xml', '.py'):
            continue
        data = path.read_bytes()
        if b'skin.povil.onyx2' in data:
            raise ValueError('Unmerged preview reference in %s' % path)
        if path.suffix == '.py':
            compile(data, str(path), 'exec')
        else:
            ET.fromstring(data)
    fonts = {p.name.lower() for p in (SKIN / 'fonts').iterdir()}
    for font in ET.parse(SKIN / 'xml/Font.xml').iter('filename'):
        # (arial.ttf: Kodi's fallback; with its whole path it is Kodi's own large one, which has the letters of the whole world)
        if font.text.lower() not in fonts | {'arial.ttf', 'special://xbmc/media/fonts/arial.ttf'}:
            raise ValueError('Missing font %s' % font.text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, nargs='?')
    args = parser.parse_args()
    validate()
    if args.destination:
        if SKIN in args.destination.resolve().parents:
            parser.error('Choose a destination outside the skin')
        shutil.copytree(SKIN, args.destination, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
