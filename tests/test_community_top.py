"""Wizard 0.5.64 / Onyx 1.0.54: "הכי נצפים אצלנו" -- the build's own Top 10 (community_top.py, pov_my_lists.py).

The owner's OK, 5 Dec 2026: anonymous and on for everyone (an off switch), a film or an episode counts after 10 minutes
of watching, in POV or in Umbrella. What leaves the device: the kind, the TMDb id and a value made here from the
device's random id and the day.
"""
import importlib.util
import json
import pathlib
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
XML = ROOT / 'skin.povil.onyx/xml'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def community():
    return load(WIZARD / 'resources/libs/community_top.py', 'povil_community_under_test')


class Sending(unittest.TestCase):
    def setUp(self):
        self.c = community()
        self.folder = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.folder.name) / 'community.json'

    def tearDown(self):
        self.folder.cleanup()

    def test_what_counts(self):
        p = self.c.what_plays
        self.assertEqual(p('movie', '603'), ('movie', 603))
        self.assertEqual(p('episode', '1399'), ('tv', 1399), 'an episode counts for its series (POV and Umbrella give its id)')
        for media, tmdb in (('tvshow', '1399'), ('', '603'), ('movie', ''), ('movie', 'tt0133093'), ('movie', '-5'),
                            ('movie', '0'), ('movie', '100000000'), ('video', '603')):
            self.assertIsNone(p(media, tmdb), (media, tmdb))
        # Kodi's own library: an episode's TMDb id is the episode's own there, not its series' (reviewer)
        self.assertIsNone(p('episode', '62085', 1234))
        self.assertIsNone(p('movie', '603', 7))
        self.assertEqual(p('movie', '603', -1), ('movie', 603), 'POV / Umbrella: no library id')

    def test_the_device_value_changes_every_day_and_title(self):
        state = self.c.State(str(self.path))
        self.assertRegex(state.secret, r'^[0-9a-f]{32}$')
        a = self.c.device_value(state.secret, 20000, ('movie', 603))
        others = (self.c.device_value(state.secret, 20001, ('movie', 603)), self.c.device_value(state.secret, 20000, ('movie', 604)),
                  self.c.device_value(state.secret, 20000, ('tv', 603)))
        self.assertRegex(a, r'^[0-9a-f]{16}$')
        self.assertNotIn(a, others)
        self.assertNotIn(a, state.secret)
        self.assertEqual(self.c.State(str(self.path)).secret, state.secret, 'kept on the device')

    def test_once_a_day_per_title(self):
        sent = []

        def send(url, version, body=None):
            sent.append((url, body))
            return 200, b'{"ok":true}'
        state = self.c.State(str(self.path))
        day = 20000 * 86400 + 3600
        self.assertTrue(self.c.report('https://pool.example', ('movie', 603), state, day, '0.5.64', send))
        self.assertFalse(self.c.report('https://pool.example', ('movie', 603), state, day + 60, '0.5.64', send))
        self.assertTrue(self.c.report('https://pool.example', ('tv', 603), state, day + 60, '0.5.64', send))
        self.assertTrue(self.c.report('https://pool.example', ('movie', 603), state, day + 86400, '0.5.64', send), 'the next day')
        self.assertEqual([u for u, _b in sent], ['https://pool.example/watch'] * 3)
        body = sent[0][1]
        self.assertEqual(sorted(body), ['d', 'id', 'k'], 'nothing but the kind, the id and the day\'s value')
        self.assertEqual((body['k'], body['id']), ('movie', 603))
        self.assertEqual(body['d'], self.c.device_value(state.secret, 20000, ('movie', 603)))
        # a refused report is not marked: it may go again
        self.assertFalse(self.c.report('https://pool.example', ('movie', 1), state, day, '0.5.64', lambda *a: (429, b'')))
        self.assertTrue(state.due(('movie', 1), 20000))
        self.assertFalse(self.c.report('', ('movie', 2), state, day, '0.5.64', send), 'no MoranSubs: nothing sent')

    def test_the_top_answers(self):
        answers = {'movie': (200, json.dumps({'ok': True, 'items': [{'id': i, 'n': 9} for i in range(1, 13)]}).encode()),
                   'tv': (200, b'{"ok":true,"items":[{"id":"7"},{"id":8},{"x":1},{"id":-3}]}')}
        found = self.c.fetch_top('https://pool.example', '0.5.64', lambda url, v, body=None: answers[url.split('k=')[1]])
        self.assertEqual(found, {'movie': list(range(1, 11)), 'tv': [8]})
        found = self.c.fetch_top('https://pool.example', '0.5.64', lambda url, v, body=None: (503, b''))
        self.assertEqual(found, {}, 'nothing new: the last list stays')
        asked = []
        self.c.fetch_top('https://pool.example', '0.5.64', lambda url, v, body=None: asked.append(url) or answers['movie'],
                         stop=lambda: bool(asked))
        self.assertEqual(len(asked), 1, 'Kodi is closing: the second request is not made')
        self.assertLessEqual(self.c.TIMEOUT_S, 5)

    def test_the_list_file_and_the_home(self):
        path = str(pathlib.Path(self.folder.name) / 'community_top.json')
        data = self.c.write_top(path, {'movie': list(range(1, 11)), 'tv': [1, 2]}, 1000)
        self.assertEqual(self.c.write_top(path, {'tv': list(range(5, 15))}, 2000)['movie'], list(range(1, 11)), 'a kind not answered stays')

        class Home(object):
            props = {}

            def setProperty(self, k, v):
                self.props[k] = v
        home = Home()
        self.c.show_props(home, data)
        self.assertEqual(home.props, {'povil.community.movie': '1', 'povil.community.tv': ''}, 'from five titles (the owner: soon)')
        self.assertEqual(self.c.FULL, 5)
        self.assertLessEqual(self.c.TOP_EVERY_S, 3 * 3600, 'every 3 hours (the owner: often)')
        mylists = load(WIZARD / 'resources/libs/patches/pov_my_lists.py', 'povil_mylists_under_test')
        self.assertEqual(mylists.community_ids('movie', path), list(range(1, 11)))
        self.assertEqual(mylists.community_ids('tv', path), list(range(5, 15)))
        self.assertEqual(mylists.community_ids('movie', path + '.none'), [])

    def test_the_servers_address_comes_from_moransubs(self):
        """Never written in the Wizard: read from the installed MoranSubs' pool.py (its POOL_URL)."""
        for folder in ('addons/service.subtitles.kodipovilai', 'service.subtitles.kodipovilai'):
            pool = ROOT / folder / 'resources/lib/pool.py'
            if pool.is_file():
                base = self.c.worker_base(pool.read_text(encoding='utf-8'))
                self.assertTrue(base.startswith('https://') and not base.endswith('/'), folder)
        self.assertEqual(self.c.worker_base("POOL_URL = 'http://plain'\n"), '')
        source = (WIZARD / 'resources/libs/community_top.py').read_text(encoding='utf-8')
        self.assertNotIn('workers.dev', source)
        self.assertNotIn('base', re.findall(r"log\((.*)\)", source)[-1], 'no address in the log')


