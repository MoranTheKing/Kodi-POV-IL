"""In the Kodi 22 app the home screen comes first: services nobody needs yet wait for its rows (home_first.py), and Kodi's own
look for add-on updates waits for a quiet moment (quiet_updates.py). On Kodi 21 both do nothing."""
import importlib.util
import json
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
FIRST = 'resources/libs/patches/home_first.py'
NOW = 1798326000
H = 3600


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Kodi:
    """A clock that only waiting moves on, and a home whose rows come when the test says so."""

    def __init__(self, app=True, rows_at=None, shows=(), closing_at=None, trailer='', asks=''):
        self.app, self.rows_at, self.shows, self.closing_at, self.trailer, self.asks, self.now = app, rows_at, shows, closing_at, trailer, asks, 0.0

    def modules(self):
        kodi = self

        class Monitor:
            def waitForAbort(self, seconds):
                kodi.now += seconds
                return self.abortRequested()

            def abortRequested(self):
                return kodi.closing_at is not None and kodi.now >= kodi.closing_at

        def prop(name):
            if name in ('povil.tr.on', 'povil.tr.ask'):
                return kodi.trailer if name == 'povil.tr.on' else kodi.asks
            return str(1000 + kodi.rows_at) if kodi.rows_at is not None and kodi.now >= kodi.rows_at else ''
        return {'xbmc': types.SimpleNamespace(Monitor=Monitor, getCondVisibility=lambda c: c in kodi.shows),
                'xbmcgui': types.SimpleNamespace(Window=lambda n: types.SimpleNamespace(getProperty=prop)),
                'xbmcvfs': types.SimpleNamespace(exists=lambda path: kodi.app and path == 'special://xbmc/system/povil-inside.json')}

    def wait(self):
        first = load(WIZARD / FIRST, 'home_first')
        with patch.dict(sys.modules, self.modules()), patch.object(first.time, 'time', lambda: 1000 + self.now):
            return first.wait(), self.now


class HomeFirstTests(unittest.TestCase):
    def test_only_in_the_app(self):
        self.assertEqual(Kodi(app=False).wait(), (True, 0))

    def test_once_the_rows_are_there(self):
        go, when = Kodi(rows_at=12).wait()
        self.assertTrue(go)
        self.assertTrue(13 < when < 15, when)

    def test_never_longer_than_this(self):
        go, when = Kodi().wait()
        self.assertTrue(go)
        self.assertEqual(when, 40)

    def test_whoever_chose_a_channel_to_start_with_gets_it_at_once(self):
        config = load(WIZARD / 'resources/libs/patches/patches_config.py', 'patches_config').PATCH_CONFIG
        hook = next(p['hook'] for p in config if p['id'] == 'idanplus_home_first')
        for chosen, waited in (((), 1), (('is_startup_ch',), 0), (('is_startup_rd',), 0)):
            asked = []
            addon = types.SimpleNamespace(getSettingBool=lambda name: name in chosen)
            with patch.dict(sys.modules, {'xbmcvfs': types.SimpleNamespace(translatePath=str), 'xbmcaddon': types.SimpleNamespace(Addon=lambda ident: addon),
                                          'home_first': types.SimpleNamespace(wait=lambda: asked.append(1) or True)}), patch.object(sys, 'path', list(sys.path)):
                exec(hook, {})
            self.assertEqual(len(asked), waited, chosen)

    def test_at_once_when_somebody_needs_them(self):
        for shows in (('Player.HasMedia',), ('Window.IsActive(loginscreen)',)):
            self.assertEqual(Kodi(shows=shows).wait(), (True, 0), shows)
        self.assertEqual(Kodi(trailer='1').wait(), (True, 0))
        self.assertEqual(Kodi(asks='plugin://a trailer').wait(), (True, 0), 'its player waits for one of these services')

    def test_a_service_that_begins_anew_later_does_not_wait(self):
        kodi = Kodi(rows_at=5)
        kodi.now = 300.0
        self.assertEqual(kodi.wait(), (True, 300))

    def test_kodi_closes_meanwhile(self):
        go, when = Kodi(closing_at=3).wait()
        self.assertFalse(go)
        self.assertEqual(when, 3)

    def test_one_file_in_three_add_ons(self):
        one = (WIZARD / FIRST).read_bytes().replace(b'\r\n', b'\n')
        for other in ('service.subtitles.kodipovilai', 'plugin.program.orderfavourites-hebrew'):
            self.assertEqual((ROOT / other / 'resources/lib/home_first.py').read_bytes().replace(b'\r\n', b'\n'), one, other)
            self.assertIn('home_first.wait()', (ROOT / other / 'service.py').read_text('utf-8'))

    def test_other_peoples_services_only_in_the_app(self):
        config = load(WIZARD / 'resources/libs/patches/patches_config.py', 'patches_config').PATCH_CONFIG
        wait = [p for p in config if p.get('only_inside')]
        self.assertEqual({p['addon_id'] for p in wait}, {'plugin.video.youtube', 'script.xbmc.unpausejumpback', 'plugin.video.idanplus'})
        for p in wait:
            self.assertTrue(p['optional'])
            compile(p['hook'], p['id'], 'exec')
            self.assertIn('home_first.wait()', p['hook'])


class QuietUpdatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.file = str(self.base / 'Addons33.db')
        question = load(WIZARD / 'resources/libs/update_question.py', 'resources.libs.update_question')
        self.mode, self.asked = 2, []
        libs = types.ModuleType('resources.libs')
        libs.update_question = question

        def rpc(text):
            ask = json.loads(text)
            if ask['method'] == 'Settings.SetSettingValue':
                self.mode = ask['params']['value']
                return json.dumps({'result': True})
            return json.dumps({'result': {'value': self.mode}})
        holder = patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.libs': libs, 'resources.libs.update_question': question,
                                          'xbmc': types.SimpleNamespace(executeJSONRPC=rpc)})
        holder.start()
        self.addCleanup(holder.stop)
        self.quiet = load(WIZARD / 'resources/libs/quiet_updates.py', 'quiet_updates')

    def rows(self, *rows):
        """(lastcheck, nextcheck) in seconds from now; None where Kodi never looked."""
        say = lambda s: None if s is None else time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(NOW + s))
        db = sqlite3.connect(self.file)
        db.execute('DROP TABLE IF EXISTS repo')
        db.execute('CREATE TABLE repo (id integer primary key, addonID text, checksum text, lastcheck text, version text, nextcheck TEXT)')
        db.executemany('INSERT INTO repo (addonID, checksum, lastcheck, nextcheck) VALUES (?, CAST(? AS TEXT), ?, ?)',
                       [('repository.%d' % i, b'\xff\xfe', say(a), say(b)) for i, (a, b) in enumerate(rows)])
        db.commit()
        db.close()

    def following(self):
        db = sqlite3.connect(self.file)
        out = [time.mktime(time.strptime(n, '%Y-%m-%d %H:%M:%S')) - NOW if n else None for n, in db.execute('SELECT nextcheck FROM repo ORDER BY id')]
        db.close()
        return out

    def test_the_next_look_is_days_away(self):
        self.rows((-2 * H, 4 * H), (-2 * H, 22 * H), (None, None))
        self.assertEqual(self.quiet.ahead(self.file, NOW), 2)
        self.assertEqual(self.following(), [94 * H, 94 * H, None])
        self.assertEqual(self.quiet.ahead(self.file, NOW), 0)

    def test_a_repository_that_did_not_answer_keeps_its_hour(self):
        self.rows((-600, 3000), (H * 5, H * 11))                      # (and a box whose clock is not set yet)
        self.assertEqual(self.quiet.ahead(self.file, NOW), 0)
        self.assertEqual(self.following(), [3000, 11 * H])

    def test_once_a_day(self):
        self.rows((-19 * H, 60 * H), (-40 * H, 60 * H))
        self.assertFalse(self.quiet.due(self.file, NOW))
        self.rows((-21 * H, 60 * H), (-40 * H, 60 * H))
        self.assertTrue(self.quiet.due(self.file, NOW))
        self.rows()
        self.assertTrue(self.quiet.due(self.file, NOW))

    def installed(self):
        db = sqlite3.connect(self.file)
        db.execute('CREATE TABLE installed (addonID text, enabled integer)')
        db.executemany('INSERT INTO installed VALUES (?, 1)', [('repository.%d' % i,) for i in range(2)])       # text, as Kodi writes it: not every SQLite looks for text in bytes
        db.execute("UPDATE repo SET version='1.0'")
        db.commit()
        db.close()
        for i in range(2):
            folder = self.base / ('repository.%d' % i)
            folder.mkdir(exist_ok=True)
            (folder / 'addon.xml').write_text('<addon id="repository.%d" version="1.0"></addon>' % i)
        return sys.modules['resources.libs.update_question'].state(self.file, [str(self.base)], NOW)

    def test_a_box_that_forgot_the_time_is_asked_all_the_same(self):
        """Not used for five days, and it starts with an old date: Kodi set its timer by that date, and it would never end."""
        self.rows((-120 * H, -24 * H), (-120 * H, -24 * H))
        self.assertTrue(self.quiet.due(self.file, NOW))
        state = self.installed()
        self.assertEqual(state, 'wait')
        turn = self.quiet.Turn()
        asked = [second for second in range(0, 3000, 20) if turn.ask(second, state, second != 1200)]
        self.assertEqual(asked, [1220, 2440], 'twenty minutes for Kodi itself, then at a quiet moment, and never twice in a row')

    def test_when_kodi_is_asked(self):
        turn = self.quiet.Turn()
        self.assertFalse(turn.ask(0, 'ask', False))
        self.assertTrue(turn.ask(20, 'ask', True))
        self.assertEqual([s for s in range(40, 700, 20) if turn.ask(s, 'ask', True)], [620], 'nobody answered yet')
        turn = self.quiet.Turn()
        self.assertFalse(turn.ask(0, 'wait', True))
        self.assertFalse(turn.ask(1000, 'done', True))
        self.assertFalse(turn.ask(1300, 'wait', True), 'Kodi looked in between: counted anew')

    def test_switched_on_once(self):
        folder = str(self.base / 'wizard')
        self.assertTrue(self.quiet.switch_on(folder))
        self.assertEqual(self.mode, 0)
        self.mode = 2                                                  # the viewer's own choice, later
        self.assertFalse(self.quiet.switch_on(folder))
        self.assertEqual(self.mode, 2)

    def test_who_moved_here_with_never_keeps_it(self):
        folder = self.base / 'wizard'
        folder.mkdir()
        (folder / 'kodi21_settings.json').write_text(json.dumps({'general.addonupdates': '2'}))
        self.assertFalse(self.quiet.switch_on(str(folder)))
        self.assertEqual(self.mode, 2)
        (folder / 'quiet_updates.json').unlink()
        (folder / 'kodi21_settings.json').write_text(json.dumps({'general.addonupdates': '0'}))
        self.assertTrue(self.quiet.switch_on(str(folder)))

    def test_only_tell_is_a_choice(self):
        self.mode = 1
        self.assertFalse(self.quiet.switch_on(str(self.base / 'wizard')))
        self.assertEqual(self.mode, 1)

    def test_the_app_begins_with_never(self):
        text = (ROOT / 'tools/kodi22/build_inside.py').read_text('utf-8')
        self.assertIn("wants['general.addonupdates'] = '2'", text)
        self.assertIn('quiet_updates.run(_MONITOR)', (WIZARD / 'startup.py').read_text('utf-8'))
        self.assertIn("if ident != 'general.addonupdates' and ident in moved", (WIZARD / 'resources/libs/inside_app.py').read_text('utf-8'))


if __name__ == '__main__':
    unittest.main()
