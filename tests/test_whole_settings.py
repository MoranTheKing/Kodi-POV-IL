"""An add-on's settings file that was cut off while Kodi wrote it (whole_settings.py; a viewer, 1 Jan 2027)."""
import importlib.util
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WIZARD = 'plugin.program.kodipovilwizard'
WHOLE = ('<settings version="2">\n    <setting id="buildname">Kodi POV IL</setting>\n    <setting id="empty" default="true" />\n'
         '    <setting id="words">a &amp; b "c"</setting>\n    <setting id="last">מילה</setting>\n</settings>\n').encode('utf-8')


class WholeSettings(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.data, self.said = Path(room.name), []
        xbmc = types.SimpleNamespace(LOGWARNING=2, log=lambda text, level: self.said.append(text), sleep=lambda ms: self.meanwhile())
        self.meanwhile = lambda: None
        vfs = types.SimpleNamespace(translatePath=lambda path: str(self.data) + '/')
        with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcvfs': vfs}):
            spec = importlib.util.spec_from_file_location('whole_settings_tested', ROOT / WIZARD / 'resources/libs/whole_settings.py')
            self.it = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.it)

    def file(self, data, ident=WIZARD):
        path = self.data / ident / 'settings.xml'
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return path

    def test_cut_anywhere_what_is_whole_comes_back(self):
        names = ['buildname', 'empty', 'words', 'last']
        for at in range(len(WHOLE) - len('</settings>\n')):
            path = self.file(WHOLE[:at])
            self.assertTrue(self.it.own(), at)
            self.assertEqual((path.parent / 'settings.xml.broken').read_bytes(), WHOLE[:at])
            kept = [node.get('id') for node in ET.parse(path).getroot()] if path.exists() else []
            self.assertEqual(kept, names[:len(kept)])
            self.assertEqual(len(kept), WHOLE[:at].count(b'</setting>') + WHOLE[:at].count(b'/>'), at)
            self.assertFalse(self.it.own(), 'once')
        self.assertEqual(ET.parse(path).getroot().findtext("setting[@id='words']"), 'a & b "c"')
        self.assertEqual(ET.parse(path).getroot().findtext("setting[@id='last']"), 'מילה')

    def test_nothing_but_noughts(self):
        """What Windows leaves of a file that was written when the power went."""
        path = self.file(b'\0' * 4096)
        self.assertTrue(self.it.own())
        self.assertFalse(path.exists(), 'Kodi makes a new one')
        self.assertEqual(len(self.said), 1)

    def test_whatever_kodi_can_read_stays(self):
        for data in (WHOLE, WHOLE.strip(), b'\xef\xbb\xbf' + WHOLE, b'<settings />', b'<settings version="2" />\n', b'<settings></settings>', WHOLE + b'<!-- mine -->\n'):
            path = self.file(data)
            self.assertFalse(self.it.own(), data[-30:])
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(self.said, [])

    def test_kodi_is_just_writing_it(self):
        path = self.file(WHOLE[:60])
        self.meanwhile = lambda: path.write_bytes(WHOLE)
        self.assertFalse(self.it.own())
        self.assertEqual(path.read_bytes(), WHOLE)

    def test_the_others_have_their_turn(self):
        self.file(WHOLE[:90], 'plugin.video.pov')
        self.file(WHOLE, 'plugin.video.otaku')
        (self.data / 'no.settings').mkdir()
        self.assertEqual(self.it.others(), ['plugin.video.pov'])
        self.assertFalse(self.it.own(), 'there is none')

    def test_before_anything_reads_them(self):
        text = (ROOT / WIZARD / 'startup.py').read_text('utf-8')
        self.assertLess(text.index('\nwhole_settings.own()\n'), text.index('if not _the_row_goes_first():\n'))


if __name__ == '__main__':
    unittest.main()
