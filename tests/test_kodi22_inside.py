"""The Kodi 22 app that carries the build inside: where an add-on is, the first start, what a live update does to a copy."""
import ast
import importlib.util
import io
import json
import os
import re
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

import kodi_command_for_tests
import povil_place_for_tests

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
LIBS = WIZARD / 'resources/libs'
WIZ, SUBS, POV, ONYX = 'plugin.program.kodipovilwizard', 'service.subtitles.kodipovilai', 'plugin.video.pov', 'skin.povil.onyx'


def load(path, name, modules=None):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules or {}):
        spec.loader.exec_module(module)
    return module


def an_addon(folder, version):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'addon.xml').write_text('<?xml version="1.0"?>\n<addon id="%s" name="x"\n version="%s"><requires><import addon="xbmc.python" version="3.0.0"/>'
                                      '</requires></addon>' % (folder.name, version), encoding='utf-8')


class Disk(unittest.TestCase):
    """home and xbmc in a folder of the test."""
    carried = {WIZ: '0.5.110.1', SUBS: '0.3.132.1', POV: '6.12.14.1', ONYX: '5.0.3.1'}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home, self.app = self.root / 'home', self.root / 'xbmc'
        self.user = self.home / 'userdata'
        (self.home / 'addons').mkdir(parents=True)
        self.user.mkdir()
        (self.app / 'system').mkdir(parents=True)
        for ident, version in self.carried.items():
            an_addon(self.app / 'addons' / ident, version)
        self.mark = {'build': '22.0-povil.7', 'config': '2.0.12', 'notice': 805, 'addons': dict(self.carried),
                     'kodi': {'locale.language': 'resource.language.en_gb', 'subtitles.fontsize': '42', 'lookandfeel.skin': 'skin.estuary',
                              'subtitles.languages': 'English', 'subtitles.tv': ''}, 'switch_on': ['plugin.video.idanplus']}
        (self.app / 'system/povil-inside.json').write_text(json.dumps(self.mark), encoding='utf-8')
        self.place = povil_place_for_tests.place(self.where)

    def where(self, path):
        for special, folder in (('special://home/', self.home), ('special://xbmc/', self.app), ('special://masterprofile/', self.user), ('special://profile/', self.user)):
            if path.startswith(special):
                return str(folder) + '/' + path[len(special):]
        return path


class Places(Disk):
    def test_the_copy_kodi_uses(self):
        icon = 'special://home/addons/%s/icon.png' % WIZ
        self.assertEqual(self.place.special(icon), icon.replace('home', 'xbmc'))              # nothing in the viewer's folder
        an_addon(self.home / 'addons' / WIZ, '0.5.109')                                        # came along from Kodi 21
        self.assertEqual(self.place.special(icon), icon.replace('home', 'xbmc'))
        an_addon(self.home / 'addons' / WIZ, '0.5.110.1')                                      # equal: Kodi takes the viewer's
        self.assertEqual(self.place.special(icon), icon)
        an_addon(self.home / 'addons' / WIZ, '0.5.111')                                        # a live update
        self.assertEqual(self.place.special(icon), icon)
        self.assertEqual(self.place.special('special://home/addons/plugin.video.umbrella/x'), 'special://home/addons/plugin.video.umbrella/x')

    def test_on_kodi_21_every_address_stays(self):
        (self.app / 'system/povil-inside.json').unlink()
        place = povil_place_for_tests.place(self.where)
        for path in ('special://home/addons/%s/icon.png' % WIZ, 'special://home/addons/%s' % POV):
            self.assertEqual(place.special(path), path)
        self.assertEqual(place.under('/a', WIZ), os.path.join('/a', WIZ))
        self.assertEqual(place.settle('special://home/addons/%s/x' % WIZ), 'special://home/addons/%s/x' % WIZ)

    def test_versions_as_kodi_counts_them(self):
        for higher, lower in (('0.5.110.1', '0.5.110'), ('0.5.110', '0.5.109.1'), ('1.2a', '1.2'), ('2.0.0', '2.0.0~alpha3'), ('10.0', '9.9')):
            self.assertTrue(self.place.newer(higher, lower), (higher, lower))
            self.assertFalse(self.place.newer(lower, higher), (higher, lower))
        self.assertFalse(self.place.newer('1.0', '1.0'))

    def test_the_subtitle_addon_finds_the_same_copy(self):
        vfs = types.SimpleNamespace(translatePath=self.where)
        presence = load(ROOT / SUBS / 'resources/lib/addon_presence.py', 'presence_inside', {'xbmcvfs': vfs})
        for version, home in ((None, False), ('6.12.14', False), ('6.12.14.1', True), ('6.12.15', True)):
            if version:
                an_addon(self.home / 'addons' / POV, version)
            for got in (presence.addon_dir(POV), presence.place(self.where, 'special://home/addons/%s/addon.xml' % POV)):
                self.assertEqual(Path(got).is_relative_to(self.home), home, version)
                self.assertEqual(Path(got).is_relative_to(self.home), Path(self.place.addon(POV)).is_relative_to(self.home), version)

    def test_a_hook_of_the_subtitle_addon_runs_in_both_lives(self):
        vfs = types.SimpleNamespace(translatePath=self.where, exists=lambda path: os.path.exists(self.where(path)))
        presence = load(ROOT / SUBS / 'resources/lib/addon_presence.py', 'presence_hook', {'xbmcvfs': vfs})
        told = lambda: Path(eval(presence.own_lib('_v'), {'_v': vfs}))
        self.assertEqual(told(), self.app / 'addons' / SUBS / 'resources/lib')
        an_addon(self.home / 'addons' / SUBS, '0.3.131')                    # left over from Kodi 21: not the one that runs
        self.assertEqual(told(), self.app / 'addons' / SUBS / 'resources/lib')
        (self.home / 'addons' / SUBS / 'povil-live.txt').write_text('x')
        self.assertEqual(told(), self.home / 'addons' / SUBS / 'resources/lib')
        (self.app / 'addons' / SUBS / 'addon.xml').unlink()                 # Kodi 21
        self.assertEqual(presence.own_lib('_v'), "_v.translatePath('special://home/addons/%s/resources/lib')" % SUBS)


class Hooks(Disk):
    def engine(self):
        logging = types.ModuleType('logging_for_engine')
        logging.log = lambda *a, **k: None
        config = types.SimpleNamespace(ADDONS=str(self.home / 'addons'), USERDATA=str(self.user), PLUGIN=str(WIZARD), PLUGIN_DATA=str(self.user), ADDON_ID=WIZ)
        modules = {'xbmc': types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, LOGDEBUG=0, log=lambda *a: None),
                   'xbmcvfs': types.SimpleNamespace(translatePath=self.where), 'xbmcaddon': types.ModuleType('xbmcaddon'), 'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                   'resources.libs.common': types.SimpleNamespace(logging=logging), 'resources.libs.common.config': types.SimpleNamespace(CONFIG=config)}
        return load(LIBS / 'patch_engine.py', 'engine_inside', modules)

    def test_a_hook_asks_which_wizard_runs(self):
        engine = self.engine()
        hook = "_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')"
        vfs = types.SimpleNamespace(translatePath=self.where, exists=lambda path: os.path.exists(self.where(path)))
        def where():
            scope = {'xbmcvfs': vfs}
            exec(engine.app_hook(hook), scope)
            return Path(scope['_p'])
        self.assertTrue(where().is_relative_to(self.app))
        an_addon(self.home / 'addons' / WIZ, '0.5.109')
        self.assertTrue(where().is_relative_to(self.app), 'a Wizard of Kodi 21 lies there and does not run')
        (self.home / 'addons' / WIZ / 'povil-live.txt').write_text('x')
        self.assertTrue(where().is_relative_to(self.home))

    def test_every_hook_of_the_build_is_reached(self):
        """A new way of naming the Wizard's folder in a hook would leave the app without that patch, silently."""
        import runpy
        engine = self.engine()
        config = runpy.run_path(str(LIBS / 'patches/patches_config.py'))
        left, seen = [], []
        for entry in config['PATCH_CONFIG']:
            seen.append(entry['id'])
            for choice in [entry] + list(entry.get('alternatives') or []):
                hook = engine.app_hook(choice.get('hook') or '')
                bare = [line.strip() for line in hook.splitlines() if 'special://home/addons/' + WIZ in line and "if xbmcvfs.exists(" not in line and '.exists(' not in line]
                left += [(entry['id'], line[:120]) for line in bare]
        self.assertGreater(len(seen), 80)
        self.assertEqual(left, [])


