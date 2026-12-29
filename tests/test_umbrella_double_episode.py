"""Wizard 0.5.81: files that hold two (or three) episodes, in Umbrella (patches/umbrella_double_episode.py).

The owner, 9 Dec 2026, after steps 1-4 for POV (Strike Back season 1, whose Blu-ray files are S01E01E02 ...): "of
course Umbrella too". Umbrella 6.8's player reads its clock in many places, so the part that plays is its clock.
"""
import importlib.util
import json
import runpy
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name, modules=None):
    with mock.patch.dict(sys.modules, modules or {}):
        spec = importlib.util.spec_from_file_location('povil_%s_umbrella_under_test' % name, PATCHES / ('%s.py' % name))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


de = load('pov_double_episode')
ud = load('umbrella_double_episode', {'pov_double_episode': de})


class Kodi:
    """Window(10000) and the player's chapters, as the module reads them."""

    def __init__(self, chapters=''):
        self.props = {}
        win = types.SimpleNamespace(setProperty=self.props.__setitem__, getProperty=lambda k: self.props.get(k, ''),
                                    clearProperty=lambda k: self.props.pop(k, None))
        self.modules = {'xbmcgui': types.SimpleNamespace(Window=lambda _id: win),
                        'xbmc': types.SimpleNamespace(getInfoLabel=lambda label: chapters, log=lambda *a, **k: None,
                                                      LOGINFO=1, sleep=lambda ms: None)}

    def __enter__(self):
        self.patch = mock.patch.dict(sys.modules, self.modules)
        self.patch.start()
        return self

    def __exit__(self, *exc):
        self.patch.stop()

    def window(self):
        value = self.props.get(de.PROPERTY)
        return json.loads(value) if value else None


class XbmcPlayer:
    """xbmc.Player's clock: the file's own (the module reads it from the class)."""

    def getTime(self):
        return self._pos

    def getTotalTime(self):
        return self._total

    def seekTime(self, value):
        self.seeks.append(round(value, 1))
        self._pos = float(value)


class Player(XbmcPlayer):
    """Umbrella 6.8's player as play_source leaves it, and the parts of its end of an item the module calls."""

    def __init__(self, episode=1, total=5400.0, pos=0.0, offset='0', duration=2700):
        self._pos, self._total, self.seeks = float(pos), float(total), []
        self.media_type, self.title, self.season, self.episode = 'episode', 'Strike Back', '1', '%01d' % episode
        self.name = 'Strike Back S01E%02d' % episode
        self.tmdb, self.offset, self.meta = '32573', offset, {'duration': duration}
        self.media_length, self.current_time = 0, 0
        self.play_next_triggered, self.watched_during_playback, self.scrobble_sent = False, False, False
        self.markwatched_percentage = 85
        self.skip_intro, self.skip_recaps, self.segment_credits, self.segment_lookup_complete = (40, 95), [1], 2600, False
        self.finished, self.queued, self.enable_playnext = [], [], True
        self._scrob_heartbeat_at = self._punchplay_heartbeat_at = 1500

    def addEpisodetoPlaylist(self):
        self.queued.append(self.episode)                              # what Umbrella's own reads: self.episode

    def _sendFinishedItemState(self, completed=False):
        # what Umbrella's own end of an item reads: its times (getWatchedPercent reads the clock again) and the episode
        watched = self.getTime() / self.getTotalTime() * 100
        self.finished.append((self.episode, self.name, self.current_time, self.media_length, round(watched, 1)))
        self.scrobble_sent = True

    def keep_alive_read(self, pos):
        """keepAlive's clock read, then the module's hook."""
        self._pos = float(pos)
        self.current_time = self.getTime()
        total = self.getTotalTime()
        if total > 0:
            self.media_length = max(self.media_length, total)
        ud.tick(self)


def item(name, quality='1080p', **more):
    return dict({'name': name, 'quality': quality, 'info': 'HEVC | MKV', 'provider': 'torrentio', 'source': 'torrent'},
                **more)


