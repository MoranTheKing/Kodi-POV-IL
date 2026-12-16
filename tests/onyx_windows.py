"""Resolve the conditional Kodi player includes to test all five layouts."""
import re
from xml.etree import ElementTree as ET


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