class PovInTheApp(Hooks):
    """What the Wizard writes into the POV of an app that is out already, at the app's next start."""
    def hooked(self, ident, body, where=''):
        import runpy
        entry = {e['id']: e for e in runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG']}[ident]
        name = re.match(r'def (\w+)', entry['anchor'])[1]
        scope = {'Addon': lambda id: types.SimpleNamespace(getAddonInfo=lambda what: '/%s/%s/' % (id, what)), 'execute_builtin': self.builtins.append}
        exec(entry['anchor'] + '\n' + ''.join('\t' * (n and 0) + line + '\n' for n, line in enumerate(entry['hook'].rstrip('\n').split('\n'))) + '\t' + body + '\n', scope)
        return scope[name], entry

    def setUp(self):
        super().setUp()
        self.builtins = []

    def test_its_windows_are_where_it_is_itself(self):
        found, entry = self.hooked('pov_windows_place', "return 'vop.oediv.nigulp/snodda/emoh//:laiceps'[::-1]")
        self.assertEqual(found(), '/%s/path/' % POV)
        self.assertTrue(entry['only_inside'], 'on Kodi 21 POV finds them by itself')
        self.assertNotIn('optional', entry, 'a POV that says it otherwise has to be noticed')

    def test_its_own_refresh_leaves_the_stage_alight(self):
        refresh, _ = self.hooked('pov_rows_again', "return execute_builtin('UpdateLibrary(video,special://skin/foo)')")
        asked = []
        modules = {'xbmc': types.SimpleNamespace(), 'xbmcgui': types.SimpleNamespace(Window=lambda number: number), 'xbmcvfs': types.SimpleNamespace(translatePath=self.where),
                   'rows_again': types.SimpleNamespace(ask=lambda xbmc, home: asked.append(home) or 'word')}
        before = list(sys.path)
        self.addCleanup(sys.path.__setitem__, slice(None), before)
        with patch.dict(sys.modules, modules):
            self.assertEqual(refresh(), 'word')
        self.assertEqual((asked, self.builtins), ([10000], []))
        with patch.dict(sys.modules, dict(modules, rows_again=None)):          # (a Wizard that is not there)
            refresh()
        self.assertEqual(self.builtins, ['UpdateLibrary(video,special://skin/foo)'])

    def test_refresh_widgets_in_its_menu_reaches_every_row(self):
        """There somebody asks by hand, and for the rows of other add-ons as well."""
        import runpy
        entry = {e['id']: e for e in runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG']}['pov_rows_by_hand']
        scope = {'ku': types.SimpleNamespace(widget_refresh=lambda: self.fail('only the rows of POV'), execute_builtin=self.builtins.append)}
        exec('def menu(choice):\n\t%s\t%s\n\treturn 1\n' % (entry['hook'], entry['anchor']), scope)
        self.assertEqual((scope['menu']('another'), self.builtins), (1, []))
        scope['menu']('reload_widgets')
        self.assertEqual(self.builtins, ['UpdateLibrary(video,special://skin/foo)'])


for _name in [n for n in dir(Hooks) if n.startswith('test_')]:                  # (its engine, not its tests)
    setattr(PovInTheApp, _name, None)
del _name


class Dressing(Disk):
    def setUp(self):
        super().setUp()
        self.dress = load(LIBS / 'inside_dress.py', 'dress_inside')

    def test_what_kodi_reads_by_itself_points_to_the_right_copy(self):
        skin = self.root / 'work' / ONYX
        skin.mkdir(parents=True)
        text = '<a>special://home/addons/%s/x.png</a><b>special://home/addons/%s/y.png</b><c>special://home/addons/plugin.video.umbrella/i.png</c>' % (WIZ, ONYX)
        (skin / 'Home.xml').write_text(text, encoding='utf-8')
        (skin / 'a.py').write_text(text, encoding='utf-8')
        self.assertEqual(self.dress.addresses(str(skin), ONYX, self.place.settle, False), 1)            # on its way to the viewer's folder
        got = (skin / 'Home.xml').read_text('utf-8')
        self.assertEqual(re.findall('special://(home|xbmc)/', got), ['xbmc', 'home', 'home'])
        self.assertEqual((skin / 'a.py').read_text('utf-8'), text, 'Python asks by itself')
        self.assertEqual(self.dress.addresses(str(skin), ONYX, self.place.settle, True), 1)             # the app's own copy
        self.assertEqual(re.findall('special://(home|xbmc)/', (skin / 'Home.xml').read_text('utf-8')), ['xbmc', 'xbmc', 'home'])

    def test_somebody_elses_addon_finds_its_own_files(self):
        """The owner's phone, 29 Dec 2026: POV writes the folder of its windows backwards. No window of it opened, and no film."""
        folder = self.root / 'work' / POV
        folder.mkdir(parents=True)
        def back(address):
            return "'%s'[::-1]" % address[::-1]
        said = {'windows': back('special://home/addons/' + POV), 'icon': "'special://home/addons/%s/icon.png'" % POV, 'made': "'special://home/addons/%s/a' % ID",
                'another': "'special://home/addons/%s.more/a'" % POV, 'another_back': back('special://home/addons/my.' + POV), 'more_back': back('special://home/addons/%s.more' % POV), 'wizard': "'special://home/addons/%s/a'" % WIZ,
                'wizard_back': back('special://home/addons/' + WIZ), 'packages': "'special://home/addons/packages/'"}
        (folder / 'a.py').write_text('ID = 1\n' + ''.join('%s = %s\n' % one for one in said.items()), encoding='utf-8')
        self.assertEqual(self.dress.own_python(str(folder), POV), 1)
        now = {}
        exec((folder / 'a.py').read_text('utf-8'), now)
        self.assertEqual({name for name in said if now[name].startswith('special://xbmc/')}, {'windows', 'icon', 'made'})
        self.assertEqual(now['windows'], 'special://xbmc/addons/' + POV)
        self.assertTrue(all(now[name].startswith('special://home/') for name in set(said) - {'windows', 'icon', 'made'}))
        self.assertEqual(self.dress.own_python(str(folder), POV), 0)

    def test_the_door_for_programs(self):
        with zipfile.ZipFile(LIBS.parent / 'bootstrap/config.zip') as pack:
            text = pack.read('advancedsettings.xml').decode('utf-8')
        def told(words):
            return [n.text for n in ET.fromstring(words).iter('tcpport')]
        self.assertEqual(told(text), [])
        own = self.dress.door(text, self.dress.OWN_DOOR)
        self.assertEqual((told(own), ET.fromstring(own).findtext('jsonrpc/tcpport')), (['9022'], '9022'), 'CAdvancedSettings::ParseSettingsFile')
        self.assertEqual([n.tag for n in ET.fromstring(own)], [n.tag for n in ET.fromstring(text)] + ['jsonrpc'])
        self.assertEqual(self.dress.door(own, self.dress.OWN_DOOR), own)
        self.assertEqual(told(self.dress.door(own, self.dress.KODIS_DOOR)), ['9090'])
        mine = '<advancedsettings><jsonrpc><compactoutput>true</compactoutput></jsonrpc></advancedsettings>'
        self.assertEqual(self.dress.door(mine, 9022), mine, 'somebody has settled that')
        self.assertEqual([self.dress.door(words, 9022) for words in ('', '<advancedsettings>', '<other/>')], ['', '', ''])

    def test_the_builds_first_settings_are_the_addons_defaults(self):
        folder = self.root / 'work' / POV
        (folder / 'resources').mkdir(parents=True)
        (folder / 'resources/settings.xml').write_text(
            '<settings version="1"><setting id="a" type="string"><level>0</level><default>old</default></setting>'
            '<setting id="b" type="string"><default/></setting><setting id="c" type="boolean"><default>false</default></setting></settings>', encoding='utf-8')
        pack = self.root / 'config.zip'
        with zipfile.ZipFile(pack, 'w') as out:
            out.writestr('addon_data/%s/settings.xml' % POV, '<settings version="2"><setting id="a">x &amp; y</setting><setting id="b">b</setting>'
                                                             '<setting id="c" default="true">true</setting><setting id="gone">1</setting></settings>')
        self.assertEqual(self.dress.first_settings(str(folder), POV, str(pack)), 2)
        import xml.etree.ElementTree as ET
        now = {n.get('id'): n.findtext('default') for n in ET.parse(folder / 'resources/settings.xml').getroot().iter('setting')}
        self.assertEqual(now, {'a': 'x & y', 'b': 'b', 'c': 'false'})
        self.assertEqual(self.dress.first_settings(str(folder), POV, str(pack)), 0)

    def test_pov_starts_with_ready_databases(self):
        folder = self.root / 'work' / POV
        lib = folder / 'resources/lib/modules'
        lib.mkdir(parents=True)
        (lib / 'kodi_utils.py').write_text("databases_path = 'special://profile/addon_data/plugin.video.pov/'\ndef translate_path(path):\n\treturn WHERE(path)\n", encoding='utf-8')
        self.assertEqual(self.dress.ready_databases(str(folder), 'plugin.video.other'), 0)
        self.assertEqual(self.dress.ready_databases(str(folder), POV), 1)
        self.assertEqual(self.dress.ready_databases(str(folder), POV), 0, 'once')
        ready = self.app / 'addons' / POV / 'resources/first'
        ready.mkdir(parents=True)
        for name in ('navigator.db', 'views.db', 'watched.db'):
            (ready / name).write_bytes(b'ready ' + name.encode())
        data = self.user / 'addon_data' / POV
        data.mkdir(parents=True)
        (data / 'watched.db').write_bytes(b'mine')
        code = compile((lib / 'kodi_utils.py').read_text('utf-8'), 'kodi_utils.py', 'exec')
        exec(code, {'WHERE': self.where})
        self.assertEqual({p.name: p.read_bytes() for p in data.iterdir()},
                         {'navigator.db': b'ready navigator.db', 'views.db': b'ready views.db', 'watched.db': b'mine'})
        (data / 'navigator.db').write_bytes(b'changed')
        exec(code, {'WHERE': self.where})
        self.assertEqual((data / 'navigator.db').read_bytes(), b'changed')
        # one that somebody else had laid first was taken for all of them, and the home's first row found no tables
        for name in ('navigator.db', 'watched.db'):
            (data / name).unlink()
        (data / 'views.db').write_bytes(b'somebody else')
        exec(code, {'WHERE': self.where})
        self.assertEqual({p.name: p.read_bytes() for p in data.iterdir()},
                         {'navigator.db': b'ready navigator.db', 'views.db': b'somebody else', 'watched.db': b'ready watched.db'})
        # a Kodi that was ended in the middle left its lock: it is taken away, and the next one goes on
        (data / 'navigator.db').unlink()
        (data / 'first.lock').mkdir()
        os.utime(data / 'first.lock', (1, 1))
        clock = iter(range(10 ** 9, 10 ** 9 + 100))
        with patch('time.time', lambda: next(clock)), patch('time.sleep', lambda seconds: None):
            exec(code, {'WHERE': self.where})
        self.assertFalse((data / 'first.lock').exists())
        exec(code, {'WHERE': self.where})
        self.assertEqual((data / 'navigator.db').read_bytes(), b'ready navigator.db')


class OneStart(Disk):
    def setUp(self):
        super().setUp()
        self.settings, self.builtins, self.rpc, self.live, self.changed = {}, [], [], [], ()
        self.data = self.user / 'addon_data' / WIZ
        self.data.mkdir(parents=True)
        config = types.SimpleNamespace(ADDON_ID=WIZ, USERDATA=str(self.user) + os.sep, ADDONS=str(self.home / 'addons'), BUILDNAME_DEFAULT='Kodi POV IL', BUILDVERSION_DEFAULT='0.1.45',
                                       get_setting=lambda key: self.settings.get(key, ''), set_setting=self.settings.__setitem__)
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, executebuiltin=lambda what, wait=False: self.builtins.append(what), getSkinDir=lambda: ONYX, executeJSONRPC=self.answer,
                                     getInfoLabel=lambda label: self.kodi, Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda seconds: False))
        self.kodi, self.has = '22.0', {}
        libs = types.ModuleType('resources.libs')
        libs.kodi_command = kodi_command_for_tests.of()
        self.said = []
        libs.fresh_install = types.SimpleNamespace(apply_live_settings=lambda root: (self.live.extend((n.get('id'), n.text) for n in root) or len(root), []))
        libs.build_skin = types.SimpleNamespace(activate=lambda skin: self.live.append(('skin', skin)) or True, SKINS=('skin.estuary', 'skin.fentastic', ONYX), ESTUARY='skin.estuary',
                                                persist_live_settings=lambda: self.live.append('saved'))
        libs.own_folder = types.SimpleNamespace(mend=lambda: 0)
        common = types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda text, level=1: self.said.append((level, text))))
        self.modules = {'xbmc': xbmc, 'xbmcvfs': types.SimpleNamespace(translatePath=self.where), 'resources': types.ModuleType('resources'), 'resources.libs': libs,
                        'resources.libs.common': common, 'resources.libs.common.config': types.SimpleNamespace(CONFIG=config),
                        'resources.libs.patches': types.SimpleNamespace(povil_place=self.place),
                        'resources.libs.inside_dress': load(LIBS / 'inside_dress.py', 'inside_dress_first', {}),
                        'resources.libs.live_update': types.SimpleNamespace(ESTUARY='skin.estuary', OURS='22.', PINS={POV: 'x'}, dress=self.dress, PARTS={
                            'skin.fentastic': (('skin.fentastic',), ()), 'skin.estuary': (('skin.estuary',), ())}),
                        'resources.libs.fresh_install': libs.fresh_install, 'resources.libs.build_skin': libs.build_skin}
        libs.live_update, libs.inside_dress = self.modules['resources.libs.live_update'], self.modules['resources.libs.inside_dress']
        self.app_module = load(LIBS / 'inside_app.py', 'inside_app_test', self.modules)
        pack = self.app / 'addons' / WIZ / 'resources/bootstrap'
        pack.mkdir(parents=True)
        (pack / 'config.zip').write_bytes((LIBS.parent / 'bootstrap/config.zip').read_bytes())

    def dress(self, folder, ident):
        Path(folder, 'povil-live.txt').write_text('x')

    def answer(self, text):
        ask = json.loads(text)
        self.rpc.append(ask)
        if ask['method'] == 'Settings.GetSettings':
            return json.dumps({'result': {'settings': [{'id': i, 'default': 'app', 'value': 'mine' if i in self.changed else 'app'}
                                                       for i in ('locale.language', 'subtitles.fontsize', 'subtitles.bordersize', 'lookandfeel.skin')]}})
        ident = ask['params'].get('setting')
        return json.dumps({'result': {'value': self.has[ident]}} if ident in self.has else {'error': {}} if ident else {'result': 'OK'})

    def run_it(self):
        with patch.dict(sys.modules, self.modules):
            got = self.app_module.run()
        self.assertEqual([text for level, text in self.said if level == 3], [])
        return got