class Order(unittest.TestCase):
    def test_the_list_and_autoplay(self):
        double = item('Strike.Back.S01E01E02.1080p.BluRay.x265-KONTRAST.mkv')
        single = item('Strike.Back.S01E01.720p.HDTV.x264.mkv', '720p')
        pack = item('Strike.Back.S01E01-E02.1080p.BluRay', package='season')
        items = [double, pack, single]
        ud.order(items, '1', '1')
        self.assertEqual(items, [pack, single, double])                # a pack's name says nothing about its files
        self.assertEqual(double['info'], '[B]E01-E02[/B] | HEVC | MKV')
        later = [item('Strike.Back.S01E01E02.1080p.BluRay.mkv'), item('Strike.Back.S01E02.720p.HDTV.mkv', '720p')]
        ud.order(later, '1', '2')
        self.assertEqual([i['name'][:20] for i in later], ['Strike.Back.S01E02.7', 'Strike.Back.S01E01E0'])

    def test_a_movie_or_nothing(self):
        for season, episode in ((None, None), ('', ''), ('1', None)):
            items = [item('Film.S01E01E02.mkv')]
            ud.order(items, season, episode)
            self.assertNotIn('povil_double', items[0])


class Stamp(unittest.TestCase):
    def test_the_source_umbrella_resolved(self):
        with Kodi() as kodi:
            kodi.props.update({'pov_picked_source_url': 'https://x.example/d/1', 'pov_picked_source_name':
                               'Strike.Back.S01E01E02.1080p.BluRay.x265-KONTRAST'})
            player = Player(episode=2)
            ud.stamp(player, 'https://x.example/d/1')
            got = dict(getattr(player, ud.ATTR))
            self.assertGreater(got.pop('queue_by'), 0)
            self.assertEqual(got, {'first': 1, 'last': 2, 'episode': 2, 'season': 1, 'tmdb': '32573', 'runtime': 5400.0})
            self.assertEqual(kodi.window(), {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2,
                                             'pending': 1})

    def test_a_link_resolved_ahead_by_its_files_name(self):
        with Kodi() as kodi:
            kodi.props.update({'pov_picked_source_url': 'https://x.example/d/OLD', 'pov_picked_source_name':
                               'Strike.Back.S01E01E02.1080p.BluRay'})                    # the play before's
            player = Player(episode=3)
            ud.stamp(player, 'https://x.example/d/2/Strike.Back.S01E03.720p.HDTV.mkv')
            self.assertFalse(hasattr(player, ud.ATTR))
            ud.stamp(player, 'https://x.example/d/2/Strike.Back.S01E03E04.1080p.BluRay.mkv')
            self.assertEqual(getattr(player, ud.ATTR)['last'], 4)

    def test_never_for_a_single_episode_a_movie_or_a_mapped_show(self):
        with Kodi() as kodi:
            kodi.props[de.PROPERTY] = '{"tmdb": "1"}'                                # an earlier play's
            player = Player(episode=1)
            ud.stamp(player, 'https://x.example/Strike.Back.S01E01.mkv')
            self.assertFalse(hasattr(player, ud.ATTR))
            self.assertIsNone(kodi.window())
            movie = Player()
            movie.media_type = 'movie'
            ud.stamp(movie, 'https://x.example/Film.S01E01E02.mkv')
            self.assertFalse(hasattr(movie, ud.ATTR))
            with mock.patch.object(ud, '_mapped', return_value=True):
                mapped = Player()
                ud.stamp(mapped, 'https://x.example/Show.S01E01E02.mkv')
            self.assertFalse(hasattr(mapped, ud.ATTR))


def playing(episode, first=1, last=2, chapters='', **kw):
    player = Player(episode=episode, **kw)
    setattr(player, ud.ATTR, {'first': first, 'last': last, 'episode': episode, 'season': 1, 'tmdb': '32573',
                              'runtime': 2700.0 * (last - first + 1)})
    return player


