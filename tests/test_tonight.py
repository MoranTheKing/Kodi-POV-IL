"""Wizard 0.5.60: "מה רואים הערב?" -- three titles drawn from POV's own lists (tonight.py).

The owner approved the idea in Dec 2026. The lists are asked through Kodi's JSON-RPC (POV's own Hebrew names, pictures
and plots; whatever the build does to POV's lists applies), watched titles and the "next page" line are left out, three
are drawn, one more line draws again -- new titles first, until the lists run out. A film is started as POV starts it,
a series opens on its seasons.
"""
import importlib.util
import json
import pathlib
import random
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
POV = 'plugin://plugin.video.pov/'


def load():
    spec = importlib.util.spec_from_file_location('povil_tonight_under_test', WIZARD / 'resources/libs/tonight.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def film(n, playcount=0, **extra):
    item = {'file': POV + '?mode=playback.media&tmdb_id=%d' % n, 'filetype': 'file', 'label': 'סרט %d' % n, 'title': 'סרט %d' % n,
            'year': 2020 + n % 5, 'rating': 6.0 + n % 3, 'plot': 'תקציר\nשל  סרט %d' % n, 'genre': ['דרמה', 'מתח', 'פשע', 'אקשן'],
            'playcount': playcount, 'art': {'poster': 'image://poster%d/' % n}}
    item.update(extra)
    return item


class Kodi(object):
    def __init__(self, picks, lists):
        self.picks, self.lists, self.asked, self.shown, self.ran, self.oks = list(picks), lists, [], [], [], []

    def rpc(self, request):
        req = json.loads(request)
        self.asked.append(req['params']['directory'])
        files = self.lists.get(req['params']['directory'])
        if files is None:
            return json.dumps({'error': {'code': -1}})
        return json.dumps({'result': {'files': files}})

    def select(self, heading, lines, useDetails=False):
        self.shown.append((heading, lines, useDetails))
        return self.picks.pop(0)

    def ok(self, *a):
        self.oks.append(a)

    def run(self, module, kind='movie', seed=7):
        return module.run(kind, dialog=self, rpc=self.rpc, builtin=self.ran.append,
                          make_item=lambda label, second, picture: (label, second, picture), rng=random.Random(seed))


class HomePreview(unittest.TestCase):
    def test_only_the_owned_home_trailer_allows_entry_during_video(self):
        import ast
        from unittest.mock import Mock
        script = ROOT / 'skin.povil.onyx/scripts/tonight23.py'
        module = ast.parse(script.read_text(encoding='utf-8-sig'))
        module.body = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == 'can_open']
        scope = {'xbmc': Mock()}
        exec(compile(module, str(script), 'exec'), scope)
        check = scope['can_open']
        u = Mock()
        u.vis.return_value = False
        self.assertTrue(check(u))
        u.vis.return_value = True
        player = scope['xbmc'].Player.return_value
        player.getPlayingFile.return_value = 'movie'
        u.p.return_value = 'preview'
        self.assertFalse(check(u))
        player.getPlayingFile.return_value = 'preview'
        self.assertTrue(check(u))
        player.getPlayingFile.side_effect = RuntimeError()
        self.assertFalse(check(u))
        player.stop.assert_not_called()