class FirstStart(OneStart):
    def test_somebody_new(self):
        self.assertTrue(self.run_it())
        self.assertEqual({k: self.settings[k] for k in ('buildname', 'installed', 'noteid', 'notedismiss', 'config_applied_version')},
                         {'buildname': 'Kodi POV IL', 'installed': 'true', 'noteid': '805', 'notedismiss': 'true', 'config_applied_version': '2.0.12'})
        there = {p.relative_to(self.user).as_posix() for p in self.user.rglob('*') if p.is_file()}
        self.assertTrue({'kodipovil.provisioned', 'kodipovil.inside', 'keymaps/gen.xml', 'sources.xml', 'addon_data/%s/build_mode.json' % SUBS} <= there, there)
        self.assertFalse([n for n in there if n.endswith('/settings.xml') or n in ('guisettings.xml', 'favourites.xml', 'advancedsettings.xml')], 'those are the defaults of the app')
        self.assertIn('Skin.SetBool(PovilNew)', self.builtins)
        self.assertIn('Action(reloadkeymaps)', self.builtins)
        self.assertIn({'addonid': 'plugin.video.idanplus', 'enabled': True}, [a['params'] for a in self.rpc])
        self.settings.clear()
        self.assertTrue(self.run_it())
        self.assertEqual(self.settings, {}, 'only once')

    def test_somebody_who_leaves_at_once(self):
        """Into a new profile and out again: an add-on that is switched on in that moment stops Kodi 22 for ever."""
        answers = iter((False, True))
        self.app_module.kodi_command.may_switch = lambda monitor=None: next(answers)
        self.assertTrue(self.run_it())
        self.assertNotIn('Addons.SetAddonEnabled', [ask['method'] for ask in self.rpc])
        self.assertFalse((self.user / 'kodipovil.inside').exists(), 'the next time it goes on from here')
        self.assertTrue(self.run_it())
        self.assertIn('Addons.SetAddonEnabled', [ask['method'] for ask in self.rpc])
        self.assertTrue((self.user / 'kodipovil.inside').exists())

    def test_an_app_that_was_opened_and_closed_too_early_goes_on(self):
        (self.user / 'kodipovil.modular_install_started').write_text('1')
        (self.user / 'keymaps').mkdir()
        (self.user / 'keymaps/gen.xml').write_text('mine')
        self.run_it()
        self.assertFalse((self.user / 'kodipovil.modular_install_started').exists())
        self.assertEqual((self.user / 'keymaps/gen.xml').read_text(), 'mine')
        self.assertTrue((self.user / 'kodipovil.provisioned').exists())

    def test_whoever_comes_from_kodi_21_keeps_everything(self):
        (self.user / 'kodipovil.provisioned').write_text('1')
        self.settings['buildname'] = 'Kodi POV IL'
        an_addon(self.home / 'addons' / POV, '6.12.14')
        mine = '<favourites><favourite name="שלי" thumb="special://home/addons/%s/icon.png">x</favourite><favourite name="u" thumb="special://home/addons/plugin.video.umbrella/icon.png">y</favourite></favourites>' % POV
        (self.user / 'favourites.xml').write_text(mine, encoding='utf-8')
        second = self.user / 'profiles/kid'
        second.mkdir(parents=True)
        (second / 'favourites.xml').write_text(mine, encoding='utf-8')
        # they had put the language back to English and the letters' size by themselves; Hebrew subtitles are the build's own
        (self.data / 'kodi21_settings.json').write_text(json.dumps({'locale.language': 'resource.language.en_gb', 'subtitles.fontsize': 57, 'subtitles.languages': ['Hebrew'], 'lookandfeel.skin': ONYX}))
        self.run_it()
        self.assertEqual(self.live, [('locale.language', 'resource.language.en_gb')])
        for folder in (self.user, second):
            self.assertEqual((folder / 'favourites.xml').read_text('utf-8'), mine.replace('home/addons/' + POV, 'xbmc/addons/' + POV))
        self.assertEqual(self.settings, {'buildname': 'Kodi POV IL'})
        self.assertNotIn('Skin.SetBool(PovilNew)', self.builtins)

    def test_the_parts_outside_the_app_come_along(self):
        """FENtastic and Estuary stay in the folder of whoever has them: their buttons call the app, and Kodi 22 takes the build's Estuary."""
        (self.user / 'kodipovil.provisioned').write_text('1')
        for ident in ('skin.fentastic', 'skin.estuary', 'plugin.video.mine'):
            an_addon(self.home / 'addons' / ident, '4.0.10')
            (self.home / 'addons' / ident / 'Home.xml').write_text('<onclick>RunScript(special://home/addons/%s/x.py)</onclick><texture>special://home/addons/%s/a.png</texture>' % (WIZ, ident))
        self.run_it()
        for ident in ('skin.fentastic', 'skin.estuary'):
            self.assertEqual((self.home / 'addons' / ident / 'Home.xml').read_text(), '<onclick>RunScript(special://xbmc/addons/%s/x.py)</onclick><texture>special://home/addons/%s/a.png</texture>' % (WIZ, ident))
        self.assertIn('special://home/addons/' + WIZ, (self.home / 'addons/plugin.video.mine/Home.xml').read_text(), "the viewer's own add-on is not ours to change")
        self.assertEqual([self.place.version(str(self.home / 'addons' / i)) for i in ('skin.fentastic', 'skin.estuary')], ['4.0.10', '22.4.0.10'])
        self.assertIn('UpdateLocalAddons', self.builtins)
        self.assertNotIn('ReloadSkin()', self.builtins)

    def test_without_the_old_wizards_list_nothing_is_guessed(self):
        """Kodi 22 writes guisettings.xml anew before we run, and every choice of the build looks like a default there: guessing
        out of it put a whole Hebrew build back to English (seen 27 Dec 2026)."""
        (self.user / 'kodipovil.provisioned').write_text('1')
        (self.user / 'guisettings.xml').write_text('<settings version="2"><setting id="locale.language" default="true">resource.language.he_il</setting></settings>')
        self.run_it()
        self.assertEqual(self.live, [])

    def test_another_skin_stays(self):
        (self.user / 'kodipovil.provisioned').write_text('1')
        (self.data / 'kodi21_settings.json').write_text(json.dumps({'lookandfeel.skin': 'skin.estuary'}))
        self.run_it()
        self.assertEqual([x for x in self.live if x[0] == 'skin'], [('skin', 'skin.estuary')])

    def test_what_was_changed_on_the_last_evening_with_kodi_21_stays(self):
        (self.user / 'kodipovil.provisioned').write_text('1')
        (self.data / 'kodi21_settings.json').write_text(json.dumps({'lookandfeel.skin': 'skin.estuary', 'locale.language': 'resource.language.en_gb'}))
        self.changed = ('lookandfeel.skin', 'locale.language')
        self.run_it()
        self.assertEqual(self.live, [], 'both came through the move by themselves, and are newer than the list')

    def test_the_old_copies_leave_at_the_next_start(self):
        (self.user / 'kodipovil.provisioned').write_text('1')
        an_addon(self.home / 'addons' / POV, '6.12.14')
        an_addon(self.home / 'addons' / WIZ, '0.5.111')                     # a live update: newer than the app's
        an_addon(self.home / 'addons/plugin.video.umbrella', '6.8.04')      # not in the app
        (self.user / 'favourites.xml').write_text('<favourites><favourite name="a" thumb="special://home/addons/%s/icon.png">x</favourite></favourites>' % POV, encoding='utf-8')
        self.run_it()
        self.assertEqual(self.app_module.tidy(), [], 'Kodi still shows the pictures it read when it started')
        next_start = load(LIBS / 'inside_app.py', 'inside_app_next', self.modules)
        with patch.dict(sys.modules, self.modules):
            self.assertEqual(next_start.tidy(), [POV])
        self.assertEqual(sorted(p.name for p in (self.home / 'addons').iterdir() if p.name != 'temp'), sorted([WIZ, 'plugin.video.umbrella']))
        self.assertEqual(list((self.home / 'addons/temp').iterdir()), [])

    def test_a_newer_wizard_from_kodi_21_hears_that_it_is_in_the_app(self):
        """It ran, and POV's hooks looked for its modules in the app's older one: "No module named 'pov_closing'" (a viewer, 1 Jan 2027)."""
        for ident, version in ((WIZ, '0.5.125'), (POV, '6.12.99'), (SUBS, '0.3.1'), ('plugin.video.mine', '9.0.0')):
            an_addon(self.home / 'addons' / ident, version)
        with patch.dict(sys.modules, self.modules):
            self.assertEqual(self.app_module.came_newer(), [WIZ], 'older ones leave, the pinned ones come anew, and the rest is not ours')
            self.assertEqual(self.app_module.came_newer(), [])
            (self.home / 'addons' / WIZ / 'povil-live.txt').unlink()
            from resources.libs import live_update
            with patch.object(live_update, 'dress', lambda folder, ident: [Path(folder, 'povil-live.txt').write_text('x'), 1 // 0]):
                self.assertEqual(self.app_module.came_newer(), [])
            self.assertFalse((self.home / 'addons' / WIZ / 'povil-live.txt').exists(), 'half done is not done')
            self.said[:] = [line for line in self.said if 'ZeroDivisionError' not in line[1]]
            self.app_module.tidy()
        self.assertTrue((self.home / 'addons' / WIZ / 'povil-live.txt').exists())

    def test_on_android_the_app_has_a_door_of_its_own(self):
        """The build of Kodi 21 lives on behind it and has the usual one: "שרת תקשורת מרוחקת: הפעלה נכשלה" greeted the viewer."""
        path = self.app / 'system/advancedsettings.xml'
        with zipfile.ZipFile(LIBS.parent / 'bootstrap/config.zip') as pack:
            first = pack.read('advancedsettings.xml').replace(b'<imageres>9999<', b'<imageres>720<')
        path.write_bytes(first)
        android = [False]
        self.modules['xbmc'].getCondVisibility = lambda what: android[0] and what == 'System.Platform.Android'
        self.has['services.esallinterfaces'] = False
        with patch.dict(sys.modules, self.modules):
            own_lines = self.app_module.own_lines
            self.assertFalse(own_lines())
            self.assertEqual(path.read_bytes(), first, 'on Windows there is one Kodi at a time')
            android[0] = True
            self.assertTrue(own_lines())
            self.assertIn('<tcpport>9022</tcpport>', path.read_text('utf-8'))
            self.assertFalse(own_lines())
            self.has['services.esallinterfaces'] = True                         # a remote control on another device looks for the usual one
            self.assertTrue(own_lines())
            self.assertIn('<tcpport>9090</tcpport>', path.read_text('utf-8'))
            self.assertFalse(own_lines())
            path.write_text('half a fi', encoding='utf-8')
            self.assertFalse(own_lines())
            self.assertEqual(path.read_text('utf-8'), 'half a fi')

    def test_pictures_have_the_usual_size_from_the_next_start_on(self):
        """The build's 9999 = every picture as big as it came. MoranSubs brings it down in the viewer's own file, on every device, and in the
        app it stands in Kodi's: apps 7 to 10 went out with it. A size that somebody chose stays."""
        path = self.app / 'system/advancedsettings.xml'
        with zipfile.ZipFile(LIBS.parent / 'bootstrap/config.zip') as pack:
            first = pack.read('advancedsettings.xml')
        self.assertIn(b'<imageres>9999<', first)
        android = [False]
        self.modules['xbmc'].getCondVisibility = lambda what: android[0] and what == 'System.Platform.Android'
        self.has['services.esallinterfaces'] = False
        for android[0], size, then, door in ((True, b'9999', '720', '9022'), (True, b'1440', '1440', '9022'), (False, b'9999', '720', None), (False, b'1440', '1440', None)):
            path.write_bytes(first.replace(b'<imageres>9999<', b'<imageres>' + size + b'<', 1))
            with patch.dict(sys.modules, self.modules):
                self.assertEqual(self.app_module.own_lines(), android[0] or size == b'9999')
                self.assertFalse(self.app_module.own_lines())
            now = ET.parse(path).getroot()
            self.assertEqual((now.findtext('imageres'), now.findtext('jsonrpc/tcpport')), (then, door))

    def test_whatever_happens_to_the_door_the_old_copies_leave(self):
        (self.user / 'kodipovil.provisioned').write_text('1')
        an_addon(self.home / 'addons' / POV, '6.12.14')
        self.modules['xbmc'].getCondVisibility = lambda what: True              # (Kodi says nothing about the setting, and there is no file)
        with patch.dict(sys.modules, self.modules):
            self.assertEqual(self.app_module.tidy(), [POV])
        self.assertTrue([text for level, text in self.said if level == 2 and "Kodi's advanced settings" in text])

    def test_shortcuts_that_are_still_on_their_way_point_into_the_app(self):
        """Android: they come before Kodi reads them (moving_talk.py), so no picture is missing at the first start and nothing has to wait."""
        coming, mine = self.home / 'moving/new/userdata', '<favourites><favourite name="a" thumb="special://home/addons/%s/icon.png">x</favourite></favourites>' % POV
        for folder in (coming, coming / 'profiles/kid'):
            folder.mkdir(parents=True)
            (folder / 'favourites.xml').write_text(mine, encoding='utf-8')
        (self.user / 'favourites.xml').write_text(mine, encoding='utf-8')
        an_addon(self.home / 'addons' / POV, '6.12.14')
        with patch.dict(sys.modules, self.modules):
            self.assertEqual(self.app_module.settle_kept(str(coming)), 2)
            for folder in (coming, coming / 'profiles/kid'):
                self.assertEqual((folder / 'favourites.xml').read_text('utf-8'), mine.replace('home/addons/' + POV, 'xbmc/addons/' + POV))
                self.assertEqual((folder / 'favourites.xml.kodi21').read_text('utf-8'), mine)
            self.assertEqual((self.user / 'favourites.xml').read_text('utf-8'), mine, 'those are of the app that is on')
            self.assertFalse(self.app_module._settled)

    def test_kodi_21_writes_its_settings_down(self):
        (self.app / 'system/povil-inside.json').unlink()
        self.place._bundle = None
        os.renames(self.app / 'addons' / WIZ, self.home / 'addons' / WIZ)
        self.kodi, self.has = '21.3 (21.3.0)', {'locale.language': 'resource.language.he_il', 'subtitles.fontsize': 57, 'subtitles.languages': ['Hebrew']}
        with patch.dict(sys.modules, self.modules):
            self.assertFalse(self.app_module.run())
            self.assertEqual(self.app_module.remember(), 3)
            self.assertEqual(json.loads((self.data / 'kodi21_settings.json').read_text('utf-8')), self.has)
            self.kodi, self.has = '22.0', {'locale.language': 'x'}
            self.assertEqual(self.app_module.remember(), 0, 'a Kodi 22 without the build inside has other defaults')
        self.assertEqual(self.settings, {})


class GivenBack(OneStart):
    """Kodi 21, after the app of Kodi 22 was open on its folder (own_folder.py; a viewer, 1 Jan 2027)."""
    MINE = '<favourites><favourite name="a" thumb="special://%s/addons/%s/icon.png">x</favourite></favourites>'

    def setUp(self):
        super().setUp()
        engine = load(LIBS / 'patch_engine.py', 'engine_given_back', {
            'xbmc': self.modules['xbmc'], 'xbmcaddon': types.ModuleType('xbmcaddon'), 'xbmcvfs': self.modules['xbmcvfs'], 'resources': self.modules['resources'], 'resources.libs': self.modules['resources.libs'],
            'resources.libs.common': self.modules['resources.libs.common'], 'resources.libs.common.config': self.modules['resources.libs.common.config']})
        engine.PatchEngine = lambda: types.SimpleNamespace(_raw_config=[{'addon_id': POV}])
        self.engine = self.modules['resources.libs'].patch_engine = self.modules['resources.libs.patch_engine'] = engine
        addons = self.home / 'addons'
        for ident, version in ((WIZ, '0.5.126'), (POV, '6.12.16'), ('skin.fentastic', '1.0.37'), ('skin.estuary', '4.0.11'), ('plugin.video.mine', '1.0.0')):
            an_addon(addons / ident, version)
        self.button = '<onclick>RunScript(special://%s/addons/' + WIZ + '/x.py)</onclick><texture>special://xbmc/addons/skin.estuary/a.png</texture>'
        self.hook = "import xbmcvfs\nsys.path.append(xbmcvfs.translatePath('special://home/addons/%s/resources/libs/patches'))\n" % WIZ
        for ident in ('skin.fentastic', 'plugin.video.mine'):
            (addons / ident / 'Home.xml').write_text(self.button % 'xbmc', encoding='utf-8')
        (addons / POV / 'entry.py').write_text(engine.app_hook(self.hook), encoding='utf-8')
        self.assertIn('povil-live.txt', (addons / POV / 'entry.py').read_text('utf-8'))
        (addons / POV / 'povil-live.txt').write_text('x')
        estuary = addons / 'skin.estuary/addon.xml'
        estuary.write_text(estuary.read_text('utf-8').replace('"4.0.11"', '"22.4.0.11"'), encoding='utf-8')
        (self.user / 'favourites.xml').write_text(self.MINE % ('xbmc', POV), encoding='utf-8')
        # this is Kodi 21 now: its own folder carries Kodi's add-ons and nothing of the build's
        (self.app / 'system/povil-inside.json').unlink()
        for ident in self.carried:
            os.renames(self.app / 'addons' / ident, self.root / 'gone' / ident)
        os.renames(self.root / 'gone' / WIZ / 'resources', self.home / 'addons' / WIZ / 'resources')
        an_addon(self.app / 'addons/skin.estuary', '4.0.0')
        self.place._bundle = None
        self.kodi, self.receipt = '21.3', self.user / 'kodipovil.inside'
        self.receipt.write_text('22.0-povil.13')
        self.modules['xbmc'].getSkinDir = lambda: 'skin.estuary'
        self.noted({'locale.language': 'resource.language.en_gb', 'subtitles.fontsize': 57, 'subtitles.languages': ['Hebrew'], 'lookandfeel.skin': ONYX}, -100)

    def noted(self, values, after):
        path, when = self.data / 'kodi21_settings.json', self.receipt.stat().st_mtime + after
        path.write_text(json.dumps(values))
        os.utime(path, (when, when))

    def back(self):
        with patch.dict(sys.modules, self.modules):
            got = self.app_module.give_back()
        self.assertEqual([text for level, text in self.said if level != 1], [])
        return got

    def test_the_texts_and_the_hooks_lead_here_again(self):
        self.assertTrue(self.back())
        addons = self.home / 'addons'
        self.assertEqual((self.user / 'favourites.xml').read_text('utf-8'), self.MINE % ('home', POV))
        self.assertEqual((addons / 'skin.fentastic/Home.xml').read_text('utf-8'), self.button % 'home', "Kodi's own Estuary stays where it is")
        self.assertEqual((addons / 'plugin.video.mine/Home.xml').read_text('utf-8'), self.button % 'xbmc', 'not ours')
        self.assertEqual((addons / POV / 'entry.py').read_text('utf-8'), self.hook)
        self.assertEqual(self.place.version(str(addons / 'skin.estuary')), '4.0.11')
        self.assertFalse((addons / POV / 'povil-live.txt').exists())
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.back(), 'once')

    def test_every_hook_of_the_build_finds_its_way_back(self):
        config = runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG']
        hooks = [one['hook'] for entry in config for one in [entry] + list(entry.get('alternatives') or ()) if one.get('hook')]
        self.assertGreater(len([h for h in hooks if self.engine.app_hook(h) != h]), 20)
        for hook in hooks:
            self.assertEqual(self.engine.home_hook(self.engine.app_hook(hook)), hook)

    def test_the_settings_are_what_they_were(self):
        """The app's defaults are the build's choices, and Kodi 21 had put them all to its own."""
        self.back()
        self.assertEqual(self.live, [('locale.language', 'resource.language.en_gb'), ('subtitles.fontsize', '57'), ('lookandfeel.skin', ONYX), 'saved'])
        self.assertEqual((self.user / 'kodipovil.skin-gone').read_text(), ONYX)

    def test_what_stands_elsewhere_stays(self):
        self.changed = ('locale.language', 'subtitles.fontsize', 'lookandfeel.skin')
        self.back()
        self.assertEqual(self.live, [])

    def test_where_kodi_21_was_open_since_the_builds_own_come(self):
        self.noted({'locale.language': 'resource.language.en_gb', 'lookandfeel.skin': 'skin.estuary'}, 100)
        self.back()
        self.assertIn(('locale.language', 'resource.language.he_il'), self.live)
        self.assertEqual((self.user / 'kodipovil.skin-gone').read_text(), ONYX)
        self.assertFalse([one for one in self.live if one[0].startswith('videoscreen.')], 'nobody guesses at a screen')

    def test_the_skin_comes_back_when_the_home_rests(self):
        self.back()
        self.live.clear()
        brought, rests = [], [False]
        self.modules['xbmc'].getCondVisibility = lambda what: rests[0]
        self.modules['xbmc'].ISO_639_1, self.modules['xbmc'].getLanguage = 0, lambda how: 'en'
        self.modules['resources.libs'].build_skin.rpc = lambda *_: dict(value='resource.language.en_gb')
        updater = types.SimpleNamespace(_manifest={'addons': {ONYX: {'id': ONYX}}}, execute_updates=lambda queue: brought.append(queue))
        with patch.dict(sys.modules, self.modules):
            self.assertFalse(self.app_module.skin_back(updater))
            rests[0] = True
            self.assertFalse(self.app_module.skin_back(updater), 'no network')
            self.assertTrue((self.user / 'kodipovil.skin-gone').exists())
            updater.execute_updates = lambda queue: an_addon(self.home / 'addons' / queue[0]['id'], '5.0.11')
            build_skin, takes = self.modules['resources.libs'].build_skin, [False]
            turn = build_skin.activate
            build_skin.activate = lambda skin: takes[0] and turn(skin)
            self.assertFalse(self.app_module.skin_back(updater), 'Kodi did not take it')
            self.assertTrue((self.user / 'kodipovil.skin-gone').exists(), 'so it is tried at the next start')
            takes[0] = True
            self.assertTrue(self.app_module.skin_back(updater))
            self.assertEqual((brought, self.live), ([[{'id': ONYX}]], [('skin', ONYX)]))
            self.assertFalse(self.app_module.skin_back(updater), 'once')

    def test_the_language_speaks_again_at_once(self):
        """Kodi started without its language and fell back to English; the setting already names the right one, so putting it in changes nothing."""
        hebrew, asked, speaks = 'resource.language.he_il', [], ['en']
        self.modules['resources.libs'].build_skin = self.modules['resources.libs.build_skin'] = types.SimpleNamespace(
            rpc=lambda method, params: dict(value=hebrew) if method.endswith('GetSettingValue') else asked.append(params['value']))
        self.modules['xbmc'].ISO_639_1, self.modules['xbmc'].getLanguage = 0, lambda how: speaks[0]
        self.modules['xbmc'].getCondVisibility = lambda what: True
        updater = types.SimpleNamespace(brought=[hebrew])
        with patch.dict(sys.modules, self.modules):
            self.app_module.skin_back(updater)
            self.assertEqual(asked, [], 'not here yet')
            an_addon(self.home / 'addons' / hebrew, '11.0.82')
            self.app_module.skin_back(types.SimpleNamespace())
            self.app_module.skin_back(types.SimpleNamespace(brought=[POV]))
            self.assertEqual(asked, [], 'a build that lost nothing: the American English of Kodi 21 went to British and back at every start')
            self.app_module.skin_back(updater)
            self.assertEqual(asked, ['resource.language.en_gb', hebrew])
            speaks[0] = 'he'
            self.app_module.skin_back(updater)
            self.assertEqual(len(asked), 2)
            speaks[0], rpc, falls = 'en', self.modules['resources.libs.build_skin'].rpc, [hebrew]

            def once(method, params):
                if params.get('value') in falls:
                    raise RuntimeError(falls.pop())
                return rpc(method, params)
            self.modules['resources.libs.build_skin'].rpc = once
            self.app_module.skin_back(updater)
        self.assertEqual(asked[2:], ['resource.language.en_gb', hebrew], 'nobody is left in English')

    def test_nothing_of_it_in_the_app_itself_or_where_the_app_never_was(self):
        self.receipt.unlink()
        self.assertFalse(self.back())
        self.receipt.write_text('x')
        self.place.inside = lambda: True
        self.assertFalse(self.back())
        self.assertEqual(self.live, [])


class LeavingAProfile(unittest.TestCase):
    """Kodi 22 stands still for ever when an add-on is switched on or off while somebody leaves the profile."""
    def kodi(self, stopped, version='22.0'):
        self.asked, stopped = [], iter(stopped)
        return types.SimpleNamespace(Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: next(stopped)),
                                     getCondVisibility=self.asked.append, getInfoLabel=lambda label: version)

    def test_the_wizard_asks_first(self):
        command = load(LIBS / 'kodi_command.py', 'kodi_command_real')
        for stopped, allowed, asked in (((False, False), True, ['true']),       # answered when nobody is leaving
                                        ((True,), False, []),                   # Kodi waits for us already: no question that waits for Kodi
                                        ((False, True), False, ['true'])):      # somebody left while we waited
            with patch.dict(sys.modules, {'xbmc': self.kodi(stopped)}):
                self.assertEqual((command.may_switch(), self.asked), (allowed, asked), stopped)

    def test_the_subtitle_addon_asks_first(self):
        for stopped, version, leaving in (((False, False), '22.0', False), ((True, True), '22.0-RC2', True), ((False, True), '22.0', True),
                                          ((True, True), '21.3', False), ((True, True), '', False)):
            sent = []
            kodi = self.kodi(stopped, version)
            kodi.executeJSONRPC = lambda text: sent.append(json.loads(text)['params']['enabled']) or '{"result":"OK"}'
            others = {name: types.SimpleNamespace() for name in ('xbmcaddon', 'xbmcvfs', 'xbmcgui')}
            utils = load(ROOT / SUBS / 'resources/lib/kodi_utils.py', 'kodi_utils_leaving', dict(others, xbmc=kodi))
            lib = types.SimpleNamespace(kodi_utils=utils)
            reload = load(ROOT / SUBS / 'resources/lib/pov_reload.py', 'pov_reload_leaving',
                          {'xbmc': kodi, 'resources': types.SimpleNamespace(lib=lib), 'resources.lib': lib})
            self.assertEqual((reload._set_enabled(True), sent), (not leaving, [] if leaving else [True]), (stopped, version))

    def test_nobody_forgets_to_ask(self):
        """What may switch an add-on without the viewer standing in front of our own window."""
        lib = ROOT / SUBS / 'resources/lib'
        for path, places in ((ROOT / SUBS / 'service.py', 2), (lib / 'darksubs_reload.py', 1), (lib / 'addon_autoupdate_repair.py', 1)):
            source = path.read_text('utf-8')
            orders = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)
                      and node.name != '_check_first_run_marker'        # (once, in a package that carries the marker: not the build's)
                      and re.search("Addons.SetAddonEnabled'", ast.get_source_segment(source, node))]
            self.assertEqual(len(orders), places, path.name)
            for node in orders:                 # right before the order itself
                body = ast.get_source_segment(source, node)
                sent = re.search(r"executeJSONRPC\((en|payload)\)|_jsonrpc\('Addons.SetAddonEnabled'", body).start()
                self.assertIn('.leaving_the_profile()', body[:sent], path.name)
        named = {'service.py', 'darksubs_reload.py', 'addon_autoupdate_repair.py', 'pov_reload.py', 'source_settings_reload.py'}
        self.assertEqual({p.name for p in (ROOT / SUBS).rglob('*.py') if 'Addons.SetAddonEnabled' in p.read_text('utf-8')}, named)
        # The Wizard's: these five ask. The others work behind a window of ours that somebody is looking at (a chosen skin, an
        # installation, the maintenance menu) or in the start of Kodi 21, which asks every service to stop before it locks anything.
        named = {'inside_app.py', 'build_profiles.py', 'profile_bootstrap.py', 'live_swap.py', 'made_anew.py'}
        named |= {'build_skin.py', 'db.py', 'headless_installer.py', 'modular_updater.py', 'pov_host_handoff.py', 'youtube_platform.py'}
        self.assertEqual({p.name for p in WIZARD.rglob('*.py') if 'Addons.SetAddonEnabled' in p.read_text('utf-8')}, named)
        for path, question in ((LIBS / 'inside_app.py', 'kodi_command.may_switch('), (LIBS / 'made_anew.py', 'kodi_command.may_switch('),
                               (LIBS / 'build_profiles.py', 'kodi_command.may_switch('),
                               (WIZARD / 'profile_bootstrap.py', 'kodi_command.may_switch('), (WIZARD / 'live_swap.py', "xbmc.getCondVisibility('true')"),
                               (ROOT / SUBS / 'resources/lib/pov_reload.py', 'leaving_the_profile()'),
                               (ROOT / SUBS / 'resources/lib/source_settings_reload.py', 'pov_reload.leaving_the_profile()')):
            before = path.read_text('utf-8').split("Addons.SetAddonEnabled'")
            self.assertEqual(len(before), 2, path.name)
            self.assertIn(question, '\n'.join(before[0].splitlines()[-8:]), path.name)


