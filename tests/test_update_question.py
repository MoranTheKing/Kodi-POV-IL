"""Wizard 0.5.109: the start asks Kodi for add-on updates only while Kodi is not looking for them itself (update_question.py)."""
import importlib.util
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
spec = importlib.util.spec_from_file_location('update_question', WIZARD / 'resources/libs/update_question.py')
question = importlib.util.module_from_spec(spec)
spec.loader.exec_module(question)
NOW = 1798326000
H = 3600


def at(seconds):
    return None if seconds is None else time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(NOW + seconds))


class UpdateQuestionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.file = self.base / 'a #1' / 'Addons33.db'
        self.file.parent.mkdir()

    def state(self, *rows):
        """rows: (id, enabled, version on the disk, version when asked, last, next); last/next in seconds from now, 'no row' for a repository Kodi never asked."""
        self.file.unlink(missing_ok=True)
        db = sqlite3.connect(self.file)
        db.execute('CREATE TABLE repo (id integer primary key, addonID text, checksum text, lastcheck text, version text, nextcheck TEXT)')
        db.execute('CREATE TABLE installed (id INTEGER PRIMARY KEY, addonID TEXT UNIQUE, enabled BOOLEAN)')
        for name, enabled, disk, asked, last, following in rows:
            db.execute('INSERT INTO installed (addonID, enabled) VALUES (?, ?)', (name, enabled))
            if disk:
                folder = self.base / 'addons' / name
                folder.mkdir(parents=True, exist_ok=True)
                (folder / 'addon.xml').write_text('<?xml version="1.0"?>\n<addon id="%s"\n  version="%s"/>' % (name, disk))
            if last != 'no row':
                db.execute('INSERT INTO repo (addonID, checksum, lastcheck, version, nextcheck) VALUES (?, CAST(? AS TEXT), ?, ?, ?)',
                           (name, b'\xff\xfeF', at(last), asked, at(following)))
        db.commit()
        db.close()
        return question.state(str(self.file), [str(self.base / 'addons')], NOW)

    KODI = ('repository.xbmc.org', 1, '3.4.0', '3.4.0', -2 * H, 4 * H)

    def test_kodi_idle(self):
        self.assertEqual(self.state(self.KODI, ('repository.one', 1, '1.0', '1.0', -9 * H, 15 * H)), 'ask')

    def test_kodi_has_just_looked_and_may_still_be_installing(self):
        # every repository's next check is hours away already while the downloads run
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -3, 6 * H), ('repository.one', 1, '1.0', '1.0', -5, 24 * H)), 'done')
        self.assertEqual(self.state(self.KODI, ('repository.one', 1, '1.0', '1.0', -500, 24 * H)), 'done')

    def test_a_look_that_nobody_answered(self):
        # Kodi writes the time of a failed look as well, and comes back an hour later: the network was not up yet
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -20, H - 20), ('repository.one', 1, '1.0', '1.0', -20, H - 20)), 'wait')
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -660, H - 660), ('repository.one', 1, '1.0', '1.0', -660, H - 660)), 'ask')
        # one dead repository is nothing unusual
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -20, 6 * H), ('repository.dead', 1, '1.0', '1.0', -20, H - 20)), 'done')

    def test_kodi_is_about_to_look(self):
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -20 * H, -14 * H)), 'wait')
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', -6 * H, 60)), 'wait')
        self.assertEqual(self.state(self.KODI, ('repository.new', 1, '1.0', None, 'no row', None)), 'wait')
        self.assertEqual(self.state(self.KODI, ('repository.odd', 1, '1.0', '1.0', None, None)), 'wait')
        self.assertEqual(self.state(self.KODI, ('repository.newer', 1, '1.1', '1.0', -9 * H, 15 * H)), 'wait')

    def test_a_repository_that_is_switched_off_says_nothing(self):
        self.assertEqual(self.state(self.KODI, ('repository.off', 0, '1.0', '1.0', -999 * H, -900 * H), ('repository.never', 0, '1.0', None, 'no row', None)), 'ask')

    def test_a_clock_that_is_not_set_yet(self):
        self.assertEqual(self.state(('repository.xbmc.org', 1, '3.4.0', '3.4.0', 9999 * H, 9999 * H)), 'wait')

    def test_no_repository_and_no_database(self):
        self.assertEqual(self.state(), 'done')
        missing = self.base / 'Addons0.db'
        with self.assertRaises(sqlite3.Error):
            question.state(str(missing), [], NOW)
        self.assertFalse(missing.exists())          # reading must not leave an empty database behind

    def run_with(self, states, never=False, media=False, abort_after=99):
        asked, waits = [], []
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, getCondVisibility=lambda c: media and c == 'Player.HasMedia',
                                     executeJSONRPC=lambda q: '{"result": {"value": %d}}' % (2 if never else 0))
        libs = types.ModuleType('resources.libs')
        libs.db = types.SimpleNamespace(forceUpdate=lambda startup: asked.append(startup), latest_db=lambda _: 'Addons33.db')
        common = types.ModuleType('resources.libs.common')
        common.logging = types.SimpleNamespace(log=lambda *a, **k: None)
        config = types.ModuleType('resources.libs.common.config')
        config.CONFIG = types.SimpleNamespace(ADDONS='', DATABASE='')
        monitor = types.SimpleNamespace(waitForAbort=lambda s: waits.append(s) or len(waits) >= abort_after)
        todo = list(states)

        def state(*_):
            x = todo.pop(0) if len(todo) > 1 else todo[0]
            if isinstance(x, Exception):
                raise x
            return x
        modules = {'xbmc': xbmc, 'xbmcvfs': types.SimpleNamespace(translatePath=str), 'resources': types.ModuleType('resources'),
                   'resources.libs': libs, 'resources.libs.common': common, 'resources.libs.common.config': config}
        with patch.dict(sys.modules, modules), patch.object(question, 'state', state):
            question.run(monitor)
        return asked, len(waits)

    def test_the_one_question_of_a_start(self):
        self.assertEqual(self.run_with(['ask']), ([True], 0))
        self.assertEqual(self.run_with(['wait', 'wait', 'done']), ([], 2))
        self.assertEqual(self.run_with(['wait', sqlite3.OperationalError('locked'), 'ask']), ([True], 2))
        self.assertEqual(self.run_with(['wait']), ([True], question.TRIES))                      # Kodi never looked: asked in the end
        self.assertEqual(self.run_with([sqlite3.OperationalError('locked')]), ([], question.TRIES))
        self.assertEqual(question.TRIES * question.STEP, 1200)
        self.assertEqual(self.run_with(['wait'], abort_after=1), ([], 1))
        self.assertEqual(self.run_with(['wait'], never=True), ([True], 0))
        self.assertEqual(self.run_with(['wait', 'ask'], media=True), ([], question.TRIES))      # never into a film
        self.assertEqual(self.run_with(['wait'], media=True), ([], question.TRIES))
        self.assertEqual(self.run_with(['ask'], media=True), ([True], 0))                       # the start itself asks as it always did

    def test_the_start_asks_only_through_it(self):
        startup = (WIZARD / 'startup.py').read_text('utf8')
        self.assertNotIn('forceUpdate(', startup)
        self.assertIn("_start_watch('POVILUpdates', _ask_for_updates)", startup)


if __name__ == '__main__':
    unittest.main()
