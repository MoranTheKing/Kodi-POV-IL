"""In the Kodi 22 app the home screen comes first: services nobody needs yet wait for its rows (home_first.py), and Kodi's own
look for add-on updates waits for a quiet moment (quiet_updates.py). On Kodi 21 both do nothing."""
import importlib.util
import json
import re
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

    def __init__(self, app=True, rows_at=None, shows=(), closing_at=None, trailer='', asks='', key_at=None, login_until=0, dumb=False, closed=False):
        self.app, self.rows_at, self.shows, self.closing_at, self.trailer, self.asks, self.now = app, rows_at, shows, closing_at, trailer, asks, 0.0
        self.key_at, self.login_until, self.dumb, self.closed = key_at, login_until, dumb, closed
        self.direct, self.asked, self.named, self.knocks = [], [], [], 0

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

        def shown(condition):
            return condition in kodi.shows or condition == 'Window.IsActive(loginscreen)' and kodi.now < kodi.login_until

        def direct(condition):
            kodi.direct.append(condition)
            return shown(condition)

        def rpc(text):
            ask = json.loads(text)
            assert ask['method'] == 'XBMC.GetInfoBooleans', ask
            if ask['params']['booleans'] == ['true']:           # (only to hear whether anybody answers: null is what both Kodis say once they close)
                kodi.knocks += 1
                return json.dumps({'id': 1, 'jsonrpc': '2.0', 'result': None if kodi.closed else {'true': True}})
            kodi.asked += ask['params']['booleans']
            return json.dumps({'id': 1, 'jsonrpc': '2.0', 'result': {} if kodi.dumb else {c: shown(c) for c in ask['params']['booleans']}})

        def idle():
            return 0 if kodi.key_at is not None and kodi.key_at <= kodi.now < kodi.key_at + 1 else 60
        return {'xbmc': types.SimpleNamespace(Monitor=Monitor, getCondVisibility=direct, executeJSONRPC=rpc, getGlobalIdleTime=idle),
                'xbmcgui': types.SimpleNamespace(Window=lambda n: types.SimpleNamespace(getProperty=prop)),
                'xbmcvfs': types.SimpleNamespace(exists=lambda path: kodi.app and path == 'special://xbmc/system/povil-inside.json',
                                                 translatePath=lambda path: kodi.named.append(path) or 'C:/' + path.split('//')[1])}

    def wait(self, *how):
        first = load(WIZARD / FIRST, 'home_first')
        with patch.dict(sys.modules, self.modules()), patch.object(first.time, 'time', lambda: 1000 + self.now):
            return first.wait(*how), self.now