class Swap(unittest.TestCase):
    """live_swap.py with a Kodi that only counts."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.on, self.steps, self.skin, self.version = {WIZ: True, SUBS: True, POV: True, ONYX: True}, [], ONYX, {}
        self.actor = load(WIZARD / 'live_swap.py', 'live_swap_test')
        self.actor.rpc = self.rpc
        xbmc = types.SimpleNamespace(getSkinDir=lambda: self.skin, executebuiltin=lambda what, wait=False: self.steps.append(what), Monitor=lambda: None, log=lambda *a: None, LOGINFO=1)
        self.busy, self.viewer, self.props = False, 'one', {}
        xbmc.getCondVisibility = lambda what: self.busy
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__, clearProperty=lambda k: self.props.pop(k, None))
        self.modules = {'xbmc': xbmc, 'xbmcgui': types.SimpleNamespace(Window=lambda number: window),
                        'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: self.viewer if 'profile' in path else str(self.root) + '/')}
        self.monitor = types.SimpleNamespace(waitForAbort=lambda seconds: False, asked=False)
        self.fail = {}
        self.loaded = types.SimpleNamespace(windows=lambda: True, load=lambda skin: self.steps.append('load ' + skin))
        self.staged = types.SimpleNamespace(activate_prepared=self.activate)
        self.command = types.SimpleNamespace(finish=lambda what, seconds=60: self.steps.append(what) or True)

    def rpc(self, method, **params):
        ident = params['addonid']
        if method.endswith('SetAddonEnabled'):
            self.on[ident] = params['enabled']
            self.steps.append(('on ' if params['enabled'] else 'off ') + ident)
            return {'result': 'OK'}
        return {'result': {'addon': {'enabled': self.on.get(ident), 'version': self.version.get(ident)}}}

    def activate(self, home, ident, version, sha):
        self.steps.append('swap ' + ident)
        self.version[ident] = version

    def heal(self, plan):
        with patch.dict(sys.modules, self.modules):
            return self.actor.heal(str(plan))

    def swap(self, idents, restart=(), stays=False, asked=False):
        plan = self.root / 'plan.json'
        plan.write_text(json.dumps({'addons': [{'id': i, 'version': '9', 'sha256': 'x'} for i in idents], 'restart': list(restart), 'asked': asked}))
        with patch.dict(sys.modules, self.modules):
            report = self.actor.swap(str(plan), self.monitor, self.staged, self.loaded, self.command)
        self.assertEqual(plan.exists(), stays)
        return report

    def test_the_wizard_stops_last_and_starts_first(self):
        report = self.swap([WIZ, POV, SUBS])
        self.assertEqual(self.steps, ['off ' + POV, 'off ' + SUBS, 'off ' + WIZ, 'swap ' + POV, 'swap ' + SUBS, 'swap ' + WIZ, 'UpdateLocalAddons', 'on ' + WIZ, 'on ' + SUBS, 'on ' + POV])
        self.assertEqual((sorted(report['done']), report['refused']), (sorted([WIZ, POV, SUBS]), {}))

    def test_the_skin_on_the_screen(self):
        self.swap([ONYX])
        self.assertEqual(self.steps, ['swap ' + ONYX, 'UpdateLocalAddons', 'ReloadSkin()'], 'the app\'s own copy is not in the way')
        self.steps.clear()
        (self.root / ONYX).mkdir()
        self.swap([ONYX])
        self.assertEqual(self.steps, ['UnloadSkin()', 'swap ' + ONYX, 'UpdateLocalAddons', 'load ' + ONYX])

    def test_a_title_was_picked_in_the_last_moment(self):
        self.props['povil.play.started'] = repr(time.time() - 1)
        for asked in (False, True):
            self.assertTrue(self.swap([WIZ], asked=asked)['later'])
        self.assertEqual(self.steps, [], 'nothing was stopped')
        self.props.clear()
        self.assertNotIn('later', self.swap([WIZ]))

    def test_the_big_clock_is_nobodys_window(self):
        asked = []
        self.modules['xbmc'].getCondVisibility = lambda what: what not in ('true', 'Window.IsActive(extendedprogressdialog)', 'Control.HasFocus(6199)') and asked.append(what)
        self.swap([POV])
        self.assertEqual(asked[0], 'Player.HasMedia | [System.HasActiveModalDialog + !Control.HasFocus(6199)] | !System.IdleTime(3)')
        self.skin = 'skin.fentastic'
        self.swap([POV])
        self.assertEqual(asked[-1], 'Player.HasMedia | System.HasActiveModalDialog | !System.IdleTime(3)')
        self.swap([POV], asked=True)        # their own finger has just pressed the tile
        self.assertEqual(asked[-1], 'Player.HasMedia | System.HasActiveModalDialog')
        # the number is the clock's alone, and it is what the clock stands on
        windows = [p for p in (ROOT / ONYX).rglob('*.xml') if re.search(rb'(?:id="|<defaultcontrol[^>]*>)6199\b', p.read_bytes())]
        self.assertEqual([p.name for p in windows], ['InfRest.xml'])
        self.assertEqual(ET.parse(windows[0]).getroot().findtext('defaultcontrol'), '6199')

    def test_the_big_clock_is_closed_before_the_skin_goes(self):
        """Its script waits for the window's end, and a skin that is taken away does not bring that end."""
        self.props['inf.rest'] = '1'
        self.modules['xbmc'].getCondVisibility = lambda what: what == 'Control.HasFocus(6199)'
        held, turns = [], []
        def finish(what, seconds=60):
            self.steps.append(what)
            held.append(self.props.get('inf.rest'))
        def wait(seconds):                          # its own script says a moment later that it is over
            turns.append(seconds)
            if len(turns) == 3:
                self.props.pop('inf.rest')
                self.steps.append('it is over')
        self.command.finish, self.monitor.waitForAbort = finish, wait
        (self.root / ONYX).mkdir()
        self.swap([ONYX, POV])
        self.assertEqual(self.steps[:5], ['Action(Back)', 'it is over', 'off ' + POV, 'UnloadSkin()', 'swap ' + POV])
        self.assertEqual((held, self.props['inf.rest']), (['1', 'update'], 'update'), 'it must not come back in the middle')
        self.assertEqual(self.steps[-1], 'load ' + ONYX)
        self.steps.clear(); turns.clear(); self.props['inf.rest'] = '1'
        self.swap([POV])
        self.assertEqual(self.steps[:3], ['Action(Back)', 'it is over', 'off ' + POV], 'a key that closes it while something is stopped is as bad as one that opens')

    def test_an_alarm_that_has_just_let_the_clock_go(self):
        self.swap([POV])
        self.assertEqual(self.props['inf.rest'], 'update')
        self.props['inf.rest'] = '1'
        self.swap([POV])
        self.assertEqual(self.props['inf.rest'], '1', 'its own')

    def test_the_clock_comes_back_a_while_after_the_change(self):
        """Kodi stops one service after the other in its own time, and may not be through yet."""
        plan, said = self.root / 'plan.json', []
        self.props['inf.rest'] = 'update'
        self.actor.swap = lambda *a: {'done': [POV]}
        self.modules['xbmc'].executebuiltin = lambda what, wait=False: said.append((what, 'povil.live.report' in self.props))
        with patch.dict(sys.modules, dict(self.modules, kodi_command=self.command, loaded_skin=self.loaded, staged_addon_install=self.staged)), patch.object(sys, 'path', list(sys.path)):
            self.actor.main(str(plan))
            self.assertEqual(said, [('AlarmClock(povil.clock,ClearProperty(inf.rest,home),00:15,silent)', False)], 'before the report: whoever waits for it holds the clock again')
            self.props['inf.rest'] = '1'
            self.actor.main(str(plan))
        self.assertEqual(len(said), 1, 'a clock that is open has its own mark')

    def test_a_scanner_that_holds_a_file(self):
        self.fail = {POV: [PermissionError('busy'), PermissionError('busy')]}
        def turn(home, ident, version, sha):
            if self.fail[POV]:
                raise self.fail[POV].pop(0)
            self.activate(home, ident, version, sha)
        self.staged.activate_prepared = turn
        self.assertEqual(self.swap([POV])['done'], [POV])

    def test_whatever_happens_everything_runs_again(self):
        def broken(*a):
            raise ValueError('damaged')
        self.staged.activate_prepared = broken
        report = self.swap([POV], restart=[SUBS])
        self.assertEqual(report['done'], [])
        self.assertIn('damaged', report['refused'][POV])
        self.assertTrue(all(self.on.values()), self.on)

    def test_what_a_power_cut_left_switched_off_is_switched_on(self):
        plan = self.root / 'plan.json'
        plan.write_text(json.dumps({'addons': [], 'stopped': [POV, SUBS]}))
        self.on.update({POV: False, SUBS: True})
        self.assertEqual(self.heal(plan), [POV])
        self.assertTrue(self.on[POV])
        self.assertFalse(plan.exists())
        plan.write_text(json.dumps({'addons': [], 'stopped': [POV]}))
        self.on[POV], self.props['povil.live.on'] = False, 'going'
        self.assertEqual(self.heal(plan), [], 'it is going on right now')
        self.assertTrue(plan.exists())

    def test_what_does_not_start_again_is_tried_at_the_next_start(self):
        plan = self.root / 'plan.json'
        plan.write_text(json.dumps({'addons': [], 'stopped': [POV, SUBS]}))
        self.on.update({POV: False, SUBS: False})
        with patch.object(self.actor, 'switch', lambda ident, on: ident == SUBS and self.on.update({SUBS: on}) is None):
            self.assertEqual(self.heal(plan), [SUBS])
            self.assertEqual(json.loads(plan.read_text())['stopped'], [POV])
            for _ in range(8):
                self.heal(plan)
                self.assertTrue(plan.exists())
            self.heal(plan)
        self.assertFalse(plan.exists(), 'ten times, and then it is left alone')

    def test_a_film_that_began_meanwhile(self):
        self.busy = True
        report = self.swap([ONYX, POV])
        self.assertEqual((report['done'], report['later']), ([], True))
        self.assertEqual(self.steps, [])

    def put_in(self, reports, disk=None, ident=POV):
        tree = ast.parse((LIBS / 'live_update.py').read_text('utf-8'))
        moments, self.copies, self.goes = [], [], []
        def started(what):
            self.goes.append(self.net.going)
            self.props['povil.live.report'] = json.dumps(reports.pop(0))
        def the_moment(skin, monitor):
            self.props.pop('povil.live.on', None)
            return moments.append(skin) is None
        self.plans = []
        self.clock, self.net = [], types.SimpleNamespace(going=False)
        swap = types.SimpleNamespace(GOING='povil.live.on', save=disk or (lambda path, plan: self.plans.append(plan)),
                                     hold_the_clock=lambda monitor: self.clock.append('away'), let_the_clock_go=lambda: self.clock.append('free'))
        scope = dict(os=os, json=json, shutil=types.SimpleNamespace(copyfile=lambda a, b: self.copies.append(Path(b).name)), staged=types.SimpleNamespace(__file__='staged.py'), PINS={}, ESTUARY='', OURS='',
                     CONFIG=types.SimpleNamespace(ADDON_ID=WIZ, PLUGIN_DATA=str(self.root)), the_moment=the_moment, plan_path=lambda: 'plan',
                     povil_place=types.SimpleNamespace(addon=lambda *a: '/'.join(a)), xbmcvfs=self.modules['xbmcvfs'], xbmcgui=self.modules['xbmcgui'], closing=self.net,
                     xbmc=types.SimpleNamespace(getSkinDir=lambda: ONYX, executebuiltin=started))
        exec(compile(ast.Module([n for n in tree.body if getattr(n, 'name', '') == 'put_in'], []), 'live_update.py', 'exec'), scope)
        with patch.dict(sys.modules, {'live_swap': swap}):
            return scope['put_in']([{'id': ident, 'version': '1', 'sha256': 'X'}], self.monitor), len(moments)

    def test_the_old_wizard_remembers_that_it_gives_its_place(self):
        """Kodi stops one service after the other. The plan may be gone from the disk before the Wizard hears that it has to stop."""
        self.put_in([{'refused': {}, 'done': [WIZ]}], ident=WIZ)
        self.assertEqual((self.goes, self.net.going), ([True], True))
        self.put_in([{'refused': {'': 'x'}, 'later': True}, {'refused': {WIZ: 'damaged'}, 'done': []}], ident=WIZ)
        self.assertEqual((self.goes, self.net.going), ([True, True], False), 'it stays: when Kodi closes it makes sure again')
        self.put_in([{'refused': {}, 'done': [POV]}])
        self.assertEqual((self.goes, self.net.going), ([False], False))

    def test_an_update_that_met_a_film_waits_for_the_next_quiet_moment(self):
        later, done = {'refused': {'': 'x'}, 'later': True}, {'refused': {}}
        self.assertEqual(self.put_in([later, later, done]), (True, 3))
        self.assertEqual(self.put_in([{'refused': {POV: 'damaged'}}]), (False, 1))
        self.assertIs(self.plans[0]['asked'], False)
        self.assertEqual(self.clock, [], 'the_moment() holds it, and live_swap.py itself lets it go')
        self.monitor.asked = True
        self.put_in([done])
        self.assertIs(self.plans[0]['asked'], True, 'who asked for it is not kept waiting')
        # all that live_swap.py imports is beside it: by then the Wizard itself may be gone
        needs = re.findall(r'(?m)^    import (kodi_command|loaded_skin|staged_addon_install)$', (WIZARD / 'live_swap.py').read_text('utf-8'))
        self.assertEqual(sorted(self.copies), sorted(['live_swap.py', 'staged.py', 'loaded_skin.py', 'kodi_command.py']))
        self.assertEqual(len(needs), 3)

    def test_a_full_disk_leaves_no_mark_that_it_is_going_on(self):
        def full(path, plan):
            raise OSError('no room')
        with self.assertRaises(OSError):
            self.put_in([], full)
        self.assertNotIn('povil.live.on', self.props)
        self.assertEqual(self.clock, ['free'])

    def test_another_viewer_came_in_the_middle(self):
        def turn(*what):
            self.activate(*what)
            self.viewer = 'two'
        self.staged.activate_prepared = turn
        self.swap([POV], stays=True)
        self.assertEqual(self.steps, ['off ' + POV, 'swap ' + POV, 'UpdateLocalAddons'], 'what the other one has switched off is theirs')
        self.assertEqual(json.loads((self.root / 'plan.json').read_text())['stopped'], [POV])

    def test_the_home_screen_puts_it_right_when_the_wizard_is_off(self):
        text = (WIZARD / 'profile_bootstrap.py').read_text('utf-8')
        asked = []
        scope = {'__name__': 'x'}
        plan = self.root / 'live_swap.json'
        modules = dict(self.modules, live_swap=types.SimpleNamespace(heal=asked.append))
        modules['xbmcvfs'] = types.SimpleNamespace(translatePath=lambda path: str(plan) if path.endswith('live_swap.json') else path)
        with patch.dict(sys.modules, modules):
            exec(compile(text, 'profile_bootstrap.py', 'exec'), scope)
            scope['after_a_cut']()
            plan.write_text('{}')
            scope['after_a_cut']()
        self.assertEqual(asked, [str(plan)])
        first = next(n for n in ast.parse(text).body if getattr(n, 'name', '') == 'resume').body[0]
        self.assertEqual(ast.unparse(first), 'after_a_cut()', 'before it returns for a profile that is ready')


