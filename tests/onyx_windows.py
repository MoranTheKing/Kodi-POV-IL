"""Resolve the conditional Kodi player includes to test all five layouts."""
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from onyx_looks import opened

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'


def window_text(path):
    text = path.read_text(encoding='utf-8')
    if path.name != 'VideoOSD.xml':
        return text
    definitions = (path.parent / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
    names = []

    def expand(found):
        name = found.group(2)
        names.append(name)
        content = definitions.split('<include name="%s">' % name, 1)[1].split('</include>', 1)[0]
        visible = ET.fromstring(content).findtext('visible')
        if visible != 'Player.HasMedia + ' + found.group(1):
            raise AssertionError('Player selector disagrees with visibility of ' + name)
        return content

    text = re.sub(r'<include condition="([^"]+)">(StudioPlayer\d)</include>', expand, text)
    if names != ['StudioPlayer%d' % n for n in range(5)]:
        raise AssertionError('Unexpected player layouts')
    return text


def window(path):
    return ET.fromstring(window_text(path))


def classic(name):
    """A window of the look before Onyx 3.0. It still ships, one press away: looks/classic.zip holds the files
    that differ (scripts/look60.py puts them in place), so what a test says of its drawing is asked there. What the new
    look draws is in test_onyx_living.py."""
    path = opened('classic') / 'xml' / name
    if not path.is_file():
        raise AssertionError('%s is the same in both looks' % name)
    return path
