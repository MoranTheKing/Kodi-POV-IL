"""Profile repair preserves accounts, preferences and native lock semantics."""
import importlib.util
from contextlib import closing
import json
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET
import kodi_command_for_tests
import povil_place_for_tests
from test_provisioning_gate import _load_function

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
ARCHIVE = ROOT / 'plugin.program.kodipovilwizard/resources/bootstrap/config.zip'
spec = importlib.util.spec_from_file_location('profile_store', LIBS / 'profile_store.py')
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


class SkinsInOrder(unittest.TestCase):
    """The look at the build's skins costs a weak streamer a second at every start: only a file that changed is worth it."""
    def setUp(self):
        import ast
        import os
        raw = tempfile.TemporaryDirectory()
        self.addCleanup(raw.cleanup)
        self.root, self.version, self.looks, self.breaks, self.changed, self.policy, self.done = Path(raw.name), '1', [], False, False, None, []

        def look(path):
            self.looks.append(Path(path).parts[-3] + '/' + Path(path).name)
            if self.breaks:
                raise ET.ParseError('half a file')
            return self.changed
        tree = ast.parse((LIBS / 'build_profiles.py').read_text('utf-8'))
        wanted = [n for n in tree.body if getattr(n, 'name', '') in ('_skins_stand', 'install_login_hooks')
                  or isinstance(n, ast.Assign) and n.targets[0].id in ('SKINS', 'WIZARD', 'LOOKED_AT')]
        self.assertEqual(len(wanted), 5)
        scope = dict(os=os, ET=ET, xbmcvfs=types.SimpleNamespace(translatePath=lambda p: str(self.root / p.split('://')[1].rstrip('/')) + '/'),
                     xbmcaddon=types.SimpleNamespace(Addon=lambda i: types.SimpleNamespace(getAddonInfo=lambda k: self.version)),
                     xbmc=types.SimpleNamespace(log=lambda *a: None, LOGWARNING=2, getSkinDir=lambda: 'skin.povil.onyx', executebuiltin=self.done.append),
                     povil_place=types.SimpleNamespace(under=os.path.join), profile_age_guard=types.SimpleNamespace(active_policy=lambda: self.policy),
                     install_bootstrap=lambda path: None, install_login_design=look)
        exec(compile(ast.Module(wanted, []), 'build_profiles.py', 'exec'), scope)
        self.modules = {'resources': types.ModuleType('resources'), 'resources.libs': types.SimpleNamespace(child_profiles=types.SimpleNamespace(install_home=look))}
        self.run_ = scope['install_login_hooks']
        for name in ('skin.povil.onyx/xml/Home.xml', 'skin.povil.onyx/xml/LoginScreen.xml', 'skin.estuary/xml/Home.xml'):
            self.file(name, '<window/>')

    def file(self, name, text):
        path = self.root / 'home/addons' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def look(self):
        self.looks.clear()
        with mock.patch.dict(sys.modules, self.modules):
            self.run_()
        return self.looks

    def test_what_is_in_order_is_not_read_again(self):
        self.assertEqual(self.look(), ['skin.povil.onyx/Home.xml', 'skin.povil.onyx/LoginScreen.xml', 'skin.estuary/Home.xml'])
        self.assertEqual(self.look(), [], 'the next start')
        kept = self.root / 'masterprofile/addon_data/plugin.program.kodipovilwizard/skins_in_order.txt'
        self.assertEqual(len(kept.read_text('utf-8').split('\n')), 4)
        kept.write_text('half of i')
        self.assertEqual(len(self.look()), 3, 'the power went while it was written')

    def test_whatever_changes_is_looked_at(self):
        import os
        self.look()
        self.file('skin.povil.onyx/xml/Home.xml', '<window id="1"/>')
        self.assertEqual(len(self.look()), 3, 'the skin was updated')
        home = self.root / 'home/addons/skin.povil.onyx/xml/Home.xml'
        os.utime(home, ns=(1, 1))
        self.assertEqual(len(self.look()), 3, 'as long as before, but another one')
        self.file('skin.povil.onyx/resources/ChildHome.xml', '<window/>')
        self.assertEqual(len(self.look()), 3, 'what the home is made of')
        self.file('skin.arctic.fuse.3/1080i/Home.xml', '<window/>')
        self.assertEqual(len(self.look()), 4, 'a skin that came later')
        self.version = '2'
        self.assertEqual(len(self.look()), 4, 'another Wizard may want something else')
        self.assertEqual(self.look(), [])

    def test_a_file_that_could_not_be_read_is_tried_at_every_start(self):
        self.breaks = True
        self.assertEqual(len(self.look()), 3)
        self.assertEqual(len(self.look()), 3)
        self.breaks = False
        self.assertEqual(len(self.look()), 3)
        self.assertEqual(self.look(), [])

    def test_a_childs_home_that_was_written_anew_is_shown(self):
        self.changed, self.policy = True, {'age': 6}
        self.look()
        self.assertEqual(self.done, ['ReloadSkin()'])
        self.look()
        self.assertEqual(self.done, ['ReloadSkin()'], 'once')