class Started(unittest.TestCase):
    def test_a_later_part_starts_just_before_it(self):
        with Kodi() as kodi:
            player = playing(2)
            ud.started(player, wait=lambda: None)
            self.assertEqual(player.seeks, [2538.0])                       # 3% before the even split
            self.assertEqual((player.getTime(), player.getTotalTime()), (0.0, 2700.0))
            player._pos = 2700 + 810
            self.assertEqual(player.getTime(), 810.0)
            self.assertEqual((player.media_length, player.play_next_triggered), (2700.0, False))
            self.assertEqual(kodi.window()['parts'], [[0.0, 2700.0], [2700.0, 5400.0]])
            self.assertEqual((kodi.window()['start'], kodi.window()['cut']), (2700.0, 'split'))

    def test_a_chapter_moves_the_start_back_only(self):
        with Kodi(chapters='0.0,45.5,70.0'):
            player = playing(2)
            ud.started(player, wait=lambda: None)
        self.assertEqual(player.seeks, [2457.0])
        with Kodi(chapters='0.0,47.2'):
            player = playing(2)
            ud.started(player, wait=lambda: None)
        self.assertEqual(player.seeks, [2538.0])                           # the chapter is after: never forward
        self.assertAlmostEqual(getattr(player, ud.ATTR)['spans'][1][0], 0.472 * 5400)

    def test_umbrellas_own_resume_is_the_episodes(self):
        with Kodi():
            player = playing(2, offset='810.0')
            ud.started(player, wait=lambda: None)
            self.assertEqual(player.seeks, [])                             # Umbrella seeks, by its own numbers:
            player.seekTime(810)
            self.assertEqual(player.seeks, [3510.0])                       # 810 s into episode 2
            self.assertEqual(round(0.3 * player.getTotalTime()), 810)       # a percent of the episode, not the file

    def test_the_length_and_the_chapters_come_a_moment_later(self):
        # QA, Umbrella's onAVStarted: 5320 s of a 5400 s file, and no chapters yet
        with Kodi():
            player = playing(2, total=5320)
            ud.started(player, wait=lambda: None)
        self.assertEqual(player.seeks, [round(0.47 * 5320, 1)])
        with Kodi(chapters='0.0,45.5,70.0') as kodi:
            player._total = 5400.0
            player.keep_alive_read(2510)
            self.assertAlmostEqual(getattr(player, ud.ATTR)['spans'][1][0], 2457.0)
            self.assertEqual(player.seeks[-1], 2457.0)                      # back to the chapter, never forward
            self.assertEqual((kodi.window()['start'], kodi.window()['cut']), (2457.0, 'chapter'))
            published = kodi.props[de.PROPERTY]
            player.keep_alive_read(2600)                                    # nothing changed: nothing again
            self.assertEqual((player.seeks[-1], kodi.props[de.PROPERTY]), (2457.0, published))
            self.assertAlmostEqual(player.getTime(), 2600 - 2457.0)

    def test_play_next_waits_for_the_files_last_part(self):
        with Kodi():
            player = playing(1)
            ud.started(player, wait=lambda: None)
        self.assertEqual((player.seeks, player.play_next_triggered), ([], True))

    def test_one_episode_after_all(self):
        with Kodi() as kodi:
            player = playing(2, total=2600)
            kodi.props[de.PROPERTY] = 'pending'
            ud.started(player, wait=lambda: None)
            self.assertFalse(hasattr(player, ud.ATTR))
            self.assertNotIn('getTime', player.__dict__)
            self.assertIsNone(kodi.window())
        self.assertEqual(player.seeks, [])

    def test_no_length_no_part(self):
        with Kodi():
            player = playing(2, total=0)
            ud.started(player, wait=lambda: None)
        self.assertNotIn('spans', getattr(player, ud.ATTR))
        self.assertNotIn('getTime', player.__dict__)