class HomeFirstTests(unittest.TestCase):
    def test_only_in_the_app(self):
        self.assertEqual(Kodi(app=False).wait(), (True, 0))

    def test_once_the_rows_are_there(self):
        go, when = Kodi(rows_at=12).wait()
        self.assertTrue(go)
        self.assertTrue(13 < when < 15, when)

    def test_everybody_in_his_own_turn(self):
        whens = [Kodi(rows_at=12).wait(turn)[1] for turn in (1, 2.5, 4.5, 6.5, 8, 9, 10)]
        self.assertEqual(whens, sorted(set(whens)))
        self.assertEqual(whens[0], 13)
        self.assertEqual(whens[-1], 22)

    def test_not_while_the_remote_is_being_pressed(self):
        self.assertEqual(Kodi(rows_at=12, key_at=13).wait(1), (True, 14))

    def test_never_longer_than_this(self):
        go, when = Kodi().wait()
        self.assertTrue(go)
        self.assertEqual(when, 40)

    def test_nobody_begins_while_kodi_asks_who_is_watching(self):
        """Kodi stops them all when somebody is chosen; its time only counts from then on"""
        go, when = Kodi(rows_at=3, login_until=90).wait()
        self.assertTrue(go)
        self.assertTrue(when < 6, 'a row was there: somebody was chosen before')
        go, when = Kodi(login_until=90).wait()
        self.assertTrue(go)
        self.assertTrue(125 < when < 131, when)

    def test_whoever_chose_a_channel_to_start_with_gets_it_at_once(self):
        config = load(WIZARD / 'resources/libs/patches/patches_config.py', 'patches_config').PATCH_CONFIG
        hook = next(p['hook'] for p in config if p['id'] == 'idanplus_home_first')
        for chosen, waited in (((), 1), (('is_startup_ch',), 0), (('is_startup_rd',), 0)):
            asked = []
            addon = types.SimpleNamespace(getSettingBool=lambda name: name in chosen)
            with patch.dict(sys.modules, {'xbmcvfs': types.SimpleNamespace(translatePath=str), 'xbmcaddon': types.SimpleNamespace(Addon=lambda ident: addon),
                                          'home_first': types.SimpleNamespace(wait=lambda turn: asked.append(turn) or True)}), patch.object(sys, 'path', list(sys.path)):
                exec(hook, {})
            self.assertEqual(len(asked), waited, chosen)

    def test_at_once_when_somebody_needs_them(self):
        for needed, when in ((True, 0), (False, 40)):          # (only the ones a film or a trailer cannot do without)
            self.assertEqual(Kodi(shows=('Player.HasMedia',)).wait(2, needed), (True, when))
            self.assertEqual(Kodi(trailer='1').wait(2, needed), (True, when))
            self.assertEqual(Kodi(asks='plugin://a trailer').wait(2, needed), (True, when), 'its player waits for one of these services')

    def test_not_for_rows_that_wait_for_the_service_itself(self):
        """A profile that was left in its first seconds: the home stands, but Onyx does not know yet which chart its first row shows. The Wizard says so -- after
        its start, which waited for that row (28 Dec 2026: forty seconds without a film)"""
        words = re.search(r'^NO_CHART = .*$', (WIZARD / 'startup.py').read_text('utf-8'), re.M).group(0)
        scope = {}
        exec(words, scope)
        self.assertEqual(scope['NO_CHART'], 'Window.IsVisible(home) + !String.IsEqual(Window(home).Property(povil.community.movie),1)'
                                            ' + !String.IsEqual(Window(home).Property(povil.community.fallback.movie),1)')
        self.assertEqual(Kodi(shows=(scope['NO_CHART'],)).wait(1, True, scope['NO_CHART']), (True, 0))
        self.assertEqual(Kodi().wait(1, True, scope['NO_CHART']), (True, 40), 'the chart is known: the row comes first')
        self.assertIn('home_first.wait(1, True, NO_CHART)', (WIZARD / 'startup.py').read_text('utf-8'))

    def test_a_service_that_begins_anew_later_does_not_wait(self):
        kodi = Kodi(rows_at=5)
        kodi.now = 300.0
        self.assertEqual(kodi.wait(), (True, 300))

    def test_kodi_closes_meanwhile(self):
        go, when = Kodi(closing_at=3).wait()
        self.assertFalse(go)
        self.assertEqual(when, 3)

    def test_kodi_had_said_so_before_the_service_began(self):
        """A slow box, closed twelve seconds after it was opened: the Wizard's service read its first line two seconds after Kodi's word, and Kodi stood there for forty."""
        kodi = Kodi(closed=True)
        self.assertEqual((kodi.wait(), kodi.knocks), ((False, 0), 1))
        self.assertEqual((Kodi(rows_at=2).wait()[0], Kodi(closed=True, shows=('Player.HasMedia',)).wait(2, True)), (True, (False, 0)))

    def test_a_service_outside_the_app_hears_of_it_when_it_waits_for_the_first_time(self):
        for closed in (True, False):
            kodi = Kodi(app=False, closed=closed)
            modules = kodi.modules()
            first = load(WIZARD / FIRST, 'home_first')
            with patch.dict(sys.modules, modules):
                self.assertTrue(first.wait(), 'nobody is kept waiting here')
                self.assertEqual(kodi.knocks, 0, 'a Kodi that is busy would answer late: not before the service has time')
                its = modules['xbmc'].Monitor()
                self.assertFalse(its.abortRequested())
                self.assertIs(its.waitForAbort(2), closed)
                self.assertIs(modules['xbmc'].Monitor().abortRequested(), closed, 'and all that it makes later know it')
                its.waitForAbort(2)
            self.assertEqual(kodi.knocks, 1, 'asked once')

    def test_a_kodi_that_cannot_be_asked(self):
        for answer in ('no words', 'null', '[]', '{"error": {"code": -32601}}', None):
            kodi = Kodi(app=False)
            modules = kodi.modules()
            modules['xbmc'].executeJSONRPC = lambda text: answer
            with patch.dict(sys.modules, modules):
                first = load(WIZARD / FIRST, 'home_first')
                self.assertIs(first.closing(), False, answer)

    def test_one_file_in_three_add_ons(self):
        one = (WIZARD / FIRST).read_bytes().replace(b'\r\n', b'\n')
        for other, turn in (('service.subtitles.kodipovilai', 'home_first.wait(2.5, True)'), ('plugin.program.orderfavourites-hebrew', 'home_first.wait(6.5)')):
            self.assertEqual((ROOT / other / 'resources/lib/home_first.py').read_bytes().replace(b'\r\n', b'\n'), one, other)
            self.assertIn(turn, (ROOT / other / 'service.py').read_text('utf-8'))

    def test_other_peoples_services_only_in_the_app(self):
        config = load(WIZARD / 'resources/libs/patches/patches_config.py', 'patches_config').PATCH_CONFIG
        wait = {p['addon_id']: p for p in config if p['id'].endswith('_home_first')}
        turns = {'plugin.video.pov': 'home_first.wait(4.5)', 'plugin.video.idanplus': 'home_first.wait(8)', 'script.xbmc.unpausejumpback': 'home_first.wait(9)',
                 'plugin.video.youtube': 'home_first.wait(10, True)'}
        self.assertEqual(set(wait), set(turns))
        for name, p in wait.items():
            self.assertTrue(p['optional'])
            compile(p['hook'], p['id'], 'exec')
            self.assertIn(turns[name], p['hook'])
        # these two ask Kodi questions as long as they live: on Kodi 21 they get the way of asking that holds nobody up (and wait for nothing)
        self.assertEqual({name for name, p in wait.items() if not p.get('only_inside')}, {'plugin.video.pov', 'plugin.video.youtube'})
        # (and only the app put POV somewhere else than where it looks for its windows)
        self.assertEqual([p['id'] for p in config if p.get('only_inside') and p['id'] not in {q['id'] for q in wait.values()}], ['pov_windows_place'])