class Places(unittest.TestCase):
    def test_two_digit_places_stand_beside_the_poster(self):
        """The owner, Dec 2026: on the 10th title only the 0 showed -- its 1 stood behind the poster."""
        import struct
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        self.assertIn('Integer.IsGreaterOrEqual(ListItem.Property(povil_rank),1) + Integer.IsLessOrEqual(ListItem.Property(povil_rank),9)', includes)
        self.assertIn('Integer.IsGreaterOrEqual(ListItem.Property(povil_rank),10) + Integer.IsLessOrEqual(ListItem.Property(povil_rank),30)', includes)

        def size(n):
            with open(str(ROOT / ('skin.povil.onyx/media/povil/rank/%d.png' % n)), 'rb') as f:
                return struct.unpack('>II', f.read(24)[16:24])
        self.assertLess(size(10)[0], size(1)[0] * 1.1, 'two digits drawn narrow')


class Wiring(unittest.TestCase):
    def test_pov_builds_the_two_lists(self):
        mylists = load(WIZARD / 'resources/libs/patches/pov_my_lists.py', 'povil_mylists_wiring')

        class Instance(object):
            action, id_type, list, new_page = 'povil_community_movies', 'trakt_dict', ['x'], {'new_page': '2'}
        item = Instance()
        self.assertTrue(mylists._community(item))
        self.assertEqual((item.id_type, item.new_page), ('tmdb_id', {}))
        item.action = 'tmdb_my_movies'
        self.assertFalse(mylists._community(item))

    def test_a_changed_list_on_the_home_asks_the_rows_again(self):
        ct = community()
        five, six = [1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 6]
        self.assertTrue(ct.changed_on_home({'movie': [1, 2, 3, 4, 5, 6, 7, 8], 'tv': five},
                                           {'movie': list(range(1, 11)), 'tv': five}))
        self.assertTrue(ct.changed_on_home({'tv': five}, {'tv': [5, 4, 3, 2, 1]}))      # another order
        self.assertFalse(ct.changed_on_home({'movie': six, 'tv': five}, {'movie': six, 'tv': five}))
        self.assertFalse(ct.changed_on_home({'movie': [1, 2]}, {'movie': six}))         # turns on: a new address
        self.assertFalse(ct.changed_on_home({'movie': six}, {'movie': [1, 2]}))         # turns off: Trakt's again
        self.assertFalse(ct.changed_on_home({}, {'movie': six}))
        # the same refresh the saved lists use, and only after the file is old enough to be proven by its time
        snap = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs' / 'patches' / 'pov_list_snapshot.py').read_text(encoding='utf-8')
        self.assertIn("xbmc.executebuiltin('%s')" % ct.REFRESH_ROWS, snap)
        self.assertIn('FRESH_STAT_S = 2.0', snap)
        self.assertGreater(ct.REFRESH_AFTER_S, 2)
        src = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs' / 'community_top.py').read_text(encoding='utf-8')
        body = src[src.index('def watch():'):]
        self.assertLess(body.index('write_top(top_path'), body.index('xbmc.executebuiltin(REFRESH_ROWS)'))
        self.assertIn("changed_on_home(before, last) and xbmc.getSkinDir() in (ONYX, 'skin.povil.onyx2')", body)

    def test_asked_for_soon_and_over_a_home_trailer(self):
        # Wizard 0.5.70 (the owner, 6 Dec 2026: "why not much earlier?"): half a minute after the start, and a trailer
        # over the home does not hold the ask back; a film or an episode still does
        ct = community()
        self.assertLessEqual(ct.FIRST_TOP_S, 30)
        self.assertTrue(ct.may_ask(False, ''))
        self.assertTrue(ct.may_ask(True, 'abc123'))
        self.assertFalse(ct.may_ask(True, ''))
        source = (WIZARD / 'resources/libs/community_top.py').read_text(encoding='utf-8')
        self.assertIn("may_ask(xbmc.getCondVisibility('Player.HasVideo'), home.getProperty('povil.tr.on'))", source)
        self.assertNotIn("next_top and not xbmc.getCondVisibility('Player.HasVideo')", source)

    def test_the_service_and_the_switch(self):
        startup = (WIZARD / 'startup.py').read_text(encoding='utf-8')
        self.assertIn("_start_watch('POVILCommunity', _community_watch)", startup)
        settings = (WIZARD / 'resources/settings.xml').read_text(encoding='utf-8')
        self.assertRegex(settings, r'<setting id="community_share" type="bool" [^>]*default="true"/>')

    def test_the_top_row_switches_only_while_full(self):
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        for kind, own, trakt in (('movie', 'povil_community_movies', 'trakt_movies_most_watched'),
                                 ('tv', 'povil_community_tvshows', 'trakt_tv_most_watched')):
            on = 'System.AddonIsEnabled(plugin.program.kodipovilwizard) + String.IsEqual(Window(home).Property(povil.community.%s),1)' % kind
            own_values = re.findall(r'<value condition="([^"]*)">[^<]*action=%s&amp;povil_top=10' % own, includes)
            trakt_values = re.findall(r'<value condition="([^"]*)">[^<]*action=%s&amp;povil_top=10' % trakt, includes)
            self.assertTrue(own_values and trakt_values, kind)
            self.assertTrue(all(on in c and '![' + on + ']' not in c for c in own_values), kind)
            self.assertTrue(all('![' + on + ']' in c for c in trakt_values), 'Trakt\'s otherwise, and without the Wizard')
        # by the build's name (the owner: "is it made clear it is our build's?"), and its place line too
        self.assertIn('הסרטים הכי נצפים [COLOR FFFFD799]בבילד[/COLOR] השבוע', includes)
        self.assertIn('הסדרות הכי נצפות [COLOR FFFFD799]בבילד[/COLOR] השבוע', includes)
        self.assertIn('בבילד השבוע</value>', includes)
        self.assertNotIn('אצלנו השבוע', includes)


if __name__ == '__main__':
    unittest.main()
