"""Wizard 0.5.62 / Onyx 1.0.52: "השנה שלך בבילד" -- the viewer's year in numbers (year_review.py, window 1170).

Read on the device from POV's own databases (watched.db and traktcache.db: what was watched; metacache.db: names,
pictures, runtime in seconds, genres), shown in the skin's window. QA Kodi with test views put into POV's watched.db:
7 films, 16 episodes, 2 series, 24 hours, the series with 12 episodes and its poster, November, the first film.
"""
import importlib.util
import pathlib
import re
import sqlite3
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
XML = ROOT / 'skin.povil.onyx/xml'


def load():
    spec = importlib.util.spec_from_file_location('povil_year_under_test', WIZARD / 'resources/libs/year_review.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


META = {
    ('movie', '1'): {'title': 'סרט א', 'poster': 'p1', 'fanart': 'f1', 'duration': 7200, 'genre': 'דרמה, מתח'},
    ('movie', '2'): {'title': 'סרט ב', 'poster': 'p2', 'fanart': 'f2', 'duration': 5400, 'genre': 'קומדיה'},
    ('tvshow', '10'): {'title': 'סדרה', 'poster': 'sp', 'fanart': 'sf', 'duration': 2700, 'genre': 'דרמה / פשע'},
    ('tvshow', '11'): {'title': 'סדרה ב', 'poster': 'sp2', 'fanart': 'sf2', 'duration': 1800, 'genre': 'קומדיה'},
}
ROWS = [('movie', '1', '', '', '2026-02-01 20:00:00'), ('movie', '2', '', '', '2026-05-01 20:00:00'),
        ('movie', '9', '', '', '2025-12-31 20:00:00')]
ROWS += [('episode', '10', 1, e, '2026-11-%02d 21:00:00' % e) for e in range(1, 5)]
ROWS += [('episode', '11', 1, 1, '2026-03-01 21:00:00')]


class Summary(unittest.TestCase):
    def setUp(self):
        self.y = load()

    def test_the_years_numbers(self):
        n = self.y.summary(ROWS, META, 2026)
        self.assertEqual((n['films'], n['episodes'], n['shows']), ('2', '5', '2'), 'last year\'s film left out')
        # 2 h + 1.5 h of films, 4 x 45 min + 30 min of episodes = 7 h
        self.assertEqual(n['hours'], '7')
        self.assertEqual((n['top_show'], n['top_show_count'], n['top_show_poster']), ('סדרה', '4', 'sp'))
        self.assertEqual((n['month'], n['month_count']), ('נובמבר', '4'))
        self.assertEqual(n['genre'], 'דרמה', 'one genre, though POV writes them on one line')
        self.assertEqual((n['first_film'], n['first_film_poster']), ('סרט א', 'p1'))
        self.assertEqual(n['backdrop'], 'sf', 'the year\'s series behind everything')

    def test_an_episode_counts_once_and_both_records_merge(self):
        rows = ROWS + [('episode', '10', 1, 1, '2026-11-20 21:00:00'), ('movie', '1', '', '', '2026-02-01 20:00:00')]
        n = self.y.summary(rows, META, 2026)
        self.assertEqual((n['films'], n['episodes']), ('2', '5'))

    def test_films_only_and_nothing(self):
        n = self.y.summary(ROWS[:2], META, 2026)
        self.assertEqual((n['shows'], n['backdrop']), ('0', 'f2'), 'no series: the last film\'s picture')
        self.assertNotIn('top_show', n)
        n = self.y.summary([], META, 2026)
        self.assertEqual((n['films'], n['episodes'], n['hours'], n['backdrop']), ('0', '0', '0', ''))
        n = self.y.summary([('episode', '77', 1, 1, '2026-01-01 10:00:00')], {}, 2026)
        self.assertEqual((n['shows'], n['backdrop'], n['top_show']), ('1', '', ''), 'a series POV has no data for')

    def test_reads_povs_databases_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            db = pathlib.Path(folder) / 'watched.db'
            con = sqlite3.connect(str(db))
            con.execute('create table watched_status (db_type text, media_id text, season int, episode int, last_played text, title text)')
            con.execute("insert into watched_status values ('movie', '1', '', '', '2026-01-02 10:00:00', 'x')")
            con.commit()
            con.close()
            self.assertEqual(self.y._rows(str(db)), [('movie', '1', '', '', '2026-01-02 10:00:00')])
            self.assertEqual(self.y._rows(str(pathlib.Path(folder) / 'none.db')), [])

    def test_odd_data_never_breaks_it(self):
        """Reviewer, Dec 2026: a duration that is text, a genre as a list; the first film is the earliest watched."""
        meta = dict(META)
        meta[('movie', '1')] = dict(META[('movie', '1')], duration='7200', genre=['דרמה', 'מתח'])
        meta[('movie', '2')] = dict(META[('movie', '2')], duration='abc')
        n = self.y.summary(ROWS, meta, 2026)
        self.assertEqual((n['hours'], n['genre']), ('6', 'דרמה'), '2 h + no runtime for film 2 + 3.5 h of episodes')
        # film 1 watched in February and again in December: still the first film of the year
        n = self.y.summary(ROWS + [('movie', '1', '', '', '2026-12-01 20:00:00')], META, 2026)
        self.assertEqual(n['first_film'], 'סרט א')

    def test_dates_are_read_without_strptime(self):
        """Kodi's Python fails datetime.strptime from the second run in one interpreter: the year said "nothing"."""
        source = (WIZARD / 'resources/libs/year_review.py').read_text(encoding='utf-8')
        self.assertNotIn('strptime(', source.split('def _when')[1].split('def ')[0].replace('datetime.strptime from', ''))
        self.assertEqual(self.y._when('2026-11-03 21:05:09').timetuple()[:6], (2026, 11, 3, 21, 5, 9))
        self.assertEqual(self.y._when('2026-11-03').timetuple()[:3], (2026, 11, 3))
        self.assertIsNone(self.y._when(''))
        self.assertIsNone(self.y._when('bad'))

    def test_the_text_for_another_skin(self):
        text = self.y.text(self.y.summary(ROWS, META, 2026))
        self.assertIn('2 סרטים · 5 פרקים · 2 סדרות · כ-7 שעות צפייה', text)
        self.assertIn('הסדרה שלך: סדרה (4 פרקים)', text)


class Window(unittest.TestCase):
    def test_the_skin_shows_every_number_it_is_given(self):
        window = (XML / 'Custom_POVILYear.xml').read_text(encoding='utf-8')
        self.assertIn('<window type="dialog" id="1170">', window)
        spoken = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')          # (the year stands there in golden numbers, one picture a digit)
        window += ''.join(spoken.split('<variable name="%s">' % n)[1].split('</variable>')[0] for n in set(re.findall(r'\$VAR\[(\w+)', window)))
        y = load()
        for name in y.PROPS:
            # (the series' picture is shown as the backdrop: year_review puts it there)
            if name not in ('ready', 'top_show_fanart', 'first_film_poster'):
                self.assertIn('Window(home).Property(povil.year.%s)' % name, window, name)
        self.assertEqual(y.WINDOW, 1170)

    def test_the_chip_on_the_continue_screen_and_the_route(self):
        home = (XML / 'Home.xml').read_text(encoding='utf-8')
        chip = re.search(r'<control type="button" id="\d+">(?:(?!</control>).)*?<label>השנה שלך בבילד</label>(?:(?!</control>).)*?</control>',
                         home, re.S).group(0)
        self.assertIn('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=year_review)', chip)
        self.assertIn('System.AddonIsEnabled(plugin.program.kodipovilwizard)', chip)
        self.assertIn('String.IsEqual(Window(home).Property(povil.tab),continue)', chip)
        default = (WIZARD / 'default.py').read_text(encoding='utf-8')
        self.assertIn("_query.get('mode') == 'year_review'", default)
        self.assertIn('<name>povil_rank_small</name>', (XML / 'Font.xml').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