class Follow(unittest.TestCase):
    def start(self, episode=1, **kw):
        player = playing(episode, **kw)
        ud.started(player, wait=lambda: None)
        return player

    def test_episode_1_plays_on_into_episode_2(self):
        with Kodi() as kodi:
            player = self.start()
            player.keep_alive_read(2295)                                   # 85% of episode 1: Umbrella marks it
            player.watched_during_playback = True
            kodi.props[ud.OVERLAY] = '5'
            player.keep_alive_read(2710)
            self.assertEqual(player.finished, [('1', 'Strike Back S01E01', 2295.0, 2700.0, 85.0)])
            self.assertEqual((player.episode, player.name, player.scrobble_sent), ('2', 'Strike Back S01E02', False))
            self.assertEqual((player.current_time, player.media_length), (10.0, 2700.0))
            self.assertEqual((player.watched_during_playback, kodi.props.get(ud.OVERLAY)), (False, None))
            self.assertEqual(player.play_next_triggered, False)                    # the file's last part
            self.assertEqual((player.skip_intro, player.skip_recaps, player.segment_credits,
                              player.segment_lookup_complete), (None, [], None, True))
            self.assertEqual(kodi.window()['episode'], 1)                          # the subtitles' property as it was
            self.assertEqual((player._scrob_heartbeat_at, player._punchplay_heartbeat_at), (0, 0))

    def test_a_mark_still_on_its_way_is_of_the_part_left(self):
        # Umbrella 6.8.05 closes MDBList's session first and reads the episode's number only then, in a thread
        with Kodi():
            player = self.start()
            player.keep_alive_read(2295)
            closed, marked = threading.Event(), []
            player.watched_during_playback = True
            player.watched_update_thread = threading.Thread(target=lambda: (closed.wait(5), marked.append(player.episode)))
            player.watched_update_thread.start()
            threading.Timer(0.3, closed.set).start()
            player.keep_alive_read(2710)
            player.watched_update_thread.join(5)
        self.assertEqual((marked, player.episode), (['1'], '2'))

    def test_a_part_left_mid_way_ends_at_its_own_place(self):
        with Kodi():
            player = self.start()
            player.keep_alive_read(810)
            player.keep_alive_read(3000)
        self.assertEqual(player.finished, [('1', 'Strike Back S01E01', 810.0, 2700.0, 30.0)])
        self.assertEqual((player.episode, player.current_time), ('2', 300.0))

    def test_back_into_the_episode_asked_for(self):
        with Kodi() as kodi:
            player = self.start()
            player.keep_alive_read(2295)
            player.watched_during_playback = True
            player.keep_alive_read(3500)
            player.keep_alive_read(1000)
            self.assertEqual(player.finished[-1], ('2', 'Strike Back S01E02', 800.0, 2700.0, 29.6))
            self.assertEqual((player.episode, player.watched_during_playback, kodi.props.get(ud.OVERLAY)), ('1', True, '5'))
            self.assertEqual(player.play_next_triggered, True)                     # not the last part again

    def test_a_later_episode_never_goes_back(self):
        with Kodi():
            player = self.start(episode=2)
            player.keep_alive_read(2538)
            player.keep_alive_read(1000)
        self.assertEqual((player.episode, player.current_time, player.finished), ('2', 0.0, []))

    def test_three_episodes(self):
        with Kodi():
            player = self.start(last=3, total=8100)
            for pos in (100, 2300, 2800, 5000, 5500, 8000):
                player.keep_alive_read(pos)
                if player.getTime() / player.getTotalTime() >= 0.85:
                    player.watched_during_playback = True
        self.assertEqual([f[0] for f in player.finished], ['1', '2'])
        self.assertEqual((player.episode, player.play_next_triggered), ('3', False))


def play_source(player):
    """play_source's lines around Umbrella's addEpisodetoPlaylist(), with the hooks."""
    ud.playlist_before(player)
    if player.media_type == 'episode' and player.enable_playnext:
        player.addEpisodetoPlaylist()
    ud.playlist_after(player)


