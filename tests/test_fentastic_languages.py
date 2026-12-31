# -*- coding: utf-8 -*-
"""FENtastic's player names the language of the sound and of the subtitle in Hebrew. Kodi 21 says "heb", Kodi 22 says "he"."""
import re
import unittest
from pathlib import Path

XML = Path(__file__).resolve().parents[1] / 'skin.fentastic' / 'xml' / 'Variables.xml'


class Languages(unittest.TestCase):
    def test_both_kodis(self):
        text = XML.read_text(encoding='utf-8')           # (read as text: Kodi's own reader forgives what Python's does not in this file)
        for name, label in (('_FixaudiolangugeOsd', 'VideoPlayer.AudioLanguage'), ('_FixsublanguageOsd', 'VideoPlayer.SubtitlesLanguage')):
            whole = re.search(r'(?s)<variable name="%s">(.*?)</variable>' % name, text).group(1)
            *known, rest = re.findall(r'<value(?: condition="([^"]*)")?>([^<]*)</value>', whole)
            says = {code: word for condition, word in known for code in re.findall(r'String\.IsEqual\(%s,(\w+)\)' % re.escape(label), condition)}
            self.assertEqual(says, {'eng': 'אנגלית', 'en': 'אנגלית', 'heb': 'עברית', 'he': 'עברית', 'ita': 'איטלקית', 'it': 'איטלקית'})
            self.assertEqual(rest, ('', '$INFO[%s]' % label))


if __name__ == '__main__':
    unittest.main()
