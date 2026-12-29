"""The automatic subtitle runs again when the same file is played a second time in a row."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'service.subtitles.kodipovilai/resources/lib/autosub_service.py'


def load(playing):
    xbmc = types.ModuleType('xbmc')

    class Player(object):
        def __init__(self, *a, **k):
            pass

        def getPlayingFile(self):
            return 'film.mkv'

        def isPlaying(self):
            if isinstance(playing[0], Exception):
                raise playing[0]
            return playing[0]

    xbmc.Player = Player
    with patch.dict(sys.modules, {'xbmc': xbmc}):
        spec = importlib.util.spec_from_file_location('autosub_replay_test', MODULE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class ReplayTests(unittest.TestCase):
    def test_a_stop_with_nothing_playing_forgets_the_file(self):
        playing = [False]
        m = load(playing)
        for event in ('onPlayBackStopped', 'onPlayBackEnded', 'onPlayBackError'):
            m.STATE['last_file'] = 'film.mkv'
            getattr(m.AutoSubPlayer(), event)()
            self.assertIsNone(m.STATE['last_file'], event)

    def test_started_again_over_itself(self):
        # pressed again from the menu while it plays behind it: a new opening, and no stop before it
        home = types.ModuleType('xbmcgui')
        home.Window = lambda number: types.SimpleNamespace(getProperty=lambda name: trailer[0])
        m = load([True])
        with patch.dict(sys.modules, {'xbmcgui': home}):
            for trailer, left in (([''], None), (['another.mp4'], None), (['film.mkv'], 'film.mkv')):       # (the home's trailer is no viewing)
                m.STATE.update(last_file='film.mkv', active_file='film.mkv', busy=True)
                m.AutoSubPlayer().onPlayBackStarted()
                self.assertEqual((m.STATE['last_file'], m.STATE['active_file']), (left, left or ''), trailer)

    def test_a_viewing_whose_run_is_still_at_work(self):
        """Started again within the first seconds, while the timing of the first one was still being checked: "busy with this
        file" turned the second one away (QA Kodi 21, Dec 2026)."""
        playing = [True]
        m = load(playing)
        self.assertIn("if STATE['busy'] and STATE['active_file'] == _playback_file:\n            return", MODULE.read_text(encoding='utf-8'))
        for event in ('onPlayBackStopped', 'onPlayBackStarted'):
            m.STATE.update(last_file='film.mkv', active_file='film.mkv', busy=True)
            playing[0] = event == 'onPlayBackStarted'
            getattr(m.AutoSubPlayer(), event)()
            self.assertEqual((m.STATE['active_file'], m.STATE['busy']), ('', True), event)     # (busy ends with the run that is on)

    def test_a_stop_while_another_file_plays_keeps_that_files_mark(self):
        # the old file's stop can arrive after the new one started: its run owns last_file
        playing = [True]
        m = load(playing)
        m.STATE['last_file'] = 'next-film.mkv'
        m.AutoSubPlayer().onPlayBackStopped()
        self.assertEqual(m.STATE['last_file'], 'next-film.mkv')

    def test_a_player_that_cannot_be_asked_changes_nothing(self):
        playing = [RuntimeError('no player')]
        m = load(playing)
        m.STATE['last_file'] = 'film.mkv'
        self.assertFalse(m.playback_over())
        self.assertEqual(m.STATE['last_file'], 'film.mkv')

    def test_the_repeat_guard_is_still_what_stops_a_second_onavstarted(self):
        src = MODULE.read_text(encoding='utf-8')
        self.assertIn("if f and f == STATE['last_file']:", src)
        self.assertEqual(src.count("STATE['last_file'] = None"), 1)


if __name__ == '__main__':
    unittest.main()