class Download(unittest.TestCase):
    """An update that Python cannot bring comes through Kodi's own reader."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.closing, self.installed, self.said, self.reads = Path(tmp.name), False, [], [], []
        self.data = os.urandom(600 * 1024)
        self.entry = {'id': POV, 'version': '2', 'sha256': 'AB', 'size': len(self.data), 'zip': 'https://x/y.zip'}
        self.python = lambda url, dest, entry: Path(dest).write_bytes(self.data)
        test = self

        class File:
            def __init__(self, url):
                self.left = io.BytesIO(test.sent)

            def readBytes(self, size):
                test.reads.append(size)
                return bytearray(self.left.read(size))

            def close(self):
                test.reads.append('closed')
        self.sent = self.data
        tree = ast.parse((LIBS / 'live_update.py').read_text('utf-8'))
        body = [n for n in tree.body if getattr(n, 'name', '') in ('get', 'through_kodi')]
        staged = types.SimpleNamespace(prepared_matches=lambda *a: False, install=lambda package, *a, **k: self.installed.append((Path(package).read_bytes() == self.data, a[1:])))
        self.scope = dict(os=os, staged=staged, dress=None, CONFIG=types.SimpleNamespace(ADDONS='', PLUGIN_DATA=str(self.root)),
                          say=lambda text, level=None: self.said.append(text), xbmcvfs=types.SimpleNamespace(File=File),
                          xbmc=types.SimpleNamespace(LOGWARNING=2, Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: self.closing)))
        exec(compile(ast.Module(body, []), 'live_update.py', 'exec'), self.scope)

    def get(self):
        updater = types.SimpleNamespace(ModularUpdater=types.SimpleNamespace(_download_background_zip=lambda *a: self.python(*a)))
        with patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.modular_updater': updater}):
            try:
                self.scope['get'](self.entry)
            finally:
                self.assertEqual(list((self.root / 'ota-packages').iterdir()), [], 'nothing stays behind')

    def broken(self, *a):
        raise OSError('record layer failure')

    def test_the_usual_way(self):
        self.get()
        self.assertEqual((self.installed, self.reads, self.said), ([(True, (POV, '2', 'ab'))], [], []))

    def test_a_line_python_cannot_use(self):
        self.python = self.broken
        self.get()
        self.assertEqual(self.installed, [(True, (POV, '2', 'ab'))])
        self.assertEqual(self.reads[-1], 'closed')
        self.assertIn('record layer failure', self.said[0])

    def test_half_a_file_is_not_installed(self):
        self.python = self.broken
        for self.sent in (b'', self.data[:-1], self.data + b'x'):
            with self.assertRaises(IOError):
                self.get()
        self.assertEqual(self.installed, [])

    def test_kodi_that_closes_is_not_kept(self):
        self.python, self.closing = self.broken, True
        with self.assertRaises(OSError):
            self.get()
        self.assertEqual((self.reads, self.installed), ([], []), 'closing: not even asked')

    def test_kodi_that_closes_in_the_middle(self):
        """After the first piece: one read, the file closed, and nothing installed."""
        self.python, test = self.broken, self
        first = self.scope['xbmcvfs'].File.readBytes
        def read(source, size):
            test.closing = True
            return first(source, size)
        with patch.object(self.scope['xbmcvfs'].File, 'readBytes', read), self.assertRaises(IOError):
            self.get()
        self.assertEqual((self.reads, self.installed), ([64 * 1024, 'closed'], []))

    def test_a_source_without_an_end(self):
        self.python, piece = self.broken, bytes(64 * 1024)
        self.entry.pop('size')
        class Endless:
            def __init__(self, url): self.count = 0
            def readBytes(self, size):
                self.count += 1
                Endless.most = self.count
                return piece
            def close(self): pass
        self.scope['xbmcvfs'].File = Endless
        with patch.dict(self.scope, open=lambda *a: io.BytesIO()), self.assertRaises(Exception):
            self.scope['through_kodi'](dict(self.entry, size=200 * 1024), 'x')
        self.assertEqual(Endless.most, 4, 'no further than the size the list gives')

    def test_a_list_that_says_something_impossible(self):
        def python(*a):
            raise ValueError('unsupported OTA ZIP URL')
        self.python = python
        with self.assertRaises(ValueError):
            self.get()
        self.assertEqual(self.reads, [], 'and Kodi is not sent there either')


class Screen:
    """Kodi's screen in some state. It answers what it is asked as Kodi does ('+' goes before '|')."""
    TRAILER, FILM = 'http://127.0.0.1:50152/trailer.mpd', 'http://127.0.0.1/film.mkv'

    def __init__(self, **state):
        self.now, self.ran, self.idle, self.home, self.dialog, self.clock, self.busy, self.playing, self.skin = 1000, 1000, 60, True, False, False, False, '', ONYX
        self.bar = False
        self.props, self.said, self.sent, self.waits, self.closes, self.at = {}, [], [], 0, None, {}
        self.__dict__.update(state)
        tree = ast.parse((LIBS / 'live_update.py').read_text('utf-8'))
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__)
        test = self

        class Monitor:
            def waitForAbort(self, seconds):
                test.waits += 1
                test.now, test.ran, test.idle = test.now + seconds, test.ran + seconds, test.idle + seconds
                for do in test.at.pop(test.waits, ()):
                    do()
                return test.closes is not None and test.waits >= test.closes

            def abortRequested(self):
                return test.closes is not None and test.waits >= test.closes
        kodi = types.SimpleNamespace(getCondVisibility=self.asked, getSkinDir=lambda: self.skin, Monitor=Monitor, executebuiltin=self.sent.append,
                                     getGlobalIdleTime=lambda: int(self.idle), Player=lambda: types.SimpleNamespace(getPlayingFile=self.file))
        self.frames = {}
        self.scope = dict(xbmc=kodi, xbmcgui=types.SimpleNamespace(Window=lambda n: window), tell=self.said.append, STARTED=0, sys=types.SimpleNamespace(_current_frames=lambda: self.frames),
                          time=types.SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.ran))
        names = ('SETTLED', 'REST, REST_TRAILER, REST_SKIN', 'AGAIN', 'BACK, AWAY', 'NOW', 'PLAYED')
        body = [n for n in tree.body if getattr(n, 'name', '') in ('trailer', 'quiet', 'fetching', 'the_moment', 'Closing', '_watch', 'estuary_of_the_build') or
                isinstance(n, ast.Assign) and ast.unparse(n.targets[0]).strip('()') in names]
        exec(compile(ast.Module(body, []), 'live_update.py', 'exec'), self.scope)
        self.modules = {'live_swap': load(WIZARD / 'live_swap.py', 'live_swap_moment'), 'xbmc': kodi, 'xbmcgui': self.scope['xbmcgui']}

    def file(self):
        if not self.playing:
            raise RuntimeError('Kodi is not playing any media file')
        return self.playing

    def asked(self, what):
        def one(m):
            return str(bool({'System.HasActiveModalDialog': self.dialog, 'Control.HasFocus': self.clock and m[2] == '6199', 'Player.HasMedia': self.playing,
                             'Window.IsActive': {'home': self.home, 'busydialog': self.busy, 'extendedprogressdialog': self.bar}.get(m[2]), 'System.IdleTime': self.idle >= int(m[2] or 0)
                             if (m[2] or '').isdigit() else None}[m[1]]))
        said = re.sub(r'([A-Z][A-Za-z]*\.[A-Za-z]+)(?:\((\w+)\))?', one, what)
        for theirs, ours in (('!', ' not '), ('+', ' and '), ('|', ' or '), ('[', '('), (']', ')')):
            said = said.replace(theirs, ours)
        return eval(said)

    def quiet(self, skin=False, asked=False):
        with patch.dict(sys.modules, self.modules):
            return bool(self.scope['quiet'](skin, asked))

    def the_moment(self, skin=False, asked=False):
        monitor = self.scope['Closing']()
        monitor.asked = asked
        with patch.dict(sys.modules, self.modules):
            return self.scope['the_moment'](skin, monitor)

    def behind_the_home(self):
        self.playing = self.props['povil.tr.file'] = self.TRAILER
        return self

    def silent(self):
        self.playing = ''
        self.props.pop('povil.tr.file', None)


