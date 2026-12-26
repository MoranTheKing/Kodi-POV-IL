"""Wizard 0.5.108: after "change source" the film goes on from the same minute (patches/source_place.py).

A viewer, 26 Dec 2026: "if I change the source the film starts from the beginning and not from the point where I
stopped". POV keeps a place only from 5% of a film on, and with Trakt what it knows is from before this play; the button
asked it for the sources of the title and never said where the film stood.
"""
import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
FILM = 7561.0                   # the length of the film, in seconds


def load(path, name, modules=None):
    with mock.patch.dict(sys.modules, modules or {}):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


place = load(LIBS / 'patches/source_place.py', 'povil_source_place_under_test')
double = load(LIBS / 'patches/pov_double_episode.py', 'povil_double_place_under_test')
order = load(LIBS / 'patches/pov_episode_order.py', 'povil_order_place_under_test')
umbrella = load(LIBS / 'patches/umbrella_double_episode.py', 'povil_umbrella_place_under_test',
                {'pov_double_episode': double})


class Kodi(object):
    """What plays, at which second, and what the button asks for."""

    def __init__(self, at, of=FILM, episode=None, addon='pov', window=None, paused=False):
        self.at, self.of, self.episode, self.addon, self.paused = at, of, episode, addon, paused
        self.window, self.builtins = dict(window or {}), []

    def modules(self):
        labels = {'VideoPlayer.UniqueID(tmdb)': '1726', 'VideoPlayer.Title': 'Iron Man', 'VideoPlayer.Year': '2008',
                  'VideoPlayer.IMDBNumber': 'tt0371746', 'VideoPlayer.TVShowTitle': 'Show',
                  'VideoPlayer.Season': '1', 'VideoPlayer.Episode': str(self.episode)}
        says = {'VideoPlayer.Content(episodes)': self.episode is not None, 'Player.Playing': not self.paused,
                'System.HasAddon(plugin.video.umbrella)': True}

        def clock(value):
            def ask(_player):
                if value is None:
                    raise RuntimeError('Kodi is not playing any media file')
                return value
            return ask
        player = type('Player', (), {'getTime': clock(self.at), 'getTotalTime': clock(self.of)})
        win = types.SimpleNamespace(getProperty=lambda k: self.window.get(k, ''), setProperty=self.window.__setitem__,
                                    clearProperty=lambda k: self.window.pop(k, None))
        patches = types.ModuleType('resources.libs.patches')
        patches.source_place, patches.pov_episode_order = place, order
        return {'xbmc': types.SimpleNamespace(
                    getCondVisibility=lambda text: says.get(text, False), getInfoLabel=lambda k: labels.get(k, ''),
                    executebuiltin=self.builtins.append, executeJSONRPC=lambda text: '{}', Player=player, LOGINFO=1,
                    log=lambda *a, **k: None),
                'xbmcaddon': types.SimpleNamespace(Addon=lambda i=None: types.SimpleNamespace(
                    getSetting=lambda k: self.addon if k == 'search_provider' else '')),
                'xbmcgui': types.SimpleNamespace(Window=lambda i: win, Dialog=mock.Mock()),
                'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                'resources.libs.patches': patches}

    def press(self):
        """The address the button calls, and what is in it."""
        with mock.patch.dict(sys.modules, self.modules()):
            load(LIBS / 'player_styles.py', 'player_styles_place_under_test').change_source()
        call = [b for b in self.builtins if 'plugin.video.' in b][-1]
        address = re.match(r'(?:RunPlugin|PlayMedia)\((.*)\)$', call).group(1)
        return address, {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}


def request(address, *more):
    """The add-on that was called, as Kodi starts it."""
    head, query = address.split('?', 1)
    return mock.patch.object(sys, 'argv', [head, '-1', '?' + query] + list(more))


class TheRequestSaysWhereTheFilmStands(unittest.TestCase):
    def test_the_viewers_case_three_minutes_into_a_film(self):
        for addon in ('pov', 'umbrella'):
            address, query = Kodi(184.7, addon=addon).press()
            self.assertIn('plugin.video.%s/' % addon, address)
            self.assertEqual((query['povil_at'], query['povil_of']), ('184', '7561'), addon)

    def test_a_film_that_is_paused_already(self):
        kodi = Kodi(3000.0, paused=True)
        self.assertEqual(kodi.press()[1]['povil_at'], '3000')
        self.assertNotIn('PlayerControl(Play)', kodi.builtins)

    def test_no_place_at_the_beginning_at_the_end_or_when_it_cannot_be_told(self):
        for at, of in ((0.0, FILM), (30.0, FILM), (FILM - 20, FILM), (184.0, 0.0), (None, None)):
            query = Kodi(at, of).press()[1]
            self.assertNotIn('povil_at', query, at)
            self.assertEqual(query['tmdb_id'], '1726')          # (the button works as before)

    def test_an_episode_inside_a_file_of_two(self):
        said = {'tmdb': '1726', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'start': 2700.0, 'end': 5400.0}
        window = {double.PROPERTY: json.dumps(said)}
        query = Kodi(3300.0, 5400.0, episode=2, window=window).press()[1]
        self.assertEqual((query['povil_at'], query['povil_of']), ('600', '2700'))
        # it went on into the episode after the one that was asked for: no place in this one
        said.update(episode=1, start=0.0, end=2700.0)
        window = {double.PROPERTY: json.dumps(said)}
        self.assertNotIn('povil_at', Kodi(3300.0, 5400.0, episode=1, window=window).press()[1])
        # where the parts are is not known yet; and what was said of another title is not for this one
        waiting = {double.PROPERTY: json.dumps({'tmdb': '1726', 'season': 1, 'first': 1, 'last': 2, 'episode': 2,
                                                'pending': 1})}
        self.assertNotIn('povil_at', Kodi(300.0, 5400.0, episode=2, window=waiting).press()[1])
        other = {double.PROPERTY: json.dumps(dict(said, tmdb='999'))}
        self.assertEqual(Kodi(300.0, 2700.0, episode=1, window=other).press()[1]['povil_at'], '300')

    def test_the_part_of_a_file_is_read_where_it_is_said(self):
        self.assertEqual(place.WINDOW, double.PROPERTY)
        self.assertEqual(place.PART, order.PART_PARAM)

    def test_an_episode_that_the_files_hold_as_two_parts(self):
        # TMDb's episode 2 is the files' episodes 2 and 3: the request names the part that plays, also in its first
        # seconds, whatever POV would look for by itself (the next one, once this one is noted as watched).
        with mock.patch.object(order, '_table', {'1726': {'1': {'2': [2, 3]}}}):
            for said, part in ((None, '1'), ('1726|1|2|1|3', '2'), ('999|1|2|1|3', '1')):
                window = {order.RELEASE_PROPERTY: said} if said else {}
                query = Kodi(600.0, 1300.0, episode=2, window=window).press()[1]
                self.assertEqual((query['povil_part'], query['povil_at']), (part, '600'), said)
                query = Kodi(10.0, 1300.0, episode=2, window=window).press()[1]
                self.assertEqual((query['povil_part'], 'povil_at' in query), (part, False), said)
            # numbers of somebody else's order: no part is named; nor for an episode of one file, a film, or Umbrella
            other = {order.RELEASE_PROPERTY: '1726|1|2|1|9'}
            for kodi in (Kodi(600.0, 1300.0, episode=2, window=other), Kodi(600.0, 1300.0, episode=1), Kodi(600.0),
                         Kodi(600.0, 1300.0, episode=2, addon='umbrella')):
                query = kodi.press()[1]
                self.assertEqual(('povil_part' in query, query['povil_at']), (False, '600'))


class PovGoesOn(unittest.TestCase):
    """POV's check_bookmarks(), run() and check_playback_events() by way of the hooks that stand in them (patches_config)."""

    def play(self, meta, kept='0', item=True, total=FILM, heeds=True):
        """What a viewer sees of a play; kept: the place POV itself would take; heeds: this Kodi knows StartOffset."""
        said, jumps, played = {}, [], []
        li = types.SimpleNamespace(setProperty=said.__setitem__, getPath=lambda: 'link')
        me = types.SimpleNamespace(meta=meta, play=lambda path, it: played.append((path, it is li)))
        with mock.patch.dict(sys.modules, {'source_place': place}), mock.patch.object(double, '_publish'):
            asks = not order.no_resume(meta)
            # POV's own lines after its question (item: the hook as it is now, else that of the version before)
            start, goes = double.begin(me, kept if asks else 0, li) if item else (double.start(meta, kept if asks else 0), li)
            goes.setProperty('StartPercent', str(start))
            me.play(goes.getPath(), goes)
            self.assertEqual(played, [('link', True)])       # (Kodi gets its own kind of list item)
            # Kodi (seen in 21.3): StartPercent, only its whole part; and only where it does not stand StartOffset
            began = (int(float(said['StartPercent'])) * total / 100.0 if 'StartPercent' in said else
                     float(said.get('StartOffset', 0)) if heeds else 0.0)
            now = [began + 1.0]

            def jump(at):
                jumps.append(at)
                now[0] = at
            for _ in range(3):                       # a tick a second
                double.window(types.SimpleNamespace(meta=meta, total_time=total, curr_time=now[0], current_point=0,
                                                    getTime=lambda: now[0], seekTime=jump))
                now[0] += 1.0
        return types.SimpleNamespace(asks=asks, start=start, began=began, jumps=jumps, said=said, at=now[0] - 4.0)

    def test_what_is_picked_starts_at_that_very_second_and_nothing_is_asked(self):
        for at in (184.7, 4000.0):
            address, _query = Kodi(at).press()
            for total in (FILM, FILM - 86, FILM + 40):               # (another copy, with other credits at its end)
                with request(address):
                    seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, kept='61.5', total=total)
                self.assertEqual((seen.asks, seen.began, seen.jumps), (False, int(at) - place.BACK, []), (at, total))

    def test_one_jump_where_kodi_did_not_take_the_seconds(self):
        address, _query = Kodi(184.7).press()
        with request(address):                                       # Kodi begins at the beginning
            seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, heeds=False)
        self.assertEqual((seen.began, seen.jumps), (0.0, [176.0]))
        with request(address):                                       # POV as the last version of the build patched it
            seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, item=False)
        self.assertEqual((seen.asks, seen.began, seen.jumps), (False, 2 * FILM / 100, [176.0]))

    def test_a_copy_that_runs_at_another_speed(self):
        address, _query = Kodi(3008.0).press()
        with request(address):
            seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, total=FILM * 24 / 25)
        self.assertEqual((seen.began, [round(j) for j in seen.jumps]), (3000.0, [2880]))

    def test_an_episode_and_not_the_one_after_it(self):
        address, _query = Kodi(600.0, 2700.0, episode=2).press()
        this = {'tmdb_id': 1726, 'season': 1, 'episode': 2}
        for meta, kept, asks, began in ((this, '0', False, 592.0),
                                        # (the next episode is played by the same request, when it ends)
                                        (dict(this, episode=3), '0', True, 0.0),
                                        (dict(this, tmdb_id=1727), '12', True, 324.0)):
            with request(address):
                seen = self.play(dict(meta), kept, total=2700.0)
            self.assertEqual((seen.asks, seen.began, seen.jumps), (asks, began, []), meta)

    def test_a_part_and_not_the_one_after_it(self):
        # POV plays the next part in the same process, with the same request in its hands (the reviewer, 26 Dec 2026)
        with mock.patch.object(order, '_table', {'1726': {'1': {'2': [2, 3]}}}):
            address, _query = Kodi(600.0, 1300.0, episode=2).press()
            meta = {'tmdb_id': 1726, 'season': 1, 'episode': 2, 'mediatype': 'episode'}
            with mock.patch.object(order, 'current_part', lambda *a: 2):       # (part 1 is noted as watched)
                for part, began in (('1/2', 592.0), ('2/2', 0.0)):
                    with request(address):
                        seen = self.play(dict(meta, povil_part=part), total=1300.0)
                    self.assertEqual((seen.began, seen.jumps), (began, []), part)

    def test_near_the_end_a_shorter_copy_does_not_end_at_once(self):
        address, _query = Kodi(FILM - 100).press()
        for total in (FILM * 24 / 25, FILM - 200, FILM):
            with request(address):
                seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, total=total)
            self.assertLess(seen.began, total - 60, total)
            self.assertGreater(seen.at, total * .9, total)

    def test_a_file_of_two_episodes_is_picked(self):
        address, _query = Kodi(600.0, 2700.0, episode=2).press()
        meta = {'tmdb_id': 1726, 'season': 1, 'episode': 2, double.META: {'first': 1, 'last': 2, 'episode': 2}}
        with request(address):
            seen = self.play(meta, total=5400.0)
        self.assertAlmostEqual(seen.at, 2700 + 592, delta=2)
        self.assertEqual(len(seen.jumps), 1)                         # (60% of the file and then the very place)

    def test_every_other_play_is_as_it_was(self):
        for address in ('plugin://plugin.video.pov/?mode=play_media&mediatype=movie&tmdb_id=1726',
                        'plugin://plugin.video.pov/?mode=play_media&mediatype=movie&tmdb_id=1726&povil_at=&povil_of=9',
                        'plugin://plugin.video.pov/?mode=play_media&tmdb_id=1726&povil_at=50&povil_of=0'):
            with request(address):
                seen = self.play({'tmdb_id': 1726, 'mediatype': 'movie'}, '61.5')
                self.assertEqual((seen.asks, seen.said, seen.jumps), (True, {'StartPercent': '61.5'}, []))
        with mock.patch.object(sys, 'argv', ['service.py']):
            seen = self.play({'tmdb_id': 1726}, 0)
            self.assertEqual((seen.asks, seen.said, seen.jumps), (True, {'StartPercent': '0'}, []))


