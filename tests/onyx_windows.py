"""Resolve the conditional Kodi player includes to test all five layouts."""
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from onyx_looks import opened

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'


WIDE = 'String.IsEqual(Skin.String(Wide5),b)'          # (a phone: its screen is wider than the sixteen to nine the skin is drawn for)


def flat(root):
    """A window without what Onyx 5 adds for a wide screen: the one group round all of it, what is seen only there, and the marks on
    what is seen everywhere else. (That they are right is asked in test_onyx5_wide.py.)"""
    for up in list(root.iter()):
        for c in list(up):
            if c.tag == 'control' and any(v.text == WIDE for v in c.findall('visible')) or c.tag == 'animation' and c.get('condition') == WIDE:
                up.remove(c)
            elif c.tag == 'visible' and c.text == '!' + WIDE:
                up.remove(c)
    controls = root.find('controls')
    for c in list(controls) if controls is not None else ():
        if c.get('description') == 'wide':
            inside = [k for k in c if k.tag in ('control', 'include')]
            if c.get('id') == '9879':
                inside[0].set('id', '9879')
            at = list(controls).index(c)
            controls.remove(c)
            for k in reversed(inside):
                controls.insert(at, k)
    return root


def plain(path):
    """The same as one text, with nothing between the tags."""
    root = flat(ET.parse(path).getroot())
    for e in root.iter():
        e.text, e.tail = (e.text if (e.text or '').strip() else None), None
    return ET.tostring(root, encoding='unicode').replace(' />', '/>')


def window_text(path):
    text = plain(path)
    if path.name != 'VideoOSD.xml':
        return text
    definitions = plain(path.parent / 'Includes_POVIL_Home.xml')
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
