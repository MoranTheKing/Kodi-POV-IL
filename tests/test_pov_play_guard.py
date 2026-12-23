"""Taps that piled up while Kodi was busy start one episode, not several."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

TRAILER = 'http://127.0.0.1:50152/trailer.mpd?file=one'
MOD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard' / 'resources' / 'libs' / 'patches' / 'pov_play_guard.py'


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.props, self.playing, self.exits, self.file = {}, False, [], 'https://films.test/one.mkv'
        self.visible, self.timers, self.builtins = False, [], []
        win = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''),
                                    setProperty=lambda k, v: self.props.__setitem__(k, v),
                                    clearProperty=lambda k: self.props.pop(k, None))
        self.toasts, self.times = [], []
        mods = {'xbmc': types.SimpleNamespace(Player=lambda: types.SimpleNamespace(isPlaying=lambda: self.playing,
                                                                                   getPlayingFile=self.playing_file),
                                              getCondVisibility=lambda c: (True if 'notification' in c else self.visible),
                                              executebuiltin=lambda b: self.builtins.append(b),
                                              Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda s: True),
                                              log=lambda *a: None, LOGINFO=1),
                'xbmcgui': types.SimpleNamespace(Window=lambda wid: win, Dialog=lambda: types.SimpleNamespace(
                    notification=lambda *a, **k: (self.toasts.append(a), self.times.append(k['time']))))}
        patcher = mock.patch.dict(sys.modules, mods)
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location('guard_test', MOD)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        reg = mock.patch('atexit.register', lambda fn, *a: self.exits.append((fn, a)))
        reg.start()
        self.addCleanup(reg.stop)
        thread = mock.patch('threading.Thread', lambda target, args: types.SimpleNamespace(
            start=lambda: self.timers.append((target, args))))
        thread.start()
        self.addCleanup(thread.stop)

    def playing_file(self):
        if self.file is None:
            raise RuntimeError('Kodi is not playing any media file')
        return self.file

    def tap(self, mode='play_media', reused=False):
        if not reused:
            self.m._LAST[0] = None                  # each request: a fresh interpreter
        return self.m.duplicate(['plugin://plugin.video.pov/', '-1', '?mode=%s&tmdb_id=1' % mode])

    def later_tap(self, seconds=2.0):
        """The same, that long after the pick on its way."""
        with mock.patch.object(self.m.time, 'time', lambda: float(self.props[self.m.PROPERTY]) + seconds):
            return self.tap()

    def test_queued_taps_are_dropped_until_the_first_is_over(self):
        self.assertFalse(self.tap())
        self.assertTrue(self.tap())
        self.assertTrue(self.tap())
        fn, args = self.exits[0]
        fn(*args)                                   # cancelled / playing / failed
        self.assertFalse(self.tap())                # a new choice

    def test_playback_and_other_routes_are_never_dropped(self):
        self.assertFalse(self.tap())
        self.playing = True                         # POV's own next episode
        self.assertFalse(self.tap())
        self.assertFalse(self.tap('build_movie_list'))

    def test_a_reused_interpreter_clears_its_previous_mark(self):
        self.assertFalse(self.tap())                # fast navigation: no exit, no atexit
        self.assertFalse(self.tap(reused=True))     # this interpreter's own earlier request is over

    def test_a_dropped_tap_says_so(self):
        self.tap(); self.later_tap()
        self.assertIn('הבחירה הקודמת', self.toasts[-1][1])
        self.assertNotIn('פרק', self.toasts[-1][1])   # a movie too (a viewer, Nov 2026)

    def test_a_returned_route_frees_the_next_tap_before_the_interpreter_exits(self):
        # a viewer, Nov 2026: the source list closed, POV's route returned, its interpreter waited on scraper
        # threads -- and the next movie he picked was dropped as a queued tap
        self.assertFalse(self.tap())
        self.m.request_over()                       # router.py, after Router()(); atexit has not run
        self.assertFalse(self.tap())                # a new choice, in a new interpreter
        self.assertTrue(self.tap())                 # ... and taps queued behind it are still dropped

    def test_a_returned_route_leaves_a_newer_mark_alone(self):
        self.assertFalse(self.tap())
        first = self.m._LAST[0]
        self.props[self.m.PROPERTY] = repr(first + 0.5)   # another interpreter's newer request
        self.m.request_over()
        self.assertEqual(self.props[self.m.PROPERTY], repr(first + 0.5))

    def test_a_stale_mark_does_not_block(self):
        self.props[self.m.PROPERTY] = repr(1.0)     # left by a killed request long ago
        self.assertFalse(self.tap())

    def test_the_notice_shows_at_once(self):
        self.tap()
        self.assertEqual(len(self.toasts), 1)
        self.assertEqual(len(self.timers), 1)        # its watcher

    def test_the_notice_is_taken_down_when_sources_show(self):
        self.tap()
        fn, args = self.timers[0]
        self.visible = True                         # POV's sources window is up
        fn(*args)
        self.assertEqual(self.builtins, ['Dialog.Close(notification,true)'])

    def test_a_quick_end_takes_the_notice_down(self):
        self.tap()
        fn, args = self.timers[0]
        self.m.request_over()                       # ended within the first second
        fn(*args)
        self.assertEqual(len(self.builtins), 1)

    def test_a_late_end_leaves_pov_own_toast_alone(self):
        clock = iter([1000.0])                     # shown at 1000, checked at 1005
        self.tap()
        fn, args = self.timers[0]
        self.m.request_over()                       # "no results" toast is POV's now
        with mock.patch.object(self.m.time, 'time', lambda: next(clock, 1005.0)):
            fn(*args)
        self.assertEqual(self.builtins, [])

    def test_a_later_request_keeps_its_own_notice(self):
        clock = iter([1000.0, 1001.0])
        with mock.patch.object(self.m.time, 'time', lambda: next(clock, 1001.0)):
            self.tap()
            first = self.timers[0]
            self.assertFalse(self.tap(reused=True))  # fast navigation: same interpreter
        late = iter([2000.0])
        with mock.patch.object(self.m.time, 'time', lambda: next(late, 2005.0)):
            first[0](*first[1])                      # the old watcher stops silently
        self.assertEqual(self.builtins, [])

    def test_a_watcher_never_outlives_its_notice(self):
        self.tap()
        fn, args = self.timers[0]
        sys.modules['xbmc'].Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda s: False)
        fn(*args)                                   # nothing ever shows: gives up after NOTICE_S
        self.assertEqual(self.builtins, [])

    def test_no_notice_during_playback(self):
        self.playing = True                         # POV's own next episode
        self.assertFalse(self.tap())
        self.assertEqual(self.toasts, [])

    def test_dropped_taps_start_no_notice(self):
        self.tap(); self.later_tap()
        self.assertEqual(len(self.timers), 1)
        self.assertEqual(len(self.toasts), 2)       # the notice + "another episode is starting"

    def dropped(self, *after, window=False):
        """A pick, then taps that long after it, all dropped; how long the words of each stay."""
        self.props.clear(); self.times.clear(); self.visible = False
        now = [1000.0]
        with mock.patch.object(self.m.time, 'time', lambda: now[0]):
            self.assertFalse(self.tap())
            self.visible = window
            for seconds in after:
                now[0] = 1000.0 + seconds
                self.assertTrue(self.tap())
        self.assertEqual(self.times.pop(0), 8000)
        return self.times

    def test_the_words_for_a_dropped_tap_stay_as_long_as_the_notice_would_have(self):
        self.assertEqual(self.dropped(2), [6000])
        self.assertEqual(self.dropped(7), [2500])
        self.assertEqual(self.dropped(2, 3, 7.9), [6000])       # once: they are still there
        self.assertEqual(self.dropped(2, 9, 30), [6000, 2500, 2500])    # gone, and still nothing of POV's

    def test_a_tap_right_after_the_pick_gets_no_words(self):
        """Kodi would keep them back until the first notice had its second, and open them over POV's window, which its
        watcher has seen by then (a fast box: 0.5 s from the press)."""
        self.assertEqual(self.dropped(0.2, 0.4, 1.4), [])
        self.assertEqual(self.dropped(0.3, 1.5), [6500])        # the first of them does not count as told

    def test_words_that_come_when_pov_shows_its_window_are_short(self):
        """A slow box: the second tap's script gets its turn when the window is already up, and no watcher is left."""
        self.assertEqual(self.dropped(1, 4, 5, window=True), [2500, 2500, 2500])

    def test_the_next_pick_is_told_about_again(self):
        self.assertEqual(self.dropped(2), [6000])
        self.m.request_over(); self.m._finished(1000.0)
        self.assertFalse(self.tap())
        self.assertTrue(self.later_tap(3))
        self.assertEqual(self.times, [6000, 8000, 5000])

    # -- the trailer behind the posters (on for everyone, so a title is nearly always picked over one) ----------

    def trailer(self, address=TRAILER):
        self.playing, self.file, self.props[self.m.TRAILER] = True, address, address

    def test_a_title_picked_over_its_trailer_says_so_and_takes_no_second_tap(self):
        """QA Kodi, 23 Dec 2026, a list of movies: nothing on the screen after the tap, and the second one opened a
        second search and a second source list."""
        self.trailer()
        self.assertFalse(self.tap())
        self.assertEqual([t[1] for t in self.toasts], ['מחפש מקורות...'])
        first = self.m._LAST[0]
        self.assertTrue(self.later_tap())
        self.assertIn('הבחירה הקודמת', self.toasts[-1][1])
        self.m._LAST[0] = first                     # (one module here, an interpreter for each tap in Kodi)
        self.m.request_over()                       # its source list was closed
        self.assertFalse(self.tap())                # a new choice

    def test_a_trailer_that_is_being_stopped_is_still_not_a_film(self):
        """Its desk empties the property a moment before the player has stopped, just as POV's window opens."""
        self.trailer()
        self.assertFalse(self.tap())
        self.props.pop(self.m.TRAILER)
        self.assertTrue(self.tap())
        self.props.pop(self.m.PROPERTY)             # ... also when the pick itself falls into that moment
        self.toasts.clear()
        self.assertFalse(self.tap())
        self.assertEqual([t[1] for t in self.toasts], ['מחפש מקורות...'])

    def test_a_film_is_a_film_whatever_trailer_played_before_it(self):
        self.trailer()
        self.assertFalse(self.tap())
        self.file = 'https://films.test/two.mkv'    # the film began, the trailer's marks still there or not
        self.toasts.clear()
        self.assertFalse(self.tap())                # POV's own next episode
        self.props.pop(self.m.TRAILER)
        self.assertFalse(self.tap())
        self.assertEqual(self.toasts, [])           # and no notice over the film

    def test_a_playback_that_ends_while_it_is_asked_about(self):
        win, answers = sys.modules['xbmcgui'].Window(10000), iter([True, False, True, True])
        player = types.SimpleNamespace(isPlaying=lambda: next(answers), getPlayingFile=self.playing_file)
        self.props[self.m.LAST_TRAILER], self.file = TRAILER, None
        self.assertFalse(self.m.film_plays(win, player))    # it ended between the two questions
        self.assertTrue(self.m.film_plays(win, player))     # it goes on, and nothing says what it is: as before

    def test_the_notice_over_a_trailer_stays_until_the_sources_show(self):
        for end in ('sources', 'film'):
            self.props.clear(); self.builtins.clear(); self.visible = False
            self.trailer()
            self.assertFalse(self.tap())
            fn, args = self.timers[-1]
            steps = []

            def wait(seconds):
                self.assertEqual(self.builtins, [])     # the trailer alone never takes it down
                steps.append(seconds)
                if len(steps) == 4 and end == 'sources':
                    self.visible = True                 # POV's window; the trailer still on the player
                elif len(steps) == 4:
                    self.file = 'https://films.test/one.mkv'
                return False
            sys.modules['xbmc'].Monitor = lambda: types.SimpleNamespace(waitForAbort=wait)
            fn(*args)
            self.assertEqual((len(steps), self.builtins), (4, ['Dialog.Close(notification,true)']), end)

    def test_the_trailer_is_known_by_the_mark_its_desk_sets(self):
        trailers = (MOD.parents[1] / 'trailers.py').read_text(encoding='utf-8')
        self.assertIn("\nFILE = '%s' " % self.m.TRAILER, trailers)


if __name__ == '__main__':
    unittest.main()