class ProfileStoreTests(unittest.TestCase):
    def test_picker_recovers_stale_ownership_and_releases_before_loading(self):
        values = {'POVIL.ProfilesBusy': 'true'}
        home = types.SimpleNamespace(getProperty=lambda key: values.get(key, ''),
            setProperty=lambda key, value: values.update({key: value}),
            clearProperty=lambda key: values.pop(key, None))
        class Cards:
            def __init__(self, *_a): pass
            def doModal(self): self.result = ('load', 'Guest')
        loaded = []
        def load(name):
            self.assertNotIn('POVIL.ProfilesBusy', values)
            loaded.append(name)
        gui = types.SimpleNamespace(Window=lambda _: home, getCurrentWindowDialogId=lambda: 9999)
        sdk = types.SimpleNamespace(Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda _: False))
        fn = _load_function(LIBS / 'build_profiles.py', 'show', dict(
            xbmcgui=gui, xbmc=sdk, WIZARD='QA', ProfileCards=Cards, load_profile=load,
            xbmcaddon=types.SimpleNamespace(Addon=lambda _: types.SimpleNamespace(getAddonInfo=lambda _: 'QA'))))
        fn()
        self.assertEqual(loaded, ['Guest'])
        values['POVIL.ProfilesBusy'] = 'true'
        gui.getCurrentWindowDialogId = lambda: 13000
        fn()
        self.assertEqual(loaded, ['Guest'])

    def test_parent_title_search_uses_actual_host_client_and_encoded_query(self):
        from urllib.parse import urlencode, parse_qs, urlparse
        import os
        calls = []
        host = types.ModuleType('indexers.tmdb_api')
        host.get_tmdb = lambda url: calls.append(url) or {'results': [dict(id=15, name='תוצאה'), dict(id='bad')]}
        fn = _load_function(LIBS / 'parental_profiles.py', 'search_titles',
            dict(os=os, urlencode=urlencode, xbmcaddon=types.SimpleNamespace(
                Addon=lambda _id: types.SimpleNamespace(getAddonInfo=lambda _key: '/QA/POV'))))
        original = list(sys.path)
        try:
            with mock.patch.dict(sys.modules, {'indexers.tmdb_api': host}):
                self.assertEqual(fn('tv', 'שם & עוד'), [dict(id=15, name='תוצאה')])
            params = parse_qs(urlparse(calls[0]).query)
            self.assertEqual(params['query'], ['שם & עוד'])
            self.assertEqual(params['include_adult'], ['false'])
        finally:
            sys.path[:] = original

    def test_login_design_preserves_native_loader_and_skin_actions(self):
        import os
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / 'LoginScreen.xml'
            path.write_text('<window><onload>OriginalAction</onload><onload>RunScript(single_profile_login.py)</onload>'
                            '<controls><control id="52"/></controls></window>')
            fn = _load_function(LIBS / 'build_profiles.py', 'install_login_design',
                dict(os=os, ET=ET, WIZARD='QA', xbmcaddon=types.SimpleNamespace(Addon=lambda _:
                     types.SimpleNamespace(getAddonInfo=lambda _: str(ROOT / 'plugin.program.kodipovilwizard')))))
            with mock.patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                    child_profiles=types.SimpleNamespace(adapt_fonts=lambda *_: None))}):
                self.assertTrue(fn(str(path)))
            first = path.read_bytes()
            xml = ET.fromstring(first)
            self.assertEqual([a.text for a in xml.findall('onload')], ['OriginalAction',
                'RunScript(special://home/addons/plugin.program.kodipovilwizard/login_warm.py)'])
            self.assertIsNotNone(xml.find(".//control[@id='52']"))
            self.assertEqual(xml.findtext(".//control[@id='20']/onclick"), 'ActivateWindow(ShutdownMenu)')
            self.assertNotIn('Profiles.LoadProfile', first.decode())
            with mock.patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                    child_profiles=types.SimpleNamespace(adapt_fonts=lambda *_: None))}):
                self.assertFalse(fn(str(path)))
            self.assertEqual(first, path.read_bytes())

    def test_a_picker_the_skin_brings_is_used_as_it_is(self):
        import os
        warm = 'RunScript(special://home/addons/plugin.program.kodipovilwizard/login_warm.py)'
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / 'skin.povil.onyx/xml/LoginScreen.xml'
            own = Path(raw) / 'skin.povil.onyx/resources/login/ProfileLogin.xml'
            path.parent.mkdir(parents=True)
            own.parent.mkdir(parents=True)
            today = '<window><onload>OriginalAction</onload><onload>%s</onload><controls><control id="52"/></controls></window>' % warm
            path.write_text(today)
            own.write_text('<window><onload>%s</onload><controls><control id="52"><font>lv_h1</font></control></controls></window>' % warm)
            adapted = []
            fn = _load_function(LIBS / 'build_profiles.py', 'install_login_design',
                dict(os=os, ET=ET, WIZARD='QA', xbmcaddon=types.SimpleNamespace(Addon=lambda _:
                     types.SimpleNamespace(getAddonInfo=lambda _: str(ROOT / 'plugin.program.kodipovilwizard')))))
            with mock.patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                    child_profiles=types.SimpleNamespace(adapt_fonts=lambda *a: adapted.append(a)))}):
                self.assertTrue(fn(str(path)))
                xml = ET.fromstring(path.read_bytes())
                self.assertEqual(xml.findtext(".//control[@id='52']/font"), 'lv_h1')
                self.assertEqual([a.text for a in xml.findall('onload')], ['OriginalAction', warm])
                self.assertEqual(adapted, [], "its fonts are the skin's own")
                self.assertFalse(fn(str(path)), 'nothing is written twice')
                # an older look of the skin (an empty file), a broken one, one without the list and one that is no window: ours
                for text in ('', '<window><controls>', '<window><controls/></window>', '<includes><control id="52"/></includes>'):
                    path.write_text(today)
                    own.write_text(text)
                    self.assertTrue(fn(str(path)), text)
                    self.assertEqual(ET.fromstring(path.read_bytes()).findtext(".//control[@id='20']/onclick"), 'ActivateWindow(ShutdownMenu)', text)
                self.assertEqual(len(adapted), 4)

    def test_old_login_hook_never_bypasses_selection_or_locks(self):
        fn = _load_function(ROOT / 'plugin.program.kodipovilwizard/single_profile_login.py', 'resume', {})
        self.assertFalse(fn())

    def test_copy_defaults_only_handles_the_two_native_questions(self):
        values = {1:'L20058',9:'L20048',11:'L20064'}
        sdk = types.SimpleNamespace(getInfoLabel=lambda key: values[int(key.split('(')[1].split(')')[0])],
            getLocalizedString=lambda ident: 'L'+str(ident), executebuiltin=mock.Mock())
        gui = types.SimpleNamespace(getCurrentWindowDialogId=lambda:10100)
        fn = _load_function(LIBS / 'build_profiles.py','copy_native_profile_defaults',
            dict(xbmc=sdk, xbmcgui=gui, is_master=lambda:True, kodi_command=kodi_command_for_tests.of(sdk)))
        self.assertTrue(fn()); values[9]='L20071'; self.assertTrue(fn())
        # Existing-settings overwrite, master PIN and unrelated questions are left alone.
        for body in ('L20104','PIN','L20118','L13111'):
            values[9]=body;self.assertFalse(fn())
        values[9]='L20048'; values[11]='Wrong button'; self.assertFalse(fn())
        self.assertEqual(sdk.executebuiltin.call_args_list,
                         [mock.call('SendClick(10100,11)')]*2)

    def test_native_profile_authorization_can_take_longer_than_five_seconds(self):
        for auth_dialog in (10103, 10109, 10110):
            clock={'now':0.0,'opened':False}
            def dialog():
                return auth_dialog if clock['opened'] and clock['now']<8 else 0
            def wait(seconds):
                clock['now']+=seconds
                return False
            sdk=types.SimpleNamespace(
                Monitor=lambda:types.SimpleNamespace(waitForAbort=wait),
                executebuiltin=lambda *args:clock.__setitem__('opened',True),
                getCondVisibility=lambda cond:clock['opened'] and clock['now']>=8)
            fn=_load_function(LIBS/'build_profiles.py','_native_settings',dict(
                time=types.SimpleNamespace(monotonic=lambda:clock['now']),xbmc=sdk,
                xbmcgui=types.SimpleNamespace(getCurrentWindowDialogId=dialog)))
            self.assertTrue(fn())
            self.assertGreaterEqual(clock['now'],8)

    def test_native_profile_authorization_keeps_cancel_abort_and_timeout(self):
        for case in ('cancel','abort','timeout'):
            clock={'now':0.0,'opened':False}
            def dialog():
                return 10109 if clock['opened'] and (case!='cancel' or clock['now']<8) else 0
            def wait(seconds):
                clock['now']+=seconds
                return case=='abort'
            sdk=types.SimpleNamespace(
                Monitor=lambda:types.SimpleNamespace(waitForAbort=wait),
                executebuiltin=lambda *args:clock.__setitem__('opened',True),
                getCondVisibility=lambda cond:False)
            fn=_load_function(LIBS/'build_profiles.py','_native_settings',dict(
                time=types.SimpleNamespace(monotonic=lambda:clock['now']),xbmc=sdk,
                xbmcgui=types.SimpleNamespace(getCurrentWindowDialogId=dialog)))
            self.assertFalse(fn())
            self.assertLess(clock['now'],601)

    def setUp(self):
        place = mock.patch.dict(sys.modules, povil_place_for_tests.modules())
        place.start()
        self.addCleanup(place.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.master = Path(self.tmp.name)
        self.profile = dict(id=1, name='Guest', directory='profiles/Guest', lockmode=0)
        self.target = self.master / self.profile['directory']
        self.target.mkdir(parents=True)
        (self.target / 'guisettings.xml').write_text('<settings><setting id="lookandfeel.skin">skin.estuary</setting></settings>')
        (self.master / 'kodipovil.provisioned').write_text('2.0.9')

    def seed(self):
        return store.seed_profile(str(self.master), self.profile, str(ARCHIVE))

    def test_missing_home_is_seeded_without_master_tokens_or_history(self):
        private = self.master / 'addon_data/plugin.video.pov'
        private.mkdir(parents=True)
        (private / 'settings.xml').write_text('<settings>MASTER_PRIVATE_TOKEN</settings>')
        (private / 'watched.db').write_bytes(b'master watch history')
        self.seed()
        self.assertGreater(len(ET.parse(self.target / 'favourites.xml').getroot()), 5)
        self.assertNotIn('MASTER_PRIVATE_TOKEN', (self.target / 'addon_data/plugin.video.pov/settings.xml').read_text())
        # Only layout and menu records; never account/watch/history DBs.
        self.assertEqual(sorted(p.relative_to(self.target).as_posix() for p in self.target.rglob('*.db')),
                         ['addon_data/plugin.video.pov/navigator.db',
                          'addon_data/script.fentastic.helper/cpath_cache.db'])
        with closing(sqlite3.connect(self.target / 'addon_data/plugin.video.pov/navigator.db')) as conn:
            rows = conn.execute('SELECT list_name,list_type,list_contents FROM navigator').fetchall()
            self.assertEqual(len(rows), 8)
            self.assertEqual({r[1] for r in rows}, {'shortcut_folder'})
            for name in ('FENtastic - סרטים - איזור אישי', 'FENtastic - סדרות - איזור אישי'):
                items = store._shortcut_items(next(r[2] for r in rows if r[0] == name))
                self.assertTrue(any(i.get('action') == 'mdblist_watchlist' for i in items))
            for name in ('סרטים - לפי רשתות', 'סדרות - לפי רשתות'):
                items = store._shortcut_items(next(r[2] for r in rows if r[0] == name))
                self.assertGreater(len(items), 5)
        self.assertEqual(ET.parse(self.target / 'guisettings.xml').findtext('setting'), 'skin.estuary')
        self.assertEqual((self.target / 'kodipovil.provisioned').read_text(), '2.0.9')

    def test_pov_literal_shortcuts_survive_embedded_json_decoder_unload_failure(self):
        expected=[dict(mode='build_movie_list',action='mdblist_watchlist',name='MDBList')]
        with mock.patch.object(store.json,'loads',side_effect=NameError('ValueError is not defined')):
            self.assertEqual(store._shortcut_items(repr(expected)),expected)
            self.assertIsNone(store._shortcut_items('invalid'))
        self.assertEqual(store._shortcut_items('[{"enabled":true}]'),[{'enabled':True}])

    def test_existing_shortcuts_recover_missing_build_folders_without_touching_history(self):
        path = self.target / 'addon_data/plugin.video.pov/navigator.db'
        path.parent.mkdir(parents=True)
        custom = '[{"mode":"custom","action":"custom","name":"Personal choice"}]'
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE navigator (list_name text, list_type text, list_contents text, UNIQUE(list_name,list_type))')
            conn.executemany('INSERT INTO navigator VALUES (?,?,?)', [
                ('My custom folder', 'shortcut_folder', custom),
                ('FENtastic - סרטים - איזור אישי', 'shortcut_folder', '[]'),
                ('History sentinel', 'history', 'PRIVATE_HISTORY')])
        self.seed()
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('SELECT list_contents FROM navigator WHERE list_name=?',
                             ('My custom folder',)).fetchone()[0], custom)
            self.assertEqual(conn.execute('SELECT list_contents FROM navigator WHERE list_name=?',
                             ('FENtastic - סרטים - איזור אישי',)).fetchone()[0], '[]')
            self.assertEqual(conn.execute('SELECT list_contents FROM navigator WHERE list_name=?',
                             ('History sentinel',)).fetchone()[0], 'PRIVATE_HISTORY')
            self.assertIsNotNone(conn.execute('SELECT list_contents FROM navigator WHERE list_name=?',
                                 ('סדרות - לפי רשתות',)).fetchone())
        backup = path.with_name('navigator.before-build-shortcuts-v1.db')
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM navigator').fetchone()[0], 3)

    def test_old_build_personal_folders_receive_mdblist_once_and_keep_later_removal(self):
        path = self.target / 'addon_data/plugin.video.pov/navigator.db'
        path.parent.mkdir(parents=True)
        temporary = self.master / 'defaults.db'
        with zipfile.ZipFile(ARCHIVE) as source:
            temporary.write_bytes(source.read('addon_data/plugin.video.pov/navigator.db'))
        with closing(sqlite3.connect(temporary)) as defaults, closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE navigator (list_name text, list_type text, list_contents text, UNIQUE(list_name,list_type))')
            for name in ('FENtastic - סרטים - איזור אישי', 'FENtastic - סדרות - איזור אישי'):
                items = store._shortcut_items(defaults.execute(
                    'SELECT list_contents FROM navigator WHERE list_name=?', (name,)).fetchone()[0])
                old = [i for i in items if not i.get('action', '').startswith('mdblist_')]
                conn.execute('INSERT INTO navigator VALUES (?,?,?)', (name, 'shortcut_folder', json.dumps(old)))
        self.seed()
        with closing(sqlite3.connect(path)) as conn, conn:
            rows = conn.execute('SELECT list_name,list_contents FROM navigator WHERE list_name LIKE ?',
                                ('FENtastic - % - איזור אישי',)).fetchall()
            self.assertEqual(len(rows), 2)
            for name, contents in rows:
                items = store._shortcut_items(contents)
                self.assertEqual(sum(i.get('action', '').startswith('mdblist_') for i in items), 1)
                conn.execute('UPDATE navigator SET list_contents=? WHERE list_name=?',
                             (json.dumps([i for i in items if not i.get('action', '').startswith('mdblist_')]), name))
            conn.execute('DELETE FROM navigator WHERE list_name=?', ('סדרות - לפי רשתות',))
        self.seed()
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM navigator WHERE list_name=?',
                             ('סדרות - לפי רשתות',)).fetchone()[0], 0)
            self.assertFalse(any(i.get('action', '').startswith('mdblist_') for name, content in conn.execute(
                'SELECT list_name,list_contents FROM navigator WHERE list_name LIKE ?',
                ('FENtastic - % - איזור אישי',)) for i in store._shortcut_items(content)))

    def test_unknown_navigator_schema_is_preserved_and_does_not_certify_repair(self):
        path = self.target / 'addon_data/plugin.video.pov/navigator.db'
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE navigator (private_schema text)')
            conn.execute('INSERT INTO navigator VALUES (?)', ('KEEP',))
        with self.assertRaisesRegex(ValueError, 'Unknown POV navigator schema'):
            self.seed()
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('SELECT * FROM navigator').fetchall(), [('KEEP',)])
        self.assertFalse(path.with_name('povil-shortcuts-defaults-v1.json').exists())

    def test_repeat_repair_preserves_target_preferences_accounts_and_deletions(self):
        (self.target / 'kodipovil.profile_addons_ready').write_text('1')
        (self.target / 'kodipovil.profile_home_ready').write_text('1')
        values = {'favourites.xml': b'<favourites/>',
                  'addon_data/plugin.video.pov/settings.xml': b'<settings>GUEST_TOKEN</settings>',
                  'addon_data/skin.fentastic/settings.xml': b'<settings>GUEST_PREF</settings>'}
        for name, data in values.items():
            dest = self.target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        self.seed()
        self.seed()
        for name, data in values.items():
            self.assertEqual((self.target / name).read_bytes(), data)
        self.assertFalse((self.target / 'kodipovil.profile_gui_defaults.xml').exists())

    def test_old_addon_receipt_without_complete_home_still_queues_the_default_skin(self):
        (self.target / 'kodipovil.profile_addons_ready').write_text('1')
        self.seed()
        queue = ET.parse(self.target / 'kodipovil.profile_gui_defaults.xml')
        self.assertEqual(queue.findtext("setting[@id='lookandfeel.skin']"), 'skin.povil.onyx')
        self.assertFalse((self.target / 'kodipovil.profile_home_ready').exists())

    def test_master_prepares_the_default_skin_before_load_but_keeps_completed_skin(self):
        gui = self.target / 'guisettings.xml'
        gui.write_text('<settings><setting id="lookandfeel.skin" default="true">skin.estuary</setting>'
                       '<setting id="device.preference">KEEP</setting></settings>')
        store.seed_profile(str(self.master), self.profile, str(ARCHIVE), prepare_login=True)
        root = ET.parse(gui)
        self.assertEqual(root.findtext("setting[@id='lookandfeel.skin']"), 'skin.povil.onyx')
        self.assertIsNone(root.find("setting[@id='lookandfeel.skin']").get('default'))
        self.assertEqual(root.findtext("setting[@id='device.preference']"), 'KEEP')
        (self.target / 'kodipovil.profile_home_ready').write_text('1')
        gui.write_text('<settings><setting id="lookandfeel.skin">skin.fentastic</setting></settings>')
        store.seed_profile(str(self.master), self.profile, str(ARCHIVE), prepare_login=True)
        self.assertEqual(ET.parse(gui).findtext("setting[@id='lookandfeel.skin']"), 'skin.fentastic')

    def test_native_copy_settings_and_empty_favourites_still_receive_build_defaults(self):
        (self.target / 'favourites.xml').write_text('<favourites/>')
        wizard = self.target / 'addon_data/plugin.program.kodipovilwizard/settings.xml'
        wizard.parent.mkdir(parents=True)
        wizard.write_text('<settings><setting id="installed">false</setting><setting id="buildname"/></settings>')
        self.seed()
        self.assertTrue((self.target / 'kodipovil.profile_gui_defaults.xml').exists())
        self.assertGreater(len(ET.parse(self.target / 'favourites.xml').getroot()), 5)
        settings = ET.parse(wizard)
        self.assertEqual(settings.findtext("setting[@id='installed']"), 'true')
        self.assertTrue(settings.findtext("setting[@id='buildname']"))

    def test_native_start_fresh_has_no_gui_file_before_first_login(self):
        (self.target / 'guisettings.xml').unlink()
        self.seed()
        values = {s.get('id'): s.text for s in ET.parse(self.target / 'guisettings.xml').getroot().findall('setting')}
        self.assertEqual(values['lookandfeel.skin'], 'skin.povil.onyx')
        self.assertEqual(values['locale.language'], 'resource.language.he_il')
        self.assertEqual(values['locale.subtitlelanguage'], 'Hebrew')
        self.assertTrue((self.target / 'kodipovil.provisioned').exists())
        self.assertTrue((self.target / 'kodipovil.profile_gui_defaults.xml').exists())
        favourites = ET.parse(self.target / 'favourites.xml').getroot()
        self.assertTrue(any('mode=profiles' in (row.text or '') for row in favourites))

    def test_unprovisioned_master_or_corrupt_defaults_cannot_claim_ready(self):
        (self.master / 'kodipovil.provisioned').unlink()
        with self.assertRaises(ValueError):
            self.seed()
        (self.master / 'kodipovil.provisioned').write_text('2.0.9')
        bad = self.master / 'bad.zip'
        bad.write_bytes(b'corrupt archive')
        with self.assertRaises(ValueError):
            store.seed_profile(str(self.master), self.profile, str(bad))
        self.assertFalse((self.target / 'kodipovil.provisioned').exists())

    def test_interruption_can_resume_and_receipt_is_last(self):
        original = store.write_missing
        def interrupted(root, name, content):
            if name == 'kodipovil.provisioned':
                raise OSError('interrupted')
            return original(root, name, content)
        with mock.patch.object(store, 'write_missing', side_effect=interrupted), self.assertRaises(OSError):
            self.seed()
        self.assertFalse((self.target / 'kodipovil.provisioned').exists())
        self.seed()
        self.assertTrue((self.target / 'kodipovil.provisioned').is_file())

    def test_a_small_note_is_written_anew_whole_or_stays_as_it_was(self):
        store.put(str(self.master), 'kodipovil.login_fits', b'off')
        store.put(str(self.master), 'kodipovil.login_fits', b'on')
        self.assertEqual((self.master / 'kodipovil.login_fits').read_bytes(), b'on')
        with mock.patch.object(store.os, 'replace', side_effect=OSError('full')), self.assertRaises(OSError):
            store.put(str(self.master), 'kodipovil.login_fits', b'off')
        self.assertEqual((self.master / 'kodipovil.login_fits').read_bytes(), b'on')
        self.assertEqual([p.name for p in self.master.iterdir() if p.name.startswith('.profile-')], [])
        with self.assertRaises(ValueError):
            store.put(str(self.master), '../outside', b'x')

    def test_master_and_paths_outside_profile_are_protected(self):
        for directory in ('../outside', 'profiles/../../outside', 'special://home/', ''):
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                store.seed_profile(str(self.master), dict(self.profile, directory=directory), str(ARCHIVE))
        self.assertFalse(store.seed_profile(str(self.master), dict(self.profile, id=0), str(ARCHIVE)))
        for name in ('../outside', '/outside', 'addon_data/../outside', 'a//b', 'C:/outside'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                store.write_missing(str(self.target), name, b'unsafe')

    def test_single_profile_repair_preserves_locks_and_multi_profile_chooser(self):
        master = dict(id=0, lockmode=0)
        self.assertTrue(store.lone_unlocked([master]))
        self.assertFalse(store.lone_unlocked([dict(master, lockmode=1)]))
        self.assertFalse(store.lone_unlocked([master, self.profile]))


class PickerKodi:
    """As much of Kodi as "who is watching" needs: the windows, the profiles in its memory and in profiles.xml, the switch.
    Time goes on only while somebody waits. `at`: {second: what happens then}."""
    def __init__(self, folder, profiles=1, shown=False, once=False, note=None, lock=0, file=True):
        self.folder, self.count, self.shown, self.lock = Path(folder), profiles, shown, lock
        self.now, self.window, self.dialog, self.media, self.pressed = 100.0, 'home', 9999, False, 0.0
        self.takes, self.opens_after, self.at, self.did, self.quiet, self.seen = True, 0, {}, [], False, []
        self.coming, self.ends, self.waits = [], 10 ** 9, 0
        if file:
            self.save()
        if once:
            (self.folder / 'kodipovil.login_default_v2').write_text('1')
        if note:
            (self.folder / 'kodipovil.login_fits').write_text(note)
        self.xbmc = types.SimpleNamespace(executebuiltin=self.builtin, getCondVisibility=self.cond, log=lambda *a: None, LOGINFO=1, LOGWARNING=2,
                                          Monitor=lambda: types.SimpleNamespace(waitForAbort=self.wait, abortRequested=lambda: self.now >= self.ends))
        self.gui = types.SimpleNamespace(getCurrentWindowDialogId=lambda: self.dialog)

    def save(self):
        rows = ''.join('<profile><id>%d</id><name>p%d</name><directory>profiles/p%d/</directory><lockmode>%d</lockmode></profile>'
                       % (i, i, i, self.lock if i == 0 else 0) for i in range(self.count))
        (self.folder / 'profiles.xml').write_text('<profiles><useloginscreen>%s</useloginscreen>%s</profiles>' % (self.shown, rows))

    def profiles(self, count):
        self.count = count
        self.save()

    def note(self):
        path = self.folder / 'kodipovil.login_fits'
        return path.read_text() if path.exists() else None

    def wait(self, seconds):
        self.now, self.waits = self.now + seconds, self.waits + 1
        if self.waits > 100000:
            raise AssertionError('it waits for ever')
        while self.coming and self.now >= self.coming[0][1]:        # (one order after the other)
            window = self.coming.pop(0)[0]
            if self.dialog in (0, 9999, 10000):                     # (Kodi refuses to change the window under a dialog)
                self.window = window
        for when in sorted(t for t in self.at if t <= self.now - 100):
            self.at.pop(when)()
        return self.now >= self.ends

    def builtin(self, command, *_):
        self.did.append(command)
        if command.startswith('ActivateWindow('):
            self.coming.append((command[15:-1], max([self.now + self.opens_after] + [when for _, when in self.coming])))
            self.wait(0)
        elif command == 'SendClick(10034,4)' and self.window == '10034' and self.takes:
            self.seen.append(self.quiet)
            self.shown = not self.shown
            self.save()
        elif 'povil.quiet' in command:
            self.quiet = command.startswith('SetProperty(')

    def cond(self, condition):
        if condition == 'System.HasLoginScreen':
            return self.shown
        if condition == 'Integer.IsGreater(System.ProfileCount,1)':
            return self.count > 1
        if condition.startswith('Window.IsActive(home) + '):
            idle = float(condition.split('System.IdleTime(')[1][:-1])
            return self.window == 'home' and not self.media and self.now - 100 - self.pressed >= idle
        return condition == 'Window.IsActive(%s)' % self.window

    def wizard(self, master=True):
        """The Wizard's own functions, all of them real."""
        import ast
        import os
        tree = ast.parse((LIBS / 'build_profiles.py').read_text('utf-8'))
        names = ('_native_settings', '_login_plan', '_login_state', '_turn_login', '_back_home', 'fit_login', 'watch_login')
        nodes = [n for n in tree.body if getattr(n, 'name', '') in names
                 or isinstance(n, ast.Assign) and n.targets[0].id in ('LOGIN_ONCE', 'LOGIN_FITS', 'NO_DIALOG')]
        assert len(nodes) == 10
        scope = dict(os=os, ET=ET, time=types.SimpleNamespace(monotonic=lambda: self.now), xbmc=self.xbmc, xbmcgui=self.gui,
                     profile_store=store, is_master=lambda: master, _master_path=lambda: str(self.folder),
                     kodi_command=kodi_command_for_tests.of(self.xbmc))
        exec(compile(ast.Module(nodes, []), 'build_profiles.py', 'exec'), scope)
        return types.SimpleNamespace(**{name: scope[name] for name in names})


class WhoIsWatching(unittest.TestCase):
    """The picker belongs to two profiles or more. Until 0.5.117 it stood before everybody's home (29 Dec 2026)."""
    CLICK = 'SendClick(10034,4)'

    def kodi(self, **about):
        raw = tempfile.TemporaryDirectory()
        self.addCleanup(raw.cleanup)
        return PickerKodi(raw.name, **about)

    def test_somebody_alone_gets_the_home_at_once(self):
        kodi = self.kodi(profiles=1, shown=True, once=True)
        self.assertIs(kodi.wizard().fit_login(), True)
        self.assertEqual((kodi.shown, kodi.window, kodi.note(), kodi.quiet), (False, 'home', 'off', False))
        self.assertEqual(kodi.seen, [True], 'Onyx shows no settings screen while the switch is turned')
        kodi.did.clear()
        self.assertIs(kodi.wizard().fit_login(), False)
        self.assertEqual(kodi.did, [], 'once and for all')

    def test_what_fits_already_is_only_remembered(self):
        for about, note in ((dict(profiles=1), 'off'), (dict(profiles=1, file=False), 'off'), (dict(profiles=2, shown=True, once=True), 'on'),
                            (dict(profiles=3, shown=True, note='on'), 'on')):
            with self.subTest(about):
                kodi = self.kodi(**about)
                self.assertIs(kodi.wizard().fit_login(), False)
                self.assertEqual((kodi.did, kodi.note()), ([], note))

    def test_the_second_profile_brings_it_and_takes_it_along(self):
        kodi = self.kodi(profiles=1, once=True)
        wizard = kodi.wizard()
        wizard.fit_login()
        with mock.patch.object(store, 'forget_first_picture') as picture:
            kodi.profiles(2)
            self.assertIs(wizard.fit_login(), True)
            self.assertEqual((kodi.shown, kodi.note()), (True, 'on'))
            self.assertEqual(picture.mock_calls, [mock.call(str(kodi.folder))], 'nobody sees a home before the faces')
            kodi.profiles(1)
            self.assertIs(wizard.fit_login(), True)
            self.assertEqual((kodi.shown, kodi.note(), len(picture.mock_calls)), (False, 'off', 1))
            kodi.profiles(2)
            self.assertIs(wizard.fit_login(), True)
            self.assertTrue(kodi.shown)

    def test_a_device_the_build_never_looked_at(self):
        """Two profiles and no picker: made by hand before there was a build here, or in a new installation."""
        with mock.patch.object(store, 'forget_first_picture'):
            kodi = self.kodi(profiles=2)
            self.assertIs(kodi.wizard().fit_login(), True)
            self.assertTrue(kodi.shown)

    def test_somebodys_own_choice_stays(self):
        # two profiles, and the picker was switched off after the build had switched it on: before this version, and with it
        for about in (dict(profiles=2, once=True), dict(profiles=2, note='on'), dict(profiles=2, once=True, note='on')):
            with self.subTest(about):
                kodi = self.kodi(**about)
                self.assertIs(kodi.wizard().fit_login(), False)
                self.assertEqual((kodi.shown, kodi.did, kodi.note()), (False, [], 'on'))
        kodi = self.kodi(profiles=1, shown=True, note='off')        # alone, and switched it on
        self.assertIs(kodi.wizard().fit_login(), False)
        self.assertEqual((kodi.shown, kodi.did, kodi.note()), (True, [], 'off'))

    def test_a_lock_on_the_first_profile_is_left_alone(self):
        """Its code is asked for in the picker; and before Kodi opens the window with the switch."""
        for about in (dict(profiles=1, shown=True), dict(profiles=1), dict(profiles=2), dict(profiles=2, note='off'), dict(profiles=1, shown=True, note='on')):
            with self.subTest(about):
                kodi = self.kodi(lock=1, once=True, **about)
                self.assertIs(kodi.wizard().fit_login(), False)
                self.assertEqual((kodi.shown, kodi.did, kodi.note()), (about.get('shown', False), [], about.get('note')))

    def test_the_build_adds_a_profile_itself(self):
        """That window is open then, whatever lock there is, and stays open; and it is a choice of now, not of long ago."""
        with mock.patch.object(store, 'forget_first_picture'):
            for about in (dict(lock=1), dict(once=True), dict(note='off'), dict()):
                with self.subTest(about):
                    kodi = self.kodi(profiles=2, **about)
                    kodi.window = '10034'
                    self.assertIs(kodi.wizard().fit_login(kodi.xbmc.Monitor(), here=True), True)
                    self.assertEqual((kodi.shown, kodi.window, kodi.note()), (True, '10034', 'on'))
                    self.assertNotIn('ActivateWindow(home)', kodi.did)
                    self.assertNotIn('SetProperty(povil.quiet,1,home)', kodi.did)
            kodi = self.kodi(profiles=2, note='on')                 # switched off by hand, and now a third one
            kodi.window = '10034'
            self.assertIs(kodi.wizard().fit_login(kodi.xbmc.Monitor(), here=True), False)

    def adding(self, kind=0, seed=lambda new: None):
        """The build's own "add a profile", from its first question on. Returns Kodi, what was said and what was done."""
        kodi, said, order = self.kodi(profiles=1, note='off', lock=1), [], []
        (kodi.folder / 'kodipovil.provisioned').write_text('1')
        cond, builtin = kodi.xbmc.getCondVisibility, kodi.xbmc.executebuiltin

        def done(command, *_):
            order.append(command)
            builtin(command)
            if command == 'Action(Select,10034)':
                kodi.dialog = 10140                                 # Kodi's own window for a new profile
                kodi.at[kodi.now - 100 + 30] = lambda: kodi.profiles(2) or setattr(kodi, 'dialog', 9999)
        kodi.xbmc.executebuiltin = done
        kodi.xbmc.getCondVisibility = lambda c: c == 'Control.HasFocus(2)' or cond(c)
        kodi.xbmc.getInfoLabel = lambda label: '2'
        kodi.gui.Dialog = lambda: types.SimpleNamespace(select=lambda *a: kind, ok=lambda *a: said.append(a), yesno=lambda *a: said.append((kodi.window, kodi.shown)) or False)
        wizard = kodi.wizard()
        connections = types.SimpleNamespace(choose=lambda master: [], copy_selected=lambda master, new, chosen: order.append('copied %s' % new['name']))
        marker = kodi.folder / 'profiles/p1/povil.child-profile'
        libs = types.SimpleNamespace(profile_connections=connections, child_profiles=types.SimpleNamespace(preset_native_locks=lambda locks: None),
                                     parental_profiles=types.SimpleNamespace(setup=lambda new: order.append('age of %s' % new['name'])))
        guard = types.SimpleNamespace(CHILD_MARKER=marker.name, policy_for=lambda *a: {'age': 8})
        add = _load_function(LIBS / 'build_profiles.py', 'add_profile', dict(
            _require_master=lambda: True, _master_path=lambda: str(kodi.folder), is_master=lambda: True, profile_store=store,
            os=__import__('os'), time=types.SimpleNamespace(monotonic=lambda: kodi.now), xbmc=kodi.xbmc, xbmcgui=kodi.gui, ET=ET, zipfile=zipfile,
            _native_settings=wizard._native_settings, fit_login=wizard.fit_login, copy_native_profile_defaults=lambda: None,
            _seed=lambda new: order.append('seeded %s%s' % (new['name'], ', a child' * marker.is_file())) or seed(new),
            load_profile=None, profile_age_guard=guard))
        with mock.patch.dict(sys.modules, {'resources.libs': libs}), mock.patch.object(store, 'forget_first_picture'):
            add()
        return kodi, said, order

    def test_a_child_is_a_child_from_the_first_moment(self):
        """A Kodi that closes in the middle leaves a profile that waits for its age, never one without a limit."""
        kodi, said, order = self.adding(kind=1)
        steps = [order.index(step) for step in ('seeded p1, a child', 'copied p1', self.CLICK, 'ActivateWindow(home)', 'age of p1')]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual((said[-1], kodi.note()), (('home', True), 'on'))
        kodi, said, order = self.adding(kind=1, seed=mock.Mock(side_effect=OSError))
        self.assertTrue((kodi.folder / 'profiles/p1/povil.child-profile').is_file(), 'and also when its settings could not be written')
        self.assertNotIn('age of p1', order)

    def test_adding_a_profile_from_its_first_question_to_the_home(self):
        kodi, said, order = self.adding()
        self.assertFalse((kodi.folder / 'profiles/p1/povil.child-profile').exists())
        self.assertEqual(said[-1], ('home', True), 'at home, and from now on Kodi asks who is watching')
        self.assertEqual(kodi.note(), 'on')
        steps = [order.index(step) for step in ('seeded p1', 'copied p1', self.CLICK, 'ActivateWindow(home)')]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(order.count(self.CLICK), 1)

    def test_a_file_nobody_can_read_and_another_profile_change_nothing(self):
        kodi = self.kodi(profiles=1, shown=True)
        self.assertIs(kodi.wizard(master=False).fit_login(), False)
        (kodi.folder / 'profiles.xml').write_text('<profiles><profile>')
        self.assertIsNone(kodi.wizard().fit_login())
        self.assertEqual((kodi.shown, kodi.did, kodi.note()), (True, [], None))
        kodi.ends, kodi.at = 400, {20: kodi.save}                   # and it is read again when it can be read
        kodi.wizard().watch_login()
        self.assertEqual((kodi.shown, kodi.note()), (False, 'off'))

    def test_kodi_does_not_take_it(self):
        kodi = self.kodi(profiles=1, shown=True)
        kodi.takes = False
        self.assertIsNone(kodi.wizard().fit_login())
        self.assertEqual((kodi.window, kodi.note(), kodi.quiet), ('home', None, False))

    def test_the_window_comes_late(self):
        """A box so slow that the window opens after we stopped waiting for it: nobody is left standing in it."""
        kodi = self.kodi(profiles=1, shown=True)
        kodi.opens_after = 7
        self.assertIsNone(kodi.wizard().fit_login())
        kodi.wait(30)
        self.assertEqual((kodi.window, kodi.shown, kodi.quiet), ('home', True, False))

    def test_only_the_service_stops(self):
        """An update of the Wizard in the Kodi 22 app: Kodi goes on, and the window we asked for still comes."""
        for stops in (0.5, 1.95, 2.05, 5.5, 6):
            with self.subTest(stops=stops):
                kodi = self.kodi(profiles=1, shown=True)
                kodi.opens_after, kodi.ends = 2 if stops < 5 else 7, 100 + stops
                kodi.wizard().fit_login()
                self.assertLess(kodi.now, 100 + stops + 0.2, 'it does not hold the update up')
                self.assertIs(kodi.quiet, False)
                kodi.wait(30)
                self.assertEqual(kodi.window, 'home')

    def test_a_skin_that_is_loaded_anew_brings_the_window_back(self):
        kodi = self.kodi(profiles=1, shown=True)
        kodi.at = {0: lambda: None}
        builtin = kodi.xbmc.executebuiltin

        def reload(command, *_):
            builtin(command)
            if command == 'ActivateWindow(home)' and kodi.did.count(command) == 1:
                kodi.window = ''                                    # (no window at all, for a moment)
                kodi.at[kodi.now - 100 + 2] = lambda: setattr(kodi, 'window', '10034')
        kodi.xbmc.executebuiltin = reload
        self.assertIs(kodi.wizard().fit_login(), True)
        self.assertEqual((kodi.window, kodi.shown), ('home', False))
        self.assertLess(kodi.now, 103)

    def test_somebody_goes_elsewhere_meanwhile(self):
        kodi = self.kodi(profiles=1, shown=True)
        builtin = kodi.xbmc.executebuiltin

        def elsewhere(command, *_):
            builtin(command)
            if command == 'ActivateWindow(home)':
                kodi.window = '10025'
        kodi.xbmc.executebuiltin = elsewhere
        self.assertIs(kodi.wizard().fit_login(), True)
        self.assertEqual((kodi.window, kodi.did.count('ActivateWindow(home)')), ('10025', 1), 'and is left there')
        self.assertLess(kodi.now, 106)

    def test_something_happens_while_the_window_opens(self):
        kodi = self.kodi(profiles=1, shown=True)                    # somebody has switched it off in that moment
        kodi.opens_after, kodi.at = 2, {1: lambda: setattr(kodi, 'shown', False)}
        self.assertIs(kodi.wizard().fit_login(), True)
        self.assertEqual((kodi.shown, kodi.note(), kodi.did.count(self.CLICK)), (False, 'off', 0))
        kodi = self.kodi(profiles=1, shown=True)                    # a question stands over it: the press would be its answer
        kodi.opens_after, kodi.at = 2, {2: lambda: setattr(kodi, 'dialog', 10100),
                                        9: lambda: setattr(kodi, 'dialog', 9999) or setattr(kodi, 'opens_after', 0)}
        self.assertIsNone(kodi.wizard().fit_login())
        self.assertEqual((kodi.window, kodi.shown, kodi.did.count(self.CLICK)), ('home', True, 0))

    def test_a_question_opens_over_the_window(self):
        for stands in (20, 3600):                                   # (somebody who went to the kitchen)
            with self.subTest(stands=stands):
                kodi = self.kodi(profiles=1, shown=True)
                builtin = kodi.xbmc.executebuiltin

                def ask(command, *_):
                    builtin(command)
                    if command == self.CLICK:
                        kodi.dialog = 10100
                        kodi.at[kodi.now - 100 + stands] = lambda: setattr(kodi, 'dialog', 9999)
                kodi.xbmc.executebuiltin = ask
                self.assertIs(kodi.wizard().fit_login(), True)
                self.assertEqual((kodi.window, kodi.shown, kodi.quiet), ('home', False, False))
                self.assertLess(kodi.now, 102 + stands, 'home as soon as the question is answered')

    def test_the_watch_waits_for_a_moment_of_rest(self):
        kodi = self.kodi(profiles=1, shown=True, once=True)
        kodi.media, kodi.pressed, kodi.ends = True, 0, 160
        changed = []
        kodi.at = {4: lambda: setattr(kodi, 'media', False) or setattr(kodi, 'dialog', 10101),
                   8: lambda: setattr(kodi, 'dialog', 9999) or setattr(kodi, 'pressed', 8)}
        real = kodi.xbmc.executebuiltin

        def noted(command, *_):
            if command == self.CLICK:
                changed.append(kodi.now - 100)
            real(command)
        kodi.xbmc.executebuiltin = noted
        kodi.wizard().watch_login()
        self.assertEqual(len(changed), 1)
        self.assertTrue(10 <= changed[0] <= 11, changed)
        self.assertFalse(kodi.shown)

    def test_a_home_with_a_trailer_behind_every_poster(self):
        """In Onyx it begins one second after the last key: only that second is quiet, and it has to do."""
        kodi = self.kodi(profiles=1, shown=True)
        kodi.ends = 170

        def step():                                                 # the next poster every four seconds
            kodi.pressed, kodi.media = kodi.now - 100, False
            kodi.at[kodi.now - 100 + 1.7] = lambda: setattr(kodi, 'media', True)
            kodi.at[kodi.now - 100 + 4] = step
        kodi.at = {0: step}
        kodi.wizard().watch_login()
        self.assertEqual((kodi.shown, kodi.note()), (False, 'off'))
        self.assertEqual(kodi.did.count(self.CLICK), 1)

    def test_profiles_that_come_and_go_while_kodi_runs(self):
        """Made or deleted in Kodi's own window, not through the build."""
        kodi = self.kodi(profiles=1)
        kodi.ends, seen = 1000, []
        kodi.at = {200: lambda: kodi.profiles(2), 300: lambda: seen.append(kodi.shown) or kodi.profiles(3), 350: lambda: kodi.profiles(1),
                   400: lambda: seen.append(kodi.shown), 500: lambda: setattr(kodi, 'shown', True), 600: lambda: seen.append(kodi.shown)}
        with mock.patch.object(store, 'forget_first_picture'):
            kodi.wizard().watch_login()
        self.assertEqual(seen, [True, False, True], 'and what is switched on by hand after that stays')
        self.assertEqual(kodi.did.count(self.CLICK), 2)

    def test_the_watch_does_not_nag(self):
        kodi = self.kodi(profiles=1, shown=True)
        kodi.takes, kodi.ends = False, 5000
        kodi.wizard().watch_login()
        self.assertEqual(kodi.did.count(self.CLICK), 3)
        self.assertEqual(kodi.window, 'home')
        kodi = self.kodi(profiles=1, shown=True)                    # what stood in the way for a while is over at the next try
        kodi.takes, kodi.ends, kodi.at = False, 5000, {40: lambda: setattr(kodi, 'takes', True)}
        kodi.wizard().watch_login()
        self.assertEqual((kodi.shown, kodi.note()), (False, 'off'))
        kodi = self.kodi(profiles=2, note='on')                     # somebody's own choice is looked at once
        kodi.ends = 1000
        wizard = kodi.wizard()
        with mock.patch.object(store, 'registered_profiles', side_effect=store.registered_profiles) as looks:
            wizard.watch_login()
        self.assertEqual((looks.call_count, kodi.did), (1, []))
        kodi = self.kodi(profiles=1, shown=True)                    # and nothing at all in another profile
        kodi.ends = 200
        kodi.wizard(master=False).watch_login()
        self.assertEqual((kodi.now, kodi.did), (100.0, []))


class ProfilePermissionTests(unittest.TestCase):
    def test_secondary_add_handler_denies_direct_calls(self):
        dialog = mock.Mock()
        modules = {'xbmc': mock.Mock(), 'xbmcaddon': mock.Mock(),
                   'xbmcgui': types.SimpleNamespace(WindowXMLDialog=object, Dialog=lambda: dialog),
                   'xbmcvfs': mock.Mock(), 'resources': types.ModuleType('resources'),
                   'resources.libs': types.SimpleNamespace(profile_store=store, kodi_command=kodi_command_for_tests.of()),
                   'resources.libs.patches': types.SimpleNamespace(profile_age_guard=mock.Mock(), povil_place=povil_place_for_tests.place())}
        with mock.patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location('build_profiles_permission', LIBS / 'build_profiles.py')
            manager = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(manager)
            with mock.patch.object(manager, 'is_master', return_value=False), mock.patch.object(manager, '_native_settings') as native:
                manager.add_profile()
                native.assert_not_called()
                dialog.ok.assert_called_once()


class FirstLoginTests(unittest.TestCase):
    def load_manager(self, target, addons, enabled):
        calls = []
        kodi = types.SimpleNamespace(Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda _: False),
            executebuiltin=mock.Mock(),
            getCondVisibility=lambda cond: cond[16:-1] in enabled)
        modules = {'xbmc': kodi, 'xbmcaddon': mock.Mock(),
            'xbmcgui': types.SimpleNamespace(WindowXMLDialog=object),
            'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: str(addons if 'addons' in path else target)),
            'resources.libs': types.SimpleNamespace(profile_store=store, kodi_command=kodi_command_for_tests.of()),
            'resources.libs.patches': types.SimpleNamespace(profile_age_guard=mock.Mock(), povil_place=povil_place_for_tests.place())}
        with mock.patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location('profile_login_test', LIBS / 'build_profiles.py')
            manager = importlib.util.module_from_spec(spec); spec.loader.exec_module(manager)
        manager.is_master = lambda: False
        def rpc(method, params):
            if method == 'Addons.GetAddonDetails':
                return {'addon': {'enabled': params['addonid'] in enabled}}
            calls.append(params['addonid'])
            if params['addonid'] != 'service.subtitles.kodipovilai' or not self.fail_required:
                enabled.add(params['addonid'])
            return True
        manager._rpc = rpc
        return manager, calls

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.target = Path(self.tmp.name) / 'profile'; self.target.mkdir()
        self.addons = Path(self.tmp.name) / 'addons'; self.addons.mkdir()
        for ident in ('plugin.program.kodipovilwizard', 'plugin.video.pov', 'skin.povil.onyx',
                      'script.fentastic.helper', 'service.subtitles.kodipovilai',
                      'plugin.program.orderfavourites-hebrew'):
            folder = self.addons / ident; folder.mkdir()
            dep = '<requires><import addon="script.fentastic.helper"/></requires>' if ident == 'skin.povil.onyx' else ''
            (folder / 'addon.xml').write_text('<addon id="{}">{}</addon>'.format(ident, dep))
        self.fail_required = False

    def test_dependency_first_registration_and_receipt_preserves_later_disabled_choices(self):
        enabled = set(); manager, calls = self.load_manager(self.target, self.addons, enabled)
        self.assertTrue(manager.prepare_first_login())
        self.assertLess(calls.index('script.fentastic.helper'), calls.index('skin.povil.onyx'))
        enabled.clear(); calls.clear()
        self.assertTrue(manager.prepare_first_login())
        self.assertEqual(calls, [])

    def test_required_failure_does_not_certify_ready_and_retry_can_recover(self):
        self.fail_required = True
        manager, _ = self.load_manager(self.target, self.addons, set())
        self.assertFalse(manager.prepare_first_login())
        self.assertFalse((self.target / 'kodipovil.profile_addons_ready').exists())
        self.fail_required = False
        self.assertTrue(manager.prepare_first_login())

    def test_somebody_who_leaves_the_new_profile_at_once(self):
        """Kodi 22 stands still for ever when an add-on is switched on in that moment; the next start goes on."""
        manager, calls = self.load_manager(self.target, self.addons, set())
        manager.kodi_command.may_switch = lambda monitor=None: False
        leaving = types.SimpleNamespace(waitForAbort=lambda _: len(calls) or manager.xbmc.executebuiltin.call_count > 1)
        self.assertFalse(manager.prepare_first_login(leaving))
        self.assertEqual(calls, [])
        self.assertFalse((self.target / 'kodipovil.profile_addons_ready').exists())
        manager.kodi_command.may_switch = lambda monitor=None: True
        self.assertTrue(manager.prepare_first_login())

    def test_selected_default_skin_with_actual_fallback_causes_a_real_skin_change(self):
        defaults = self.target / 'defaults.xml'
        defaults.write_text('<settings><setting id="lookandfeel.skin">skin.povil.onyx</setting></settings>')
        selected, actual, changes = ['skin.povil.onyx'], ['skin.estuary'], []
        def rpc(method, params):
            if method == 'Settings.GetSettingValue':
                return {'value': selected[0]}
            value = params['value']; changes.append(value)
            if value != selected[0]:
                actual[0] = value
            selected[0] = value
            return True
        kodi = types.SimpleNamespace(getSkinDir=lambda: actual[0],
            Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=lambda _: False),
            getCondVisibility=lambda _: False)
        fake_threads = types.SimpleNamespace(Event=threading.Event,
            Thread=lambda **_: types.SimpleNamespace(start=lambda: None, join=lambda _: None))
        fn = _load_function(LIBS / 'build_skin.py', 'activate',
            {'xbmc': kodi, 'rpc': rpc, 'threading': fake_threads,
             'SKINS': ['skin.povil.onyx'], 'enable_skin': lambda _: True,
             'confirm_requested_skin': lambda _: False, 'persist_live_settings': lambda: True, 'prepare_skin_confirmation': lambda _: True,
                'xbmcgui': types.SimpleNamespace(Window=lambda _: types.SimpleNamespace(getProperty=lambda _: 'skin.povil.onyx', setProperty=lambda *a:None, clearProperty=lambda *a:None))})
        self.assertTrue(fn('skin.povil.onyx'))
        self.assertEqual(changes, ['skin.estuary', 'skin.povil.onyx'])

    def test_first_login_does_not_start_arbitrary_user_services(self):
        ident = 'service.custom.disabled'
        folder = self.addons / ident; folder.mkdir()
        (folder / 'addon.xml').write_text('<addon id="{}"/>'.format(ident))
        manager, calls = self.load_manager(self.target, self.addons, set())
        self.assertTrue(manager.prepare_first_login())
        self.assertNotIn(ident, calls)

    def test_profile_loader_returns_after_native_message_without_waiting_on_departing_services(self):
        calls = []
        def rpc(method, params=None):
            calls.append((method, params))
            if method == 'Profiles.GetProfiles':
                return dict(profiles=[dict(label='Master'), dict(label='Guest')])
            if method == 'Profiles.GetCurrentProfile':
                return dict(label='Master')
            return 'OK'
        fn = _load_function(LIBS / 'build_profiles.py', 'load_profile',
            dict(_rpc=rpc, is_master=lambda: False, _wait_dialogs=lambda: True,
                 xbmc=types.SimpleNamespace(getCondVisibility=lambda _: False)))
        libs = types.SimpleNamespace(build_skin=types.SimpleNamespace(
            persist_live_settings=lambda: calls.append(('save', None)) or True))
        with mock.patch.dict('sys.modules', {'resources.libs': libs}):
            fn('Guest')
        self.assertEqual(calls[-1], ('Profiles.LoadProfile', dict(profile='Guest', prompt=True)))
        self.assertEqual(calls[-2], ('save', None))
        self.assertEqual(len(calls), 4)


if __name__ == '__main__':
    unittest.main()