class Playlist(unittest.TestCase):
    def test_the_next_episode_is_the_one_after_the_file(self):
        with Kodi():
            player = playing(1)
            play_source(player)
            self.assertEqual((player.queued, player.enable_playnext), ([], True))     # waits for the parts
            ud.started(player, wait=lambda: None)
        self.assertEqual((player.queued, player.episode), (['2'], '1'))              # Umbrella queues the one after
        with Kodi():
            three = playing(2, last=3, total=8100)
            play_source(three)
            ud.started(three, wait=lambda: None)
        self.assertEqual(three.queued, ['3'])

    def test_a_file_of_one_episode_after_all_queues_as_umbrella_does(self):
        # the reviewer: queued at once, a short "E01E02" would have skipped episode 2
        for total in (2600, 0):
            with Kodi():
                player = playing(1, total=total)
                play_source(player)
                ud.started(player, wait=lambda: None)
            self.assertEqual((player.queued, player.episode), (['1'], '1'), total)

    def test_queued_once_and_a_single_file_as_before(self):
        with Kodi():
            player = playing(1)
            play_source(player)
            ud.started(player, wait=lambda: None)
            player.keep_alive_read(100)
            ud.started(player, wait=lambda: None)
        self.assertEqual(player.queued, ['2'])
        single = Player(episode=1)
        play_source(single)
        self.assertEqual(single.queued, ['1'])
        off = playing(1)
        off.enable_playnext = False
        play_source(off)
        with Kodi():
            ud.started(off, wait=lambda: None)
        self.assertEqual((off.queued, off.enable_playnext), ([], False))

    def test_without_its_start_hook_keepalive_queues_it(self):
        with Kodi():
            player = playing(1)
            play_source(player)
            getattr(player, ud.ATTR)['queue_by'] = 0
            player.keep_alive_read(100)
        self.assertEqual(player.queued, ['1'])


class Ended(unittest.TestCase):
    def test_the_players_own_clock_back(self):
        with Kodi() as kodi:
            player = playing(2)
            ud.started(player, wait=lambda: None)
            ud.ended(player)
            self.assertEqual(player.getTime(), 2538.0)                     # the file's
            self.assertIsNone(kodi.window())
            self.assertFalse(hasattr(player, ud.ATTR))


class Remembered(unittest.TestCase):
    def test_a_file_from_the_episode_before_is_not_played_unasked(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = {'pov_remember_source': 'true', 'pov_play_remembered': 'true'}
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, log=lambda *a, **k: None)
        xbmcgui = types.SimpleNamespace(Window=lambda _id: types.SimpleNamespace(setProperty=lambda k, v: None))
        xbmcaddon = types.SimpleNamespace(Addon=lambda _id=None: types.SimpleNamespace(
            getSetting=lambda key: settings.get(key, '') if _id == 'plugin.program.kodipovilwizard' else ''))
        xbmcvfs = types.SimpleNamespace(translatePath=lambda path: folder.name)
        remember = load('pov_source_remember', {'xbmc': xbmc, 'xbmcgui': xbmcgui, 'xbmcaddon': xbmcaddon,
                                                'xbmcvfs': xbmcvfs})
        double = {'name': 'Strike.Back.S01E01E02.1080p.BluRay', 'hash': 'ABC1', 'quality': '1080p',
                  'provider': 'torrentio', 'debrid': 'TorBox', 'source': 'torrent', 'size': 9.1}
        for episode, expected in ((1, [double]), (2, None)):
            ids = {'tmdb': '32573', 'season': '1', 'episode': str(episode)}
            remember.umbrella_capture(ids, double)
            with mock.patch.dict(sys.modules, {'pov_double_episode': de}):
                self.assertEqual(remember.umbrella_pick(ids, [dict(double)]), expected, episode)
        marked = dict(double, povil_double=2)                            # order() marked it already
        self.assertIsNone(remember.umbrella_pick({'tmdb': '32573', 'season': '1', 'episode': '2'}, [marked]))


# Umbrella 6.8.04's lines the hooks stand by (sources.py, player.py)
SOURCES = (
    "class Sources:\n"
    "\tdef play(self, title, year, imdb, tmdb, tvdb, season, episode, items, force_selection):\n"
    "\t\ttry:\n"
    "\t\t\tif len(items) > 0:\n"
    "\t\t\t\tpreference = source_preferences.get(self.meta) if not force_selection else None\n"
    "\t\t\t\treturn items\n"
    "\t\texcept: pass\n"
    "\n"
    "\tdef preResolve(self, next_sources, next_meta):\n"
    "\t\thomeWindow.setProperty('umbrella.preResolving', 'true')\n"
    "\t\treturn next_sources\n")
