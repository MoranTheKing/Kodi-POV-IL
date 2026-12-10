"""MoranSubs 0.3.122: a subtitle whose timing was not verified says why.

Field (10 Dec 2026): a viewer read "not verified" as "out of sync" while the subtitle was fine; it mostly meant
there was no reliable reference to compare with.  The status record already carries its source; the short label
(the subtitle picker, skins) and the overlay's heading now follow it: the check did not run or finish, the file's
own audio puts the subtitle on another clock, or a single episode was placed in a file of several."""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'

NOTHING = 'אין מקור אמין לבדיקה'
UNFINISHED = 'בדיקת התזמון לא הושלמה'


class UnverifiedReason(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        props = self.props = {}
        stream = self.stream = {'url': 'https://media.invalid/movie.mkv?id=A&token=one'}
        xbmc = types.ModuleType('xbmc')
        xbmc.Player = lambda: types.SimpleNamespace(getPlayingFile=lambda: stream['url'])
        xbmc.sleep = lambda _ms: None
        xbmc.getInfoLabel = lambda _label: props.get('moransubs.current_sub', '')
        xbmcgui = types.ModuleType('xbmcgui')
        xbmcgui.Window = lambda _wid: types.SimpleNamespace(
            getProperty=lambda key: props.get(key, ''),
            setProperty=lambda key, value: props.__setitem__(key, value),
            clearProperty=lambda key: props.pop(key, None))
        mods = patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': xbmcgui,
                                        'xbmcaddon': types.ModuleType('xbmcaddon'),
                                        'xbmcvfs': types.ModuleType('xbmcvfs')})
        mods.start()
        self.addCleanup(mods.stop)
        spec = importlib.util.spec_from_file_location('kodi_utils_unverified_reason', LIB / 'kodi_utils.py')
        self.ku = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ku)

    def status(self, state, source):
        link = 'pool://subtitle?hash=one'
        self.ku.set_current_subtitle(link)
        self.assertTrue(self.ku.set_subtitle_sync_status(state, source=source))
        return self.ku.get_subtitle_sync_status(link)

    def test_every_source_that_ends_a_check_early_is_an_unfinished_check(self):
        # every 'unverified' source SubSync and translate publish besides 'local' and 'cache'
        for source in ('missing', 'delivery', 'read-error', 'empty', 'no-result', 'error', 'queue',
                       'no-release', 'fallback-failed', 'unapplied'):
            status = self.status('unverified', source)
            self.assertEqual((status['kind'], status['label']), ('unfinished', UNFINISHED), source)

    def test_no_reference_or_a_weak_one_is_nothing_reliable_to_compare_with(self):
        for source in ('local', 'cache', '', 'something-new'):
            status = self.status('unverified', source)
            self.assertEqual((status['kind'], status['label']), ('nothing', NOTHING), source)

    def test_the_files_audio_and_a_double_file_say_so(self):
        self.assertEqual(self.status('unverified', 'conflict')['label'], 'ייתכן שהתזמון לא מתאים')
        self.assertEqual(self.status('unverified', 'double')['label'], 'התזמון לא נבדק (כמה פרקים)')

    def test_the_other_states_are_as_they_were(self):
        for state, label in (('checking', 'תזמון בבדיקה'), ('confirmed', 'כבר מסונכרנת'),
                             ('fixed', 'סונכרנה אוטומטית')):
            status = self.status(state, 'conflict')
            self.assertEqual(status['label'], label)
            self.assertNotIn('kind', status)
        self.assertEqual(self.ku.subtitle_sync_status_label('unverified'), NOTHING)

    def test_the_record_itself_is_unchanged(self):
        status = self.status('unverified', 'queue')
        self.assertEqual(status['source'], 'queue')
        raw = [value for key, value in self.props.items() if key.startswith(self.ku._CURRENT_SUB_STATUS_PROP + '.')]
        self.assertEqual(len(raw), 1)
        self.assertNotIn('kind', raw[0])
        self.assertNotIn('label', raw[0])


if __name__ == '__main__':
    unittest.main()