class Moment(unittest.TestCase):
    """When an update goes in: nobody notices, or they asked for it."""
    def test_the_home_rests(self):
        for skin, rest in ((False, 8), (True, 15)):
            self.assertTrue(Screen(idle=rest).quiet(skin))
            self.assertFalse(Screen(idle=rest - 1).quiet(skin), 'somebody has just pressed a key')
        self.assertFalse(Screen(home=False).quiet())
        self.assertFalse(Screen(ran=20).quiet(), 'the first moments belong to the start')
        self.assertTrue(Screen(ran=21).quiet(), 'a phone is put away after a minute or two: an update must have had its moment by then')
        self.assertTrue(Screen(now=-86400).quiet(), 'a streamer whose clock was set back a day')
        self.assertFalse(Screen(busy=True).quiet())

    def test_a_title_was_picked_and_looks_for_its_sources(self):
        """On a slow box 5 to 11 seconds pass between the press and POV's window, and nothing on the screen says so."""
        for skin in (False, True):
            picked = Screen(idle=30, props={'povil.play.started': repr(time.time() - 9)})
            self.assertFalse(picked.quiet(skin))
            self.assertFalse(picked.quiet(skin, True), 'also when they asked for the update: the film was picked later')
            self.assertFalse(Screen(idle=30, props={'povil.play.started': repr(time.time() - 9)}).behind_the_home().quiet(skin))
            self.assertTrue(Screen(idle=30, props={'povil.play.started': repr(time.time() - 61)}).quiet(skin), 'a mark that nobody took away')
            self.assertTrue(Screen(idle=30, props={'povil.play.started': 'x'}).quiet(skin))
            self.assertFalse(Screen(idle=30, bar=True).quiet(skin), "POV's search in the corner")
            self.assertTrue(Screen(idle=30, bar=True).quiet(skin, True))

    def test_a_window_is_open(self):
        self.assertFalse(Screen(dialog=True).quiet(True))
        self.assertTrue(Screen(dialog=True, clock=True).quiet(True), "Onyx's big clock is nobody's window")
        self.assertFalse(Screen(dialog=True, clock=True, skin='skin.fentastic').quiet(True))
        for prop in ('living.hello', 'POVIL.ProfilesBusy', 'POVIL.RequestedSkin'):
            self.assertFalse(Screen(props={prop: '1'}).quiet(), prop)

    def test_the_trailer_behind_the_home_is_no_film(self):
        """29 Dec 2026, the owner's phone: "it does not seem to update". A trailer played whenever the home rested."""
        for skin, rest in ((False, 10), (True, 15)):
            self.assertTrue(Screen(idle=rest).behind_the_home().quiet(skin))
            self.assertFalse(Screen(idle=rest - 1).behind_the_home().quiet(skin), 'they are still looking around')
        self.assertFalse(Screen(home=False).behind_the_home().quiet(), 'another window stands over it')
        self.assertFalse(Screen(home=False).behind_the_home().quiet(True, True), 'also when they asked: it is about to end')
        self.assertFalse(Screen(idle=9999, playing=Screen.FILM).quiet())
        self.assertFalse(Screen(idle=9999, playing=Screen.FILM, props={'povil.tr.file': Screen.TRAILER}).quiet(), 'a film, and the word of an earlier trailer')
        gone = Screen(props={'povil.tr.file': Screen.TRAILER})
        gone.asked = lambda what: True if what == 'Player.HasMedia' else Screen.asked(gone, what)
        gone.scope['xbmc'].getCondVisibility = gone.asked
        self.assertFalse(gone.quiet(), 'it ended while we asked')

    def test_whoever_asks_has_it_at_once_but_never_in_a_film(self):
        for state in (dict(idle=0), dict(ran=1), dict(home=False), dict(props={'living.hello': '1'})):
            self.assertTrue(Screen(**state).quiet(True, True), state)
        self.assertTrue(Screen(idle=0).behind_the_home().quiet(True, True))
        for state in (dict(playing=Screen.FILM), dict(dialog=True), dict(busy=True), dict(props={'POVIL.ProfilesBusy': '1'})):
            self.assertFalse(Screen(**state).quiet(True, True), state)

    def test_the_trailer_is_stopped_first(self):
        kodi = Screen().behind_the_home()
        kodi.at = {3: [kodi.silent]}                    # (the trailers' desk needs a moment)
        self.assertTrue(kodi.the_moment())
        self.assertEqual((kodi.said, kodi.playing), (['נכנס עדכון קטן. עוד רגע ממשיכים.'], ''))

    def test_it_is_asked_to_stop_in_the_trailers_own_words(self):
        kodi, sent = Screen().behind_the_home(), []
        kodi.scope['xbmc'].executebuiltin = lambda what: (sent.append(what), kodi.silent())
        self.assertTrue(kodi.the_moment(True))
        self.assertEqual([what for what in sent if 'Alarm' not in what], ['NotifyAll(povil.trailer,stop)'])
        source = (LIBS / 'trailers.py').read_text('utf-8')
        self.assertIn("SENDER = 'povil.trailer'", source)
        self.assertIn("FILE = 'povil.tr.file'", source)
        self.assertRegex(source, r"elif what == 'stop':\s+desk\.stop\(\)")

    def test_the_clock_does_not_open_while_an_update_goes_in(self):
        """When the trailer ends and nobody has touched the remote for 90 s Onyx's clock comes. A window of Python that opens while an add-on is being stopped: nothing moves any more."""
        kodi, seen = Screen(idle=100).behind_the_home(), []
        kodi.scope['xbmc'].executebuiltin = lambda what: (seen.append((what, kodi.props.get('inf.rest'))), kodi.silent())
        self.assertTrue(kodi.the_moment())
        self.assertEqual(([one for one in seen if 'Alarm' not in one[0]], kodi.props['inf.rest']), ([('NotifyAll(povil.trailer,stop)', 'update')], 'update'), 'away before the trailer ends, and until live_swap.py is done')
        text = (WIZARD.parent / ONYX / 'scripts/inf62.py').read_text('utf-8')
        self.assertRegex(text, r"def rest\(only=''\):\s+if u\.p\('inf\.rest'\):\s+return")
        self.assertRegex((WIZARD.parent / ONYX / 'scripts/deep62.py').read_text('utf-8'), r"getGlobalIdleTime\(\) < int\(home\.getProperty\('inf\.restafter'\) or 90\) or home\.getProperty\('inf\.rest'\)")

    def hold(self, kodi):
        swap = kodi.modules['live_swap']
        with patch.dict(sys.modules, kodi.modules):
            swap.hold_the_clock(kodi.scope['Closing']())
            waits = kodi.waits
            swap.let_the_clock_go()
        self.assertEqual(kodi.sent.pop(0), 'CancelAlarm(povil.clock,silent)', 'the one of an update a moment ago')
        return waits, kodi.props.get('inf.rest'), kodi.sent

    def test_a_clock_that_is_just_opening(self):
        self.assertEqual(self.hold(Screen(idle=20)), (0, 'update', ['CancelAlarm(povil.clock,silent)', 'ClearProperty(inf.rest,home)']), 'it is not due yet: nobody waits')
        self.assertEqual(self.hold(Screen(idle=100))[0], 24, 'one that began a moment ago would say so within 6 seconds')
        kodi = Screen(idle=100)
        kodi.at = {2: [lambda: kodi.props.__setitem__('inf.rest', '1')], 7: [lambda: setattr(kodi, 'clock', True)]}
        self.assertEqual(self.hold(kodi), (7, '1', ['CancelAlarm(povil.clock,silent)']), 'it stands there now: in nobody\'s way, and its mark is its own')
        kodi = Screen(idle=100, props={'inf.rest': '1'})
        kodi.at = {3: [lambda: kodi.props.pop('inf.rest')]}
        self.assertEqual(self.hold(kodi)[1:], ('update', ['CancelAlarm(povil.clock,silent)', 'ClearProperty(inf.rest,home)']), 'closed again')
        kodi = Screen(idle=100, props={'inf.rest': '1'}, clock=True)
        self.assertEqual(self.hold(kodi), (0, '1', ['CancelAlarm(povil.clock,silent)']))
        self.assertEqual(self.hold(Screen(idle=100, props={'inf.rest': 'update'}))[0], 0, 'put_in() asks a second time')
        self.assertLessEqual(self.hold(Screen(idle=100, props={'inf.rest': '1'}))[0], 40, 'a mark that was left: not for ever')

    def test_a_trailer_that_will_not_stop_is_not_talked_over(self):
        kodi = Screen(closes=60).behind_the_home()
        self.assertFalse(kodi.the_moment())
        self.assertIn('ClearProperty(inf.rest,home)', kodi.sent)
        self.assertEqual(len(kodi.said), 1, 'told once in a minute')

    def test_it_is_not_said_again_when_the_script_sends_it_back(self):
        """live_swap.py asks once more, and an update that has to wait for the next quiet moment comes here a second time."""
        kodi = Screen()
        monitor = kodi.scope['Closing']()
        with patch.dict(sys.modules, kodi.modules):
            for _ in range(2):
                self.assertTrue(kodi.scope['the_moment'](True, monitor))
        self.assertEqual(len(kodi.said), 1)
        kodi.now -= 86400                               # (the clock was set back)
        with patch.dict(sys.modules, kodi.modules):
            kodi.scope['the_moment'](True, monitor)
        self.assertEqual(len(kodi.said), 2)

    def test_nothing_plays(self):
        self.assertTrue(Screen().the_moment())
        kodi = Screen()
        self.assertTrue(kodi.the_moment(True))
        self.assertEqual((len(kodi.said), kodi.sent), (1, ['CancelAlarm(povil.clock,silent)']), 'the whole screen is drawn again: that is said')

    def test_kodi_closes_while_the_clock_is_waited_for(self):
        kodi = Screen(idle=100, closes=3)
        self.assertFalse(kodi.the_moment(), 'the update goes in on the way out')

    def test_a_film_has_just_ended(self):
        """Some seconds later Onyx asks how it was, and opens a window of Python by itself (living60.py)."""
        kodi = Screen(idle=5000, playing=Screen.FILM, home=False)
        self.assertFalse(kodi.quiet())
        kodi.playing, kodi.home = '', True
        self.assertFalse(kodi.quiet())
        self.assertTrue(kodi.quiet(asked=True))
        kodi.ran += 21
        self.assertTrue(kodi.quiet())
        kodi.behind_the_home()
        self.assertTrue(kodi.quiet(), 'the trailer behind the home is no film')

    def test_an_answer_of_the_network_is_waited_for_a_while(self):
        """Kodi cannot stop a thread that waits for one: the words of a trailer (the test Android, 1 Jan 2027: five seconds)."""
        frame = lambda path, back=None: types.SimpleNamespace(f_code=types.SimpleNamespace(co_filename=path), f_back=back)
        for path in ('special://xbmc/python3.14/http/client.py', r'D:\Kodi\system\python\Lib\http\client.py'):
            kodi = Screen()
            kodi.frames = {1: frame('socket.py', frame(path, frame('trailer_subs.py')))}
            kodi.at = {7: [lambda kodi=kodi: kodi.frames.clear()]}
            self.assertTrue(kodi.the_moment())
            self.assertEqual(kodi.waits, 7)
            kodi = Screen(idle=20)
            kodi.frames = {1: frame(path)}
            self.assertTrue(kodi.the_moment())
            self.assertEqual(kodi.waits, 20, 'not for ever')
            kodi = Screen(idle=0, dialog=True)          # they are busy for a while first: that does not count
            kodi.frames = {1: frame(path)}
            kodi.at = {30: [lambda kodi=kodi: setattr(kodi, 'dialog', False)], 35: [lambda kodi=kodi: kodi.frames.clear()]}
            self.assertTrue(kodi.the_moment())
            self.assertEqual(kodi.waits, 35)
            kodi = Screen()
            kodi.frames = {1: frame(path)}
            self.assertTrue(kodi.the_moment(asked=True))
            self.assertEqual(kodi.waits, 0, 'they pressed the tile')
        kodi = Screen()
        kodi.frames = {1: frame('threading.py', frame('socketserver.py'))}
        self.assertTrue(kodi.the_moment())
        self.assertEqual(kodi.waits, 0)

    def test_a_list_that_is_asked_for_ahead_is_brought_to_its_end(self):
        kodi = Screen()
        for mark, quiet in (('%r\x1fx' % (time.time() + 29), False), ('%r\x1fx' % (time.time() - 1), True), ('%r' % (time.time() + 9999), True), ('x', True)):
            kodi.props['povil.prebuild'] = mark
            self.assertEqual((kodi.quiet(), kodi.quiet(asked=True)), (quiet, quiet), mark)
        self.assertIn("PREBUILD_PROPERTY = 'povil.prebuild'", (LIBS / 'patches/pov_list_snapshot.py').read_text('utf-8'))

    def test_somebody_begins_a_film_in_the_last_moment(self):
        for when in (1, 2):                             # (while it is said, and while the trailer ends)
            kodi = Screen(closes=9).behind_the_home()
            def film():
                kodi.silent()
                kodi.playing, kodi.home, kodi.idle = Screen.FILM, False, 0
            kodi.at = {when: [film]}
            self.assertFalse(kodi.the_moment(), when)
            self.assertEqual(len([what for what in kodi.sent if 'trailer' in what]), when - 1, 'nothing is said to the trailers once a film plays')

    def test_somebody_presses_a_key_while_the_trailer_ends(self):
        kodi = Screen().behind_the_home()
        def key():
            kodi.silent()
            kodi.idle = 0
        kodi.at = {2: [key]}
        self.assertTrue(kodi.the_moment())
        self.assertGreaterEqual(kodi.idle, 5, 'then the home has to rest again')

    def test_kodi_closes_meanwhile(self):
        for closes in (1, 2):
            self.assertFalse(Screen(closes=closes).behind_the_home().the_moment(True))
        self.assertFalse(Screen(closes=1, idle=0).the_moment())