PLAYER = (
    "class Player:\n"
    "\tdef play_source(self, url):\n"
    "\t\ttry:\n"
    "\t\t\ttry:\n"
    "\t\t\t\tbookmark = Bookmarks()\n"
    "\t\t\texcept: pass\n"
    "\t\t\tif True:\n"
    "\t\t\t\tif self.media_type == 'episode' and self.enable_playnext: self.addEpisodetoPlaylist()\n"
    "\t\t\tself.keepAlive()\n"
    "\t\t\thomeWindow.clearProperty('script.trakt.ids')\n"
    "\t\texcept:\n"
    "\t\t\treturn None\n"
    "\n"
    "\tdef keepAlive(self):\n"
    "\t\twhile self.playing:\n"
    "\t\t\ttry:\n"
    "\t\t\t\ttry:\n"
    "\t\t\t\t\tself.current_time = self.getTime()\n"
    "\t\t\t\t\t_total = self.getTotalTime()\n"
    "\t\t\t\t\tif _total > 0: self.media_length = max(self.media_length, _total)\n"
    "\t\t\t\texcept: pass\n"
    "\t\t\texcept: pass\n"
    "\n"
    "\tdef onAVStarted(self):\n"
    "\t\tif self.offset != '0' and self.playback_resumed is False:\n"
    "\t\t\tself._seek_resume()\n")


class Hooks(unittest.TestCase):
    IDS = ('umbrella_double_episode_order', 'umbrella_double_episode_next_order', 'umbrella_double_episode_stamp',
           'umbrella_double_episode_playlist_before', 'umbrella_double_episode_playlist_after',
           'umbrella_double_episode_started', 'umbrella_double_episode_tick', 'umbrella_double_episode_ended')

    def test_the_hooks_stand_where_they_must(self):
        logging = types.SimpleNamespace(log=lambda *a, **k: None)
        stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3),
                 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
                 'resources.libs.common': types.SimpleNamespace(logging=logging)}
        with mock.patch.dict(sys.modules, stubs):
            spec = importlib.util.spec_from_file_location('povil_engine_umbrella_double',
                                                          ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py')
            engine = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(engine)
            e = engine.PatchEngine.__new__(engine.PatchEngine)
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        texts = {'resources/lib/modules/sources.py': SOURCES, 'resources/lib/modules/player.py': PLAYER}
        for pid in self.IDS:
            p = cfg[pid]
            self.assertEqual((p['addon_id'], p['optional'], p['enabled']), ('plugin.video.umbrella', True, True), pid)
            for newline in ('\n', '\r\n'):                                 # Umbrella's sources.py is CRLF
                text = texts[p['target_file']].replace('\n', newline)
                _t, _c, status = e._apply_single_patch(text, dict(p), newline)
                self.assertEqual(status, 'applied', (pid, repr(newline)))
            texts[p['target_file']], _c, _s = e._apply_single_patch(texts[p['target_file']], dict(p), '\n')
        for name, text in texts.items():
            compile(text, name, 'exec')
        player, sources = texts['resources/lib/modules/player.py'], texts['resources/lib/modules/sources.py']
        self.assertLess(sources.index('umbrella_double_episode.order(items, season, episode)'),
                        sources.index('preference = source_preferences'))
        self.assertLess(sources.index("umbrella_double_episode.order(next_sources"), sources.index("'umbrella.preResolving'"))
        self.assertLess(player.index('umbrella_double_episode.stamp(self, url)'), player.index('bookmark = Bookmarks()'))
        self.assertLess(player.index('playlist_before(self)'), player.index('self.addEpisodetoPlaylist()'))
        self.assertLess(player.index('self.addEpisodetoPlaylist()'), player.index('playlist_after(self)'))
        self.assertLess(player.index('max(self.media_length, _total)'), player.index('umbrella_double_episode.tick(self)'))
        self.assertLess(player.index('umbrella_double_episode.tick(self)'), player.index('\t\t\t\texcept: pass'))
        self.assertLess(player.index('umbrella_double_episode.started(self)'), player.index("if self.offset != '0'"))
        self.assertLess(player.index('self.keepAlive()'), player.index('umbrella_double_episode.ended(self)'))
        self.assertLess(player.index('umbrella_double_episode.ended(self)'), player.index("clearProperty('script.trakt.ids')"))


if __name__ == '__main__':
    unittest.main()