class Tonight(unittest.TestCase):
    def setUp(self):
        self.t = load()
        base = POV + '?mode=build_movie_list&action='
        self.lists = {
            base + 'tmdb_movies_popular': [film(n) for n in range(1, 7)] + [
                {'file': POV + '?mode=build_movie_list&new_page=2', 'filetype': 'directory', 'label': 'עוד'}],
            base + 'tmdb_movies_trending': [film(3), film(7, playcount=1), film(8)],
        }

    def test_three_titles_with_their_pictures_and_one_line_to_draw_again(self):
        kodi = Kodi([0], self.lists)
        opened = kodi.run(self.t)
        heading, lines, details = kodi.shown[0]
        self.assertEqual(heading, 'מה רואים הערב?')
        self.assertTrue(details, 'with pictures')
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[3][0], self.t.AGAIN)
        label, second, picture = lines[0]
        self.assertRegex(label, r'^\[B\]סרט \d\[/B\] \(202\d\)  ·  \[COLOR FFD9B77E\]\d\.\d\[/COLOR\]$')
        self.assertNotIn('★', label, 'the skin\'s font has no star')
        self.assertTrue(second.startswith('דרמה / מתח / פשע  ·  תקציר של סרט'), 'three genres, the plot on one line')
        self.assertTrue(picture.startswith('image://poster'))
        self.assertEqual(kodi.ran, ['RunPlugin("%s")' % opened['file']], 'a film: as POV starts it')
        self.assertEqual(self.t.open_action({'file': 'plugin://x/?a=1,2&b="c"', 'filetype': 'file'}),
                         'RunPlugin("plugin://x/?a=1,2&b=%22c%22")', 'a comma or a quote cannot cut the built-in')

    def test_a_long_plot_is_cut_at_a_word_to_fit_the_dialog(self):
        long = film(1, plot='מילה ' * 80)
        _label, second, _picture = self.t.line(long)
        self.assertTrue(second.endswith('מילה...'), second[-20:])
        self.assertLessEqual(len(second), self.t.SECOND_LINE + len('דרמה / מתח / פשע  ·  ') + 3)
        short = self.t.line(film(2))[1]
        self.assertFalse(short.endswith('...'))

    def test_the_lists_are_povs_own_and_what_was_watched_is_left_out(self):
        kodi = Kodi([-1], self.lists)
        pool = self.t.titles(kodi.rpc, 'movie')
        self.assertEqual(kodi.asked[0], POV + '?mode=build_movie_list&action=tmdb_movies_popular')
        self.assertEqual(len(kodi.asked), 3, 'popular, trending, premieres (one of them did not answer)')
        self.assertEqual(sorted(item['title'] for item in pool), ['סרט %d' % n for n in (1, 2, 3, 4, 5, 6, 8)],
                         'each title once, no watched film, no "next page" line')

    def test_again_brings_titles_not_shown_yet(self):
        kodi = Kodi([3, 3, -1], self.lists)
        self.assertIsNone(kodi.run(self.t))
        first, second, third = [set(line[0] for line in lines[:-1]) for _h, lines, _d in kodi.shown]
        self.assertFalse(first & second)
        self.assertEqual(len(first | second), 6)
        self.assertEqual(len(third), 1, 'the seventh, the last one not shown yet')
        self.assertEqual(kodi.ran, [], 'Back opens nothing')

    def test_a_series_opens_on_its_seasons(self):
        base = POV + '?mode=build_tvshow_list&action='
        show = {'file': POV + '?mode=build_season_list&tmdb_id=5', 'filetype': 'directory', 'label': 'סדרה', 'title': 'סדרה'}
        kodi = Kodi([0], {base + 'trakt_tv_trending': [show]})
        kodi.run(self.t, 'tv')
        self.assertEqual(kodi.ran, ['ActivateWindow(Videos,"%s",return)' % show['file']])
        self.assertEqual(len(kodi.shown[0][1]), 2, 'one title and the line to draw again')

    def test_nothing_from_pov_says_so(self):
        kodi = Kodi([], {})
        self.assertIsNone(kodi.run(self.t))
        self.assertEqual(len(kodi.oks), 1)
        self.assertEqual(kodi.shown, [])

    def test_an_unknown_kind_is_films(self):
        kodi = Kodi([-1], self.lists)
        kodi.run(self.t, 'anything')
        self.assertIn('build_movie_list', kodi.asked[0])

    def test_the_wizard_routes_it_before_its_menus(self):
        default = (WIZARD / 'default.py').read_text(encoding='utf-8')
        self.assertIn("_query.get('mode') == 'tonight'", default)
        self.assertLess(default.index("'tonight'"), default.index('router.Router()'))


if __name__ == '__main__':
    unittest.main()