class LooksAgain(unittest.TestCase):
    """A Kodi that stays open: six hours, or sooner when somebody comes back to it."""
    estuary = True

    def rest(self, kodi, seconds=6 * 3600):
        self.assertFalse(kodi.scope['Closing']().rest(seconds))
        return kodi.now - 1000

    def test_nobody_comes(self):
        self.assertEqual(self.rest(Screen()), 6 * 3600)
        self.assertEqual(self.rest(Screen(), 15), 15)

    def test_somebody_comes_back(self):
        def key(kodi):
            kodi.idle = 0
        kodi = Screen()
        kodi.at = {1500: [lambda: key(kodi)]}           # (after 50 minutes)
        self.assertEqual(self.rest(kodi), 3000)
        kodi = Screen()
        kodi.at = {600: [lambda: key(kodi)]}            # (after 20 minutes: it has looked a moment ago)
        self.assertEqual(self.rest(kodi), 6 * 3600)
        kodi = Screen()
        kodi.at = {n: [lambda: key(kodi)] for n in range(1, 10801, 200)}      # (somebody is there all the time)
        self.assertEqual(self.rest(kodi), 6 * 3600)

    def test_a_phone_that_put_kodi_to_sleep(self):
        kodi = Screen(idle=0)
        def sleeps():
            kodi.now, kodi.idle = kodi.now + 7200, 0    # (and the finger that opened it came first)
        kodi.at = {20: [sleeps]}
        self.assertEqual(self.rest(kodi), 7240)

    def test_a_clock_that_is_set_back(self):
        kodi = Screen()
        def set_back():
            kodi.now -= 86400
        kodi.at = {100: [set_back]}
        self.rest(kodi)
        self.assertAlmostEqual(kodi.ran - 1000, 6 * 3600, delta=5, msg='the pause does not grow by a day')

    def looks(self, kodi, *answers):
        """When the build's list is looked at, from Kodi's start on: _watch itself, with these answers of the list."""
        answers, times = list(answers), []

        def once(monitor):
            times.append(kodi.now - 1000)
            if len(times) > len(answers):
                kodi.closes = 0
                return True
            if isinstance(answers[len(times) - 1], Exception):
                raise answers[len(times) - 1]
            return answers[len(times) - 1]
        kodi.scope['xbmc'].LOGWARNING = 2
        kodi.scope.update(once=once, heal=lambda: None, say=lambda *a, **k: None, estuary_of_the_build=lambda monitor: self.estuary)
        kodi.scope['_watch'](kodi.scope['Closing'](), None)
        return times

    def test_no_network_yet(self):
        self.assertEqual(self.looks(Screen(), None, OSError('no network'), None), [8, 68, 308, 1268])

    def test_a_phone_that_wakes_up_before_its_network(self):
        """It looks at once, fails, and has to look again soon: it has waited six hours after such a look."""
        kodi = Screen(idle=0)
        def wakes():
            kodi.now, kodi.idle = kodi.now + 7200, 0
        kodi.at = {50: [wakes]}
        times = self.looks(kodi, True, None, None, True)
        self.assertGreater(times[1], 7200)
        self.assertEqual([b - a for a, b in zip(times[1:], times[2:])], [60, 240, 6 * 3600])

    def test_a_part_that_did_not_come(self):
        self.assertEqual(self.looks(Screen(), True, False, True), [8, 8 + 21600, 68 + 21600, 68 + 2 * 21600])

    def test_the_build_s_estuary_that_did_not_come(self):
        self.estuary = False
        self.assertEqual(self.looks(Screen(), True, None, True), [8, 68, 308, 1268])

    def own_estuary(self, here=False, comes=True, skin='skin.estuary', meanwhile='', **state):
        """Returns the answer, what was done, and the seconds it took."""
        kodi, done = Screen(skin=skin, **state), []

        def bring(part):
            done.append('bring ' + part)
            kodi.skin = meanwhile or kodi.skin
            return comes
        kodi.scope.update(ESTUARY='skin.estuary', here=lambda ident: here, bring=bring)
        libs = types.SimpleNamespace(build_skin=types.SimpleNamespace(refresh_home=lambda: done.append('home') or True))
        with patch.dict(sys.modules, {**kodi.modules, 'resources': types.SimpleNamespace(libs=libs), 'resources.libs': libs}):
            answer = kodi.scope['estuary_of_the_build'](kodi.scope['Closing']())
        return answer, done, kodi.now - 1000, len(kodi.said)

    def test_kodi_s_own_estuary_gives_way_to_the_build_s(self):
        self.assertEqual(self.own_estuary(), (True, ['bring skin.estuary', 'home'], 0, 1))
        self.assertEqual(self.own_estuary(here=True), (True, [], 0, 0))
        self.assertEqual(self.own_estuary(skin=ONYX), (True, [], 0, 0))
        self.assertEqual(self.own_estuary(comes=False), (False, ['bring skin.estuary'], 0, 0), 'no network: it looks again soon')
        self.assertEqual(self.own_estuary(meanwhile=ONYX), (True, ['bring skin.estuary'], 0, 0), 'somebody has chosen another one')
        self.assertEqual(self.own_estuary(ran=20)[:3], (True, ['bring skin.estuary', 'home'], 0), 'an empty home: nobody has to look at it for a minute')
        self.assertEqual(self.own_estuary(idle=0)[:3], (True, ['bring skin.estuary', 'home'], 2), 'not under the hand of whoever presses')
        for busy in (dict(playing=Screen.FILM), dict(dialog=True), dict(home=False), dict(props={'POVIL.RequestedSkin': ONYX})):
            self.assertEqual(self.own_estuary(closes=9, **busy)[:2], (False, ['bring skin.estuary']), busy)
        self.assertEqual(self.own_estuary(home=False, closes=9)[:2], (False, ['bring skin.estuary']), 'Kodi closes: the next start has it')

    def test_the_tile(self):
        kodi = Screen()
        monitor = kodi.scope['Closing']()
        kodi.at = {3: [lambda: monitor.onNotification('x', 'Other.povil_update_now', '')]}
        self.assertFalse(monitor.rest(6 * 3600))
        self.assertEqual((kodi.waits, monitor.asked), (3, True))