class SomebodyElseWantsToWatch(unittest.TestCase):
    """Kodi changes the profile: its main thread stops every service, one after another, with its list of profiles and the turn to draw in its hand. A service
    that asked for one of the two just then was waited for, or stopped Kodi for good (measured 28 Dec 2026: 26 seconds on Kodi 21, for ever on 22)."""

    def test_the_two_folders_are_asked_for_at_once_and_only_then(self):
        for app in (True, False):
            kodi = Kodi(app=app, rows_at=3)
            first = load(WIZARD / FIRST, 'home_first')
            with patch.dict(sys.modules, kodi.modules()), patch.object(first.time, 'time', lambda: 1000 + kodi.now):
                self.assertTrue(first.wait())
            self.assertEqual(kodi.named, ['special://database/', 'special://thumbnails/'])
            self.assertEqual(first.folders, {'database': 'C:/database/', 'thumbnails': 'C:/thumbnails/'})

    def test_questions_do_not_wait_for_the_turn_to_draw(self):
        kodi = Kodi(shows=('Player.HasMedia',))
        modules = kodi.modules()
        first = load(WIZARD / FIRST, 'home_first')
        with patch.dict(sys.modules, modules):
            first.early()
            first.early()          # (a second time changes nothing)
            ask = modules['xbmc'].getCondVisibility
            self.assertIs(ask('Player.HasMedia'), True)
            self.assertIs(ask('Player.Paused'), False)
        self.assertEqual((kodi.asked, kodi.direct), (['Player.HasMedia', 'Player.Paused'], []))

    def test_without_an_answer_the_old_way(self):
        kodi = Kodi(shows=('Player.HasMedia',), dumb=True)
        modules = kodi.modules()
        with patch.dict(sys.modules, modules):
            load(WIZARD / FIRST, 'home_first').early()
            self.assertIs(modules['xbmc'].getCondVisibility('Player.HasMedia'), True)
        self.assertEqual(kodi.direct, ['Player.HasMedia'])

    def test_who_comes_too_late_hears_it_all_the_same(self):
        """Kodi says once that a service has to end, to the monitors that are there. YouTube makes its own after two seconds of reading."""
        kodi, there = Kodi(app=False), []

        class Strict(type):
            """Kodi 22: nobody changes one of its classes, or one made of it, once it is there."""
            def __setattr__(cls, name, value):
                raise AttributeError("cannot modify read-only attribute '%s'" % name)

        class Monitor(metaclass=Strict):
            def __init__(self):
                self.told = False
                there.append(self)

            def abortRequested(self):
                return self.told

            def waitForAbort(self, timeout=-1):
                kodi.now += timeout
                return self.told
        modules = dict(kodi.modules())
        modules['xbmc'].Monitor = Monitor
        first = load(WIZARD / FIRST, 'home_first')
        with patch.dict(sys.modules, modules):
            first.early()
            self.assertTrue(first.wait(10, True), 'outside the app nobody waits')
            self.assertEqual(len(there), 1, 'one is enough, however often it is asked for')

            class Its(modules['xbmc'].Monitor):             # (as an add-on makes its own)
                def __init__(self):
                    super().__init__()
                    self.heard = []
            before = Its()
            self.assertFalse(before.abortRequested() or before.waitForAbort(3))
            self.assertEqual(kodi.now, 3)
            for monitor in there:
                monitor.told = True
            after = Its()
            self.assertFalse(after.told)
            self.assertTrue(before.abortRequested() and before.waitForAbort(3))
            self.assertTrue(after.abortRequested() and after.waitForAbort(5) and after.waitForAbort())
            self.assertEqual(kodi.now, 3, 'and nobody waits any more')

    def test_who_reads_these_folders_takes_them_from_there(self):
        """xbmcvfs.translatePath of one of Kodi's own folders does not let go of Python while the profile is being changed"""
        mine = {'plugin.program.kodipovilwizard/resources/libs/common/config.py': ("early.get('database') or ", "early.get('thumbnails') or "),
                'service.subtitles.kodipovilai/resources/lib/addon_autoupdate_repair.py': ("home_first.folders.get('database') or ",)}
        import re
        asks = re.compile(r"translatePath\(\s*'special://(?:database|thumbnails|userdata)/")
        for part in ('plugin.program.kodipovilwizard', 'service.subtitles.kodipovilai', 'plugin.program.orderfavourites-hebrew'):
            for path in (ROOT / part).rglob('*.py'):
                name, text = path.relative_to(ROOT).as_posix(), path.read_text('utf-8', 'replace')
                for found in asks.finditer(text):
                    line = text[text.rfind('\n', 0, found.start()) + 1:text.find('\n', found.end())]
                    if name.endswith('restore.py'):
                        continue          # (the viewer's own restore, not a service)
                    self.assertTrue(any(first in line for first in mine.get(name, ())), name + ': ' + line.strip())

    def test_the_wizard_does_it_before_anything_else(self):
        text = (WIZARD / 'startup.py').read_text('utf-8')
        begins = text.index('def _the_row_goes_first')
        self.assertLess(begins, text.index('from resources.libs.common import safe_labels'))
        self.assertLess(text.index('home_first.early()'), text.index("text(here + 'kodipovil.inside')"))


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
