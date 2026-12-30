"""A line that the model corrected and left standing twice, "old. -> new.", keeps its last version only (0.3.139).

Seen in the test Kodi on 30 Dec 2026: "הוא גרים ברחוב מיינסטריט 12. -> הוא גר ברחוב מיינסטריט 12." on the screen, and
18 different lines like it in 12 of the 253 Hebrew files it had kept, six of those files from the community pool.
(The model's working in English, with an answer somewhere in it, is test_reasoning_leak.py and test_leak_rescue.py.)
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'tests') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tests'))

import test_ai_parts as parts  # noqa: E402
import test_leak_rescue as rescue  # noqa: E402

RLE, PDF = chr(0x202b), chr(0x202c)
srt_text = rescue.srt_text

# what stood in the files, and what must stand there
SEEN = (
    ('הוא גרים ברחוב מיינסטריט 12. -> הוא גר ברחוב מיינסטריט 12.', 'הוא גר ברחוב מיינסטריט 12.'),
    ('תודה שבאקתם. -> תודה שבאקתם -> תודה שבאתם.', 'תודה שבאתם.'),
    ('זה יצטרך ללמד אותי להיות מפרמו,\nבקום מניו יורק. -> במקום מניו יורק.',
     'זה יצטרך ללמד אותי להיות מפרמו,\nבמקום מניו יורק.'),
    ('חכה רגע.\n- יש לו דברים טובים יותר לעשות, -> יש להם דברים טובים יותר לעשות,',
     'חכה רגע.\n- יש להם דברים טובים יותר לעשות,'),
    ('- לוגאן, אתה חי? ראינו איך הם הכהו אותך. -> - לוגאן, אתה חי? ראינו איך הם היכו אותך.\n- כן. מה המצב?',
     '- לוגאן, אתה חי? ראינו איך הם היכו אותך.\n- כן. מה המצב?'),
    ('הישארי בצלי, ותה-> הישארי בצלי, ותהיי', 'הישארי בצלי, ותהיי'),
    ('הוא אמאר ששמיים יפלו אש. -> הוא אמר שאש תיפול מהשמים.', 'הוא אמר שאש תיפול מהשמים.'),
    # only the end of the line was written again
    ('אני רק אומר שאם פרופסור אקס היה מדבר ככה, אולי מישהו היה מסתדר. -> אולי מישהו היה מסיים לימודים.',
     'אני רק אומר שאם פרופסור אקס היה מדבר ככה, אולי מישהו היה מסיים לימודים.'),
    ('זה בא! הישאר כאן ותכסה אות\u129d. -> זה בא! הישאר כאן ותכסה אותי. אני אטפל במשימה לבד.',
     'זה בא! הישאר כאן ותכסה אותי. אני אטפל במשימה לבד.'),
    # as 'reverse' writes them: the end mark in front, the dialogue dash behind
    ('?אתה מצפה ממני לרצוח את פול? -> אתם מצפים ממני לרצוח את פול', '?אתם מצפים ממני לרצוח את פול'),
    ('.מרתה סטיוארט -\n.לזלזל במרתה סטיוארט. -> לעזאזל עם מרתה סטיוארט -',
     '.מרתה סטיוארט -\n.לעזאזל עם מרתה סטיוארט -'),
    ('.לוגאן, אתה חי? ראינו איך הם הכהו אותך. -> - לוגאן, אתה חי? ראינו איך הם היכו אותך -',
     '.לוגאן, אתה חי? ראינו איך הם היכו אותך -'),
    ('-> הוא גרים כאן. -> הוא גר כאן.', 'הוא גר כאן.'),
    ("(Cheryl's got fire inside her.) -> שריל בוערת מבפנים.", 'שריל בוערת מבפנים.'),
)
# five versions, as they stood
CHAIN = ('היא מבריחה את הפליז בטיטאניק. -> היא מבריחה את הרהיטים בטיטאניק. -> היא מבריחה את הפליז שעל הטיטאניק. -> '
         'היא מצחקת את הפליז בטיטאניק. -> היא מבריקה את הפליז על הטיטאניק.')
# lines with an arrow that nobody corrected
KEPT = ('ט.ס -> אדריאן --', 'א -> ט.ס --', 'לונדון -> פריז', 'יציאה צפונית -> יציאה דרומית', 'מתל אביב -> לתל אביב',
        'קו 1 צפון -> קו 2 צפון', 'Exit -> יציאה', 'הפונקציה היא x -> y והכול תקין.', '-> לך שמאלה',
        'לחץ Start -> Settings', 'הסיסמה היא "Wait->Go".')


class Settled(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tr, cls.mods = rescue._load()
        cls.srt = cls.tr.srt

    def bodies(self, text):
        return [self.srt.block_text_only(b) for b in self.srt.parse_blocks(text)]

    def settled(self, body, source=None):
        out = self.srt.settle_redrafts(srt_text('שלום.', body, 'להתראות.'),
                                       source and srt_text('Hello.', source, 'Goodbye.'))
        first, body, last = self.bodies(out)
        self.assertEqual((first, last), ('שלום.', 'להתראות.'))
        return body

    def test_the_last_version_stays(self):
        for body, wanted in SEEN + ((CHAIN, 'היא מבריקה את הפליז על הטיטאניק.'),):
            with self.subTest(body=body):
                self.assertEqual(self.settled(body), wanted)
                self.assertEqual(self.settled(wanted), wanted)          # and once more changes nothing
                self.assertEqual(self.settled(body, 'He said so.'), wanted)

    def test_as_it_stands_in_a_kept_file(self):
        """Every line there is wrapped in the marks of its direction; a position and italics stay too."""
        for lead, tail in ((RLE, PDF), ('{\\an8}' + RLE, PDF), ('<i>', '</i>'), (RLE + '<i>', '</i>' + PDF)):
            self.assertEqual(self.settled(lead + 'הוא גרים כאן, לא? -> הוא גר כאן, לא?' + tail),
                             lead + 'הוא גר כאן, לא?' + tail)
        self.assertEqual(self.settled('<i>הוא גרים כאן.</i> -> <i>הוא גר כאן.</i>'), '<i>הוא גר כאן.</i>')
        self.assertEqual(self.settled('{\\an8}<i>הוא גרים כאן.</i> -> <i>הוא גר כאן.</i>'), '{\\an8}<i>הוא גר כאן.</i>')
        self.assertEqual(self.settled('{\\an8}<i>הוא גרים כאן.</i> -> הוא גר כאן.'), '{\\an8}הוא גר כאן.')

    def test_the_whole_cue_written_again(self):
        """Not only its last line: what stood above goes as well, unless somebody else says it."""
        for body, wanted in (
                ('הוא הלך הביתה\nואז חזרה לעבודה. -> הוא הלך הביתה ואז חזר לעבודה.', 'הוא הלך הביתה ואז חזר לעבודה.'),
                ('הם הלך הביתה\nואז חזרה לעבודה. -> הוא הלך הביתה\nואז חזר לעבודה.', 'הוא הלך הביתה\nואז חזר לעבודה.'),
                ('<i>הוא הלך הביתה\nואז חזרה לעבודה. -> הוא הלך הביתה ואז חזר לעבודה.</i>',
                 '<i>הוא הלך הביתה ואז חזר לעבודה.</i>'),
                ('?ולמה שאעשה זאת\n?[Lama she-e\'ese zot?] -> ולמה שאעשה זאת', '?ולמה שאעשה זאת'),
                ('לא, לא, לא.\nלא, לא, לאא! -> לא, לא, לא!', 'לא, לא, לא.\nלא, לא, לא!'),
                ('- הוא הלך הביתה.\n- הוא חזרה. -> הוא הלך הביתה?', '- הוא הלך הביתה.\n- הוא הלך הביתה?'),
                ('הוא הלך הביתה.\nואז חזרה. -> ואז הוא חזר.', 'הוא הלך הביתה.\nואז הוא חזר.')):
            with self.subTest(body=body):
                self.assertEqual(self.settled(body, 'He went home and came back.'), wanted)

    def test_a_line_that_nobody_corrected(self):
        for body in KEPT:
            with self.subTest(body=body):
                self.assertEqual(self.settled(body), body)

    def test_the_source_line_decides(self):
        """An arrow there: it belongs there. None: nobody but the model wrote it, however little the two are alike."""
        body = 'שהשבבים ייפלו לאן שייפלו. -> שמה שיהיה יהיה.'
        self.assertEqual(self.settled(body), body)
        self.assertEqual(self.settled(body, 'Let the chips fall where they may.'), 'שמה שיהיה יהיה.')
        self.assertEqual(self.settled('מה? -> איך?', 'How?'), 'איך?')
        self.assertEqual(self.settled('Exit -> יציאה', '<i>Exit</i>'), 'יציאה')
        self.assertEqual(self.settled('הוא גרים כאן -> הוא גר כאן', 'He lives here'), 'הוא גר כאן')
        body = 'לוחצים על הכפתור -> התפריט נפתח'                         # not a correction: its own way to say it
        self.assertEqual(self.settled(body, 'Press the button and the menu opens'), body)
        for arrow in ('->', '=>', '\u2192', '>', '\u25ba'):
            for body, _wanted in SEEN:
                self.assertEqual(self.settled(body, 'This %s that' % arrow), body)

    def test_an_arrow_between_two_sentences(self):
        """Nothing stands twice in a cue that has no more pieces than its source, unless the two are alike."""
        for body, source in (('איפה? -> שם.', 'Where? There.'),
                             ('הלכתי הביתה. -> חזרתי מאוחר.', 'I went home. I came back late.'),
                             ('קמח. -> ביצים. -> סוכר.', 'Flour. Eggs. Sugar.'),
                             ('קמח, -> ביצים, -> סוכר.', '- Narrator: Flour, eggs, sugar.'),
                             ('לא.\nאיפה? -> שם.', 'No.\nWhere? There.'),
                             ('<i>איפה? -> שם.</i>', '<i>Where? There.</i>'),
                             ('OK. -> בוא נלך.', "OK. Let's go.")):
            with self.subTest(body=body):
                self.assertEqual(self.settled(body, source), body)
        for body, source, wanted in (
                ('איפה? -> לאן?', 'MARK: Where?', 'לאן?'),              # his name is no piece of it
                ('<i>איפה?</i> -> <i>לאן?</i>', '<i>Where to?</i>', '<i>לאן?</i>'),
                ('כן. לא.\nאיפה? -> לאן?', 'Yes. No.\nWhere?', 'כן. לא.\nלאן?'),
                ('מר סמית עזבה. -> מר סמית עזב.', 'Mr. Smith left.', 'מר סמית עזב.')):
            with self.subTest(body=body):
                self.assertEqual(self.settled(body, source), wanted)

    def test_a_mark_in_front_of_both_stands_there_once(self):
        for body, wanted in (('.הוא גרים כאן -> .הוא גר כאן', '.הוא גר כאן'),
                             ('...ואז הוא חזרה. -> ...ואז הוא חזר.', '...ואז הוא חזר.'),
                             ('...ואז הוא חזרה. -> ואז הוא חזר.', '...ואז הוא חזר.'),
                             ('- ...ואז הוא חזרה. -> - ...ואז הוא חזר.', '- ...ואז הוא חזר.'),
                             ('{\\an8}<font color="#f.0">...ואז הוא חזרה. -> ...ואז הוא חזר.</font>',
                              '{\\an8}<font color="#f.0">...ואז הוא חזר.</font>')):
            with self.subTest(body=body):
                self.assertEqual(self.settled(body, 'And then he came back'), wanted)

    def test_a_piece_is_never_taken_for_the_line(self):
        self.assertEqual(self.settled('הוא הלך אתמול לבית של אמא שלו. -> הביתה', 'He went home to Mom.'),
                         'הוא הלך אתמול לבית של אמא שלו.')
        self.assertEqual(self.settled('אני יודע שאף אחד פה לא מוכן להקשיב לי יותר. -> אני יודע.', 'I know nobody listens.'),
                         'אני יודע שאף אחד פה לא מוכן להקשיב לי יותר.')
        self.assertEqual(self.settled('נתראה מחר. -> Wait, song lyrics', 'See you.'),
                         'נתראה מחר. -> Wait, song lyrics')              # test_leak_rescue.py's matter
        for body in ('נואשות אני רוצה לעזור. (Michel to Emily, Emily is female -> אין לך)', 'אני רוצה לעזור. (אני רוצה -> אני רוצה לעזור)',
                     'אני רוצה לעזור. [אני רוצה -> אני רוצה לעזור]', 'נתראה מחר. -> נתראה. Too short, keep the first'):
            self.assertEqual(self.settled(body, 'I want to help.'), body)

    def test_everything_else_stays_as_it_was(self):
        """The same object where there is no arrow; the source is asked for only when there is one."""
        text = srt_text('שלום.', 'מה שלומך?')
        asked = mock.Mock(return_value='')
        self.assertIs(self.srt.settle_redrafts(text, asked), text)
        self.assertFalse(asked.called)
        text = srt_text('שלום.', KEPT[0], 'להתראות.')
        self.assertIs(self.srt.settle_redrafts(text), text)
        asked = mock.Mock(return_value=srt_text('Hello.', 'Let the chips fall.'))
        out = self.srt.settle_redrafts(srt_text('שלום.', 'שהשבבים ייפלו. -> מה שיהיה יהיה.'), asked)
        self.assertEqual((asked.call_count, self.bodies(out)), (1, ['שלום.', 'מה שיהיה יהיה.']))
        for text in (None, '', 'שלום -> שלום'):
            self.assertEqual(self.srt.settle_redrafts(text), text)
        broken = mock.Mock(side_effect=OSError('test: the source file is gone'))
        self.assertIn('->', self.srt.settle_redrafts(srt_text(SEEN[0][0]), broken))

    def test_a_kept_file_is_put_right_when_it_is_taken(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, 'x.he.srt')
        source = srt_text('He lives here.', 'Let the chips fall where they may.', 'Goodbye.')
        for ai_output, wanted in ((True, ['הוא גר ברחוב מיינסטריט 12.', 'שמה שיהיה יהיה.', 'להתראות.']),
                                  (False, [SEEN[0][0], 'שהשבבים ייפלו לאן שייפלו. -> שמה שיהיה יהיה.', 'להתראות.'])):
            Path(path).write_text(srt_text(SEEN[0][0], 'שהשבבים ייפלו לאן שייפלו. -> שמה שיהיה יהיה.', 'להתראות.'),
                                  encoding='utf-8')
            marks = self.srt.fix_rtl_punctuation
            with mock.patch.dict(sys.modules, self.mods), mock.patch.object(
                    self.srt, 'fix_rtl_punctuation', lambda body, legacy_engine=False: marks(body, mode='rtl_base')):
                self.tr._reapply_rtl_fix_in_place(path, ai_output=ai_output, source=lambda: source, source_lang='en')
            got = [''.join(c for c in b if c not in RLE + PDF)
                   for b in self.bodies(Path(path).read_text(encoding='utf-8'))]
            self.assertEqual(got, wanted)                                # somebody else's subtitle is his own


class Twice(parts.Evening):
    """An evening on which the model corrects a line in every part."""

    def generate(self, **kw):
        out = parts.Evening.generate(self, **kw)
        blocks = self.t.srt.parse_blocks(out)
        for i in (2, 9):
            head, text = blocks[i].rsplit('\n', 1)
            blocks[i] = '%s\n%s -> %s' % (head, text.replace('שורה בעברית', 'שורות בעברית'), text)
        return '\n\n'.join(blocks) + '\n'


class TheWholeTranslation(unittest.TestCase):

    def test_the_viewer_and_the_kept_file_get_one_version(self):
        mods = parts.kodi._load()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        evening = Twice(mods, folder).run()
        self.assertEqual(len(evening.asked), parts.PARTS)                # not a request more for it
        self.assertTrue(evening.views and evening.saved)
        for text in [text for _at, text in evening.views] + list(evening.saved.values()):
            lines = [line for line in text.splitlines() if '->' in line and '-->' not in line]
            self.assertEqual(lines, [])
            self.assertNotIn('שורות בעברית', text)
        self.assertEqual(set(text.count('שורה בעברית') for text in evening.saved.values()), {parts.COUNT})


if __name__ == '__main__':
    unittest.main()