class Command(unittest.TestCase):
    """A command of Kodi's done to its end, with the lock of all of Kodi's Python left free meanwhile."""
    def setUp(self):
        self.props, self.sent, self.turns, self.closing = {}, [], 0, False
        self.does = lambda command: self.sent.append(command)
        test = self

        class Monitor:
            def waitForAbort(self, seconds):        # Kodi's main thread has its turn only here
                test.turns += 1
                for command in test.waiting[:]:
                    test.waiting.remove(command)
                    test.does(command)
                    if command.startswith('SetProperty('):
                        test.props[command[12:].split(',')[0]] = '1'
                return test.closing
        self.waiting = []
        def builtin(command, *wait):
            self.assertEqual(wait, (), 'this is what stood still')
            self.waiting.append(command)
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), clearProperty=lambda k: self.props.pop(k, None))
        self.modules = {'xbmc': types.SimpleNamespace(executebuiltin=builtin, Monitor=Monitor), 'xbmcgui': types.SimpleNamespace(Window=lambda n: window)}
        self.command = load(LIBS / 'kodi_command.py', 'kodi_command_test')

    def finish(self, *a):
        with patch.dict(sys.modules, self.modules):
            return self.command.finish(*a)

    def test_done_and_in_its_order(self):
        self.assertTrue(self.finish('UnloadSkin()'))
        self.assertEqual(self.sent[0], 'UnloadSkin()')
        self.assertRegex(self.sent[1], r'^SetProperty\(povil\.done\.[0-9a-f.]+,1,home\)$')
        self.assertEqual((self.props, self.turns), ({}, 1))
        self.finish('LoadSkin(x)')
        self.assertNotEqual(self.sent[1], self.sent[3], 'each has its own mark')

    def test_kodi_that_closes_or_takes_too_long(self):
        self.closing, self.modules['xbmcgui'].Window = True, lambda n: types.SimpleNamespace(getProperty=lambda k: '')
        self.assertFalse(self.finish('UnloadSkin()'))
        self.closing = False
        self.assertFalse(self.finish('UnloadSkin()', 0))

    def test_nobody_waits_with_the_lock(self):
        """xbmc.executebuiltin(x, True) froze Kodi for good when an add-on was being stopped in that moment."""
        found = []
        for ident in (WIZ, SUBS, 'plugin.program.orderfavourites-hebrew', 'script.fentastic.helper', 'script.module.acctmgr', ONYX):
            for path in (ROOT / ident).rglob('*.py'):
                for node in ast.walk(ast.parse(path.read_bytes())):
                    if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'executebuiltin' and (len(node.args) > 1 or node.keywords):
                        found.append('%s:%d' % (path.name, node.lineno))
        self.assertEqual(found, [])


class FirstFiles(unittest.TestCase):
    """Arctic Fuse 3, chosen for the first time: the build's own settings wait for it, and it asks nothing."""
    def test_arctic_starts_with_the_builds_settings(self):
        with tempfile.TemporaryDirectory() as raw:
            tree = ast.parse((LIBS / 'live_update.py').read_text('utf-8'))
            body = [n for n in tree.body if getattr(n, 'name', '') == 'first_files' or isinstance(n, ast.Assign) and 'ARCTIC' in ast.unparse(n.targets[0])]
            scope = dict(os=os, re=re, CONFIG=types.SimpleNamespace(ADDON_ID=WIZ, USERDATA=raw), povil_place=types.SimpleNamespace(addon=lambda ident, *more: str(WIZARD.joinpath(*more))))
            exec(compile(ast.Module(body, []), 'live_update.py', 'exec'), scope)
            path = Path(raw) / 'addon_data/skin.arctic.fuse.3/settings.xml'
            for _ in range(2):
                scope['first_files']('skin.arctic.fuse.3')
                found = {n.get('id').lower(): n.text for n in ET.parse(path).getroot()}       # (to Kodi small letters are the same)
                self.assertEqual(found['defaultconfig.initdone'], 'true')
                self.assertIn('plugin.video.pov', found['homeswitcher.home.spotlight.path'])
                self.assertEqual(path.read_text('utf-8').lower().count('defaultconfig.initdone'), 1)
                path.write_bytes(re.sub(b'(?i)(id="defaultconfig.initdone" type="bool">)true', b'\\1false', path.read_bytes()))     # (never answered)
            path.write_text('<settings>\n    <setting id="mine" type="string">x</setting>\n</settings>', encoding='utf-8')
            scope['first_files']('skin.arctic.fuse.3')
            self.assertEqual({n.get('id'): n.text for n in ET.parse(path).getroot()}, {'mine': 'x', 'DefaultConfig.InitDone': 'true'})
            # the power goes in the middle: what the viewer had stays whole
            mine = b'<settings>\n    <setting id="mine" type="string">\xff</setting>\n</settings>'
            path.write_bytes(mine)
            with patch.object(os, 'fsync', side_effect=OSError('no room')), self.assertRaises(OSError):
                scope['first_files']('skin.arctic.fuse.3')
            self.assertEqual(path.read_bytes(), mine)

    def test_the_home_of_fentastic_brings_its_own_help(self):
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / 'Home.xml'
            path.write_bytes((ROOT / 'skin.fentastic/xml/Home.xml').read_bytes())
            tree = ast.parse((LIBS / 'build_profiles.py').read_text('utf-8'))
            scope = dict(os=os, ET=ET, povil_place=types.SimpleNamespace(special=lambda address: address.replace('home', 'xbmc')))
            exec(compile(ast.Module([n for n in tree.body if getattr(n, 'name', '') == 'install_bootstrap'], []), 'build_profiles.py', 'exec'), scope)
            for _ in range(2):
                scope['install_bootstrap'](str(path))
                lines = [n.text for n in ET.parse(path).getroot().findall('onload')]
                self.assertEqual(lines[0], 'RunScript(special://xbmc/addons/plugin.program.kodipovilwizard/profile_bootstrap.py)')
                self.assertEqual(sum('profile_bootstrap.py' in line for line in lines), 1)


class Leaving(unittest.TestCase):
    """Kodi that closes, and one that does not manage to."""
    LIVE = WIZARD / 'resources/libs/live_update.py'
    NET = WIZARD / 'resources/libs/common/closing.py'

    def piece(self, name, **scope):
        node = next(n for n in ast.parse(self.LIVE.read_text('utf-8')).body if getattr(n, 'name', '') == name)
        exec(compile(ast.Module([node], []), 'live_update.py', 'exec'), scope)
        return scope[name]

    def ends(self, path):
        return next(n for n in ast.parse(path.read_text('utf-8')).body if getattr(n, 'name', '') == 'close_for_sure')

    def test_a_kodi_that_does_not_close_is_ended(self):
        code = 'import time\n%s\nclose_for_sure(1)\ntime.sleep(20)\nprint("still here")' % ast.unparse(self.ends(self.NET))
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.stdout, done.stderr), ('', ''))
        self.assertNotEqual(done.returncode, 0)

    def test_the_skin_has_the_same_one(self):
        """Its scripts are awake seconds before the first service of an add-on."""
        mine, skins = self.ends(self.NET), self.ends(WIZARD.parent / 'skin.povil.onyx/scripts/ask62.py')
        self.assertTrue(ast.get_docstring(mine) and ast.get_docstring(skins))
        self.assertEqual(ast.dump(ast.Module(mine.body[1:], [])), ast.dump(ast.Module(skins.body[1:], [])))
        self.assertEqual(ast.dump(mine.args), ast.dump(skins.args))

    def test_only_in_the_app_and_only_when_kodi_itself_closes(self):
        """A profile that changes, or a Wizard that goes into its place while Kodi runs, stops this service just the same."""
        for app, answer, ends, swap in (one + (False,) if len(one) == 3 else one for one in ((True, '{"id":1,"jsonrpc":"2.0","result":null}', 1), (True, '{"id":1,"jsonrpc":"2.0","result":{"true":true}}', 0),
                                  (False, '{"id":1,"jsonrpc":"2.0","result":null}', 0), (object(), '{"result":null}', 0), (True, None, 0),
                                                                                              (True, '{"id":1,"jsonrpc":"2.0","result":null}', 0, True))):
            with self.subTest(app=app, answer=answer, swap=swap):
                told, asked = [], []
                fakes = {'xbmc': types.SimpleNamespace(executeJSONRPC=lambda text: asked.append(text) or answer), 'xbmcvfs': types.SimpleNamespace(exists=lambda path: swap if path.endswith('/live_swap.json') else app)}
                scope = {}
                with patch.dict(sys.modules, fakes):
                    exec(compile(self.NET.read_text('utf-8'), 'closing.py', 'exec'), scope)
                scope['close_for_sure'] = lambda: told.append(1)
                scope['going'] = True
                scope['make_sure']()
                self.assertEqual((told, asked), ([], []), 'this Wizard gives its place to a newer one')
                scope['going'] = False
                scope['make_sure']()
                self.assertEqual((len(told), len(asked)), (ends, 1 if app is True and not swap else 0), 'an update that goes in: the main thread waits for us, and must not be asked')
        self.assertEqual(scope['SWAP'], 'special://profile/addon_data/%s/live_swap.json' % WIZ)
        self.assertIn("os.path.join(CONFIG.PLUGIN_DATA, 'live_swap.json')", self.LIVE.read_text('utf-8'), 'the same file')

    def test_our_questions_wait_while_add_ons_change_places(self):
        """Kodi's main thread waits for the add-on that it stops. Whoever asks it something then is waited for, and waits himself."""
        props, asked, waits, stop = {}, [], [], []
        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                props.pop('povil.live.on', None)
            return bool(stop)
        xbmc = types.SimpleNamespace(getCondVisibility=lambda what: asked.append(what) or True, Monitor=lambda: types.SimpleNamespace(waitForAbort=wait))
        straight, scope = xbmc.getCondVisibility, {}
        with patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcvfs': types.SimpleNamespace(), 'xbmcgui': types.SimpleNamespace(Window=lambda n: types.SimpleNamespace(getProperty=lambda k: props.get(k, '')))}):
            exec(compile(self.NET.read_text('utf-8'), 'closing.py', 'exec'), scope)
            scope['patient'](); scope['patient']()
            self.assertIs(xbmc.getCondVisibility.direct, straight, 'once')
            self.assertTrue(xbmc.getCondVisibility('a'))
            self.assertEqual((asked, waits), (['a'], []))
            props['povil.live.on'] = 'going'
            self.assertTrue(xbmc.getCondVisibility('b'))
            self.assertEqual((asked, len(waits)), (['a', 'b'], 3))
            props['povil.live.on'] = 'going'
            stop.append(1)
            self.assertFalse(xbmc.getCondVisibility('c'))
            self.assertEqual(asked, ['a', 'b'], 'we have to go: Kodi is not asked')
            stop.clear(); waits[:] = [0] * 5
            self.assertTrue(xbmc.getCondVisibility('d'), 'a mark that was left behind')
            self.assertAlmostEqual(sum(waits), 15)
            self.assertTrue(xbmc.getCondVisibility('e'))
            self.assertAlmostEqual(sum(waits), 15, msg='one question waits for it, and not each of them')
            props.clear(); xbmc.getCondVisibility('f'); props['povil.live.on'] = 'asked'; waits.clear()
            xbmc.getCondVisibility('g')
            self.assertEqual(len(waits), 3, 'the next update is a new one')
        self.assertIn("GOING = 'povil.live.on'", (WIZARD / 'live_swap.py').read_text('utf-8'))

    def test_whoever_updates_makes_sure_only_after_the_order_to_stop(self):
        for asked in (True, False):
            told = []
            self.piece('watch', Closing=lambda: types.SimpleNamespace(abortRequested=lambda: asked), _watch=lambda m, current: None,
                       closing=types.SimpleNamespace(make_sure=lambda: told.append(1), patient=lambda: None))()
            self.assertEqual(len(told), asked)


class ClosedWhileItStarts(unittest.TestCase):
    """Kodi that is told to close in its first seconds: the rest of the Wizard's start does not hold it open."""
    SOURCE = (Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/startup.py').read_text(encoding='utf-8').replace('\r\n', '\n')

    def parts(self, closing):
        tree = ast.parse(self.SOURCE)
        made = []
        self.sure = []
        scope = {'sys': sys, '_MONITOR': types.SimpleNamespace(abortRequested=lambda: closing),
                 'logging': types.SimpleNamespace(log=lambda *a, **k: None), 'xbmc': types.SimpleNamespace(LOGINFO=1, LOGWARNING=2)}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in ('_stop_if_closing', '_start_watch'):
                exec(compile(ast.Module([node], []), 'startup.py', 'exec'), scope)
        thread = types.SimpleNamespace(Thread=lambda target, name: types.SimpleNamespace(start=lambda: made.append(name)))
        with patch.dict(sys.modules, {'threading': thread}):
            scope['_start_watch']('POVILSync', lambda: None)
        return scope['_stop_if_closing'], made

    def test_nothing_new_begins_once_kodi_is_closing(self):
        stop, made = self.parts(True)
        self.assertEqual(made, [])
        common = types.SimpleNamespace(closing=types.SimpleNamespace(make_sure=lambda: self.sure.append(1)))
        with patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': common}):
            with self.assertRaises(SystemExit):
                stop()
            self.assertEqual(self.sure, [1], 'and its end is made sure of')
            stop, made = self.parts(False)
            self.assertEqual(made, ['POVILSync'])
            self.assertIsNone(stop())
            self.assertEqual(self.sure, [])

    def test_kodi_closes_before_the_row_is_there(self):
        """The service has nothing to begin, and says so to nobody but the system: the rest of Kodi may not manage to end."""
        for goes_on in (True, False):
            sure = []
            fakes = {'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: path, exists=lambda path: False), 'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                     'resources.libs.patches': types.SimpleNamespace(home_first=types.SimpleNamespace(early=lambda: None, wait=lambda *a: goes_on)),
                     'resources.libs.common': types.SimpleNamespace(closing=types.SimpleNamespace(make_sure=lambda: sure.append(1)))}
            node = next(n for n in ast.parse(self.SOURCE).body if getattr(n, 'name', '') == '_the_row_goes_first')
            scope = {'xbmc': types.SimpleNamespace(getCondVisibility=lambda condition: False), 'NO_CHART': '', 'open': lambda path, encoding: io.StringIO('{"stamp": "7"}' if path.endswith('.json') else '7')}
            exec(compile(ast.Module([node], []), 'startup.py', 'exec'), scope)
            with patch.dict(sys.modules, fakes):
                self.assertIs(scope['_the_row_goes_first'](), goes_on)
            self.assertEqual(sure, [] if goes_on else [1])

    def test_the_monitor_is_made_before_the_first_wait_and_asked_before_each_long_step(self):
        s = self.SOURCE
        self.assertLess(s.index('_MONITOR = xbmc.Monitor()'), s.index('\ncheck_for_video()\n'))
        for step in ("    _start_watch('POVILPicker', build_profiles.watch_login)", '    build_profiles.prepare_inactive()'):
            self.assertIn('    _stop_if_closing()\n' + step + '\n', s)
        self.assertLess(s.index('_stop_if_closing()\nif not _inside and os.path.isdir('), s.index("_start_watch('POVILLiveUpdate'"))


if __name__ == '__main__':
    unittest.main()