class UmbrellaGoesOn(unittest.TestCase):
    def player(self, **more):
        return types.SimpleNamespace(**dict(dict(media_type='movie', tmdb='1726', season=None, episode=None, meta={},
                                                 offset='0', resume_percent=None, trakt_resume_percent=None,
                                                 mdblist_resume_percent=None), **more))

    def test_what_is_picked_starts_there_and_nothing_is_asked(self):
        address, _query = Kodi(184.7, addon='umbrella').press()
        for more in ((), ('resume:false',)):                 # (what Kodi says for every ordinary click)
            for kept in ('0', 4000.0):                       # (the place Umbrella itself kept)
                player = self.player()
                with request(address, *more), mock.patch.dict(sys.modules, {'source_place': place}):
                    umbrella.stamp(player, 'link')
                    self.assertEqual(sys.argv[3:], ['resume:true'])
                    player.offset, player.trakt_resume_percent = kept, 52.9 if kept != '0' else None
                    umbrella.started(player)
                # Umbrella's _seek_resume(): a percent that is there comes before the offset
                self.assertNotIn(str(player.offset), ('0', '0.0'))
                for one in (player.trakt_resume_percent, player.mdblist_resume_percent, player.resume_percent):
                    self.assertAlmostEqual(one * FILM / 100, 184 - place.BACK, delta=.2)

    def test_the_very_second_of_another_copy(self):
        address, _query = Kodi(4008.0, addon='umbrella').press()
        for total, at in ((FILM - 86, 4000.0), (FILM * 24 / 25, 3840.0)):
            player = type('Player', (types.SimpleNamespace,), {'getTotalTime': lambda _self: total})(**vars(self.player()))
            with request(address), mock.patch.dict(sys.modules, {'source_place': place}):
                umbrella.stamp(player, 'link')
                umbrella.started(player)
            self.assertAlmostEqual(player.resume_percent * total / 100, at, delta=.1)

    def test_every_other_play_is_as_it_was(self):
        address = 'plugin://plugin.video.umbrella/?action=play_Item&title=Iron+Man&tmdb=1726'
        player = self.player(resume_percent=33.0, offset=2500.0)
        with request(address, 'resume:false'), mock.patch.dict(sys.modules, {'source_place': place}):
            umbrella.stamp(player, 'link')
            self.assertEqual(sys.argv[3:], ['resume:false'])
            umbrella.started(player)
        self.assertEqual((player.offset, player.resume_percent, player.trakt_resume_percent), (2500.0, 33.0, None))


class TheHooksAreThere(unittest.TestCase):
    def test_they_stand_before_povs_question_at_its_start_and_before_umbrellas_own_going_on(self):
        text = (LIBS / 'patches/patches_config.py').read_text(encoding='utf-8')
        for name, call in (('pov_episode_order_resume', 'pov_episode_order.no_resume(self.meta)'),
                           ('pov_double_episode_start', 'pov_double_episode.begin(self, bookmark, listitem)'),
                           ('umbrella_double_episode_stamp', 'umbrella_double_episode.stamp(self, url)'),
                           ('umbrella_double_episode_started', 'umbrella_double_episode.started(self)')):
            at = text.index("'id': '%s'" % name)
            self.assertIn(call, text[at:text.index("{'id':", at + 10)], name)


if __name__ == '__main__':
    unittest.main()
