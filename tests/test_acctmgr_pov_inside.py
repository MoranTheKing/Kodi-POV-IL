"""Account Manager 1.2.4: a service connected in the Kodi 22 app reaches POV (a viewer with Premiumize and no sources, 1 Jan 2027).

POV lies inside that app. Account Manager looked for it in the viewer's folder only, kept the sign-in to itself, and POV
searched nowhere: it had no service to search for.
"""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'script.module.acctmgr' / 'lib'
MODULES = LIB / 'acctmgr' / 'modules'
POV = 'plugin.video.pov'


class Bench(unittest.TestCase):
    """A Kodi with POV in the app or in the viewer's folder, and the real modules of Account Manager."""

    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.base = Path(room.name)
        self.app, self.home, self.profile = (self.base / one for one in ('app', 'home', 'home/userdata'))
        self.settings = {'script.module.acctmgr': {}, POV: {}}
        self.lies = {}
        self.data = self.profile / 'addon_data' / 'script.module.acctmgr'
        self.data.mkdir(parents=True)

    def place(self, top):
        folder = top / 'addons' / POV
        (folder / 'resources' / 'lib').mkdir(parents=True)
        self.lies[POV] = str(folder)
        own = self.profile / 'addon_data' / POV
        own.mkdir(parents=True, exist_ok=True)
        (own / 'settings.xml').write_text('<settings/>')
        return folder

    def inside(self):
        (self.app / 'system').mkdir(parents=True)
        (self.app / 'system' / 'povil-inside.json').write_text('{}')
        return self.place(self.app)

    def modules(self):
        bench = self

        class Addon:
            def __init__(self, ident='script.module.acctmgr'):
                if ident != 'script.module.acctmgr' and ident not in bench.lies:
                    raise RuntimeError('Unknown addon id')
                self.kept = bench.settings.setdefault(ident, {})
                self.ident = ident

            def getAddonInfo(self, what):
                return {'path': bench.lies.get(self.ident, ''), 'id': self.ident}.get(what, '')

            def getSetting(self, key):
                return self.kept.get(key, '')

            def setSetting(self, key, value):
                self.kept[key] = value

        def translate(path):
            for name, top in (('special://xbmc/', self.app), ('special://home/', self.home), ('special://profile/', self.profile)):
                if path.startswith(name):
                    return str(top) + '/' + path[len(name):]
            return path
        xbmc = MagicMock()
        xbmcaddon = types.SimpleNamespace(Addon=Addon)
        # (as Kodi: a folder is only found with its last slash)
        xbmcvfs = types.SimpleNamespace(translatePath=translate, exists=lambda p: os.path.isdir(p) if p.endswith(('/', '\\')) else os.path.isfile(p))
        control = MagicMock()
        control.setting = lambda key: self.settings['script.module.acctmgr'].get(key, '')
        top, mid = types.ModuleType('acctmgr'), types.ModuleType('acctmgr.modules')
        top.__path__, mid.__path__ = [str(LIB / 'acctmgr')], [str(MODULES)]
        mid.control, mid.log_utils = control, MagicMock()
        return {'xbmc': xbmc, 'xbmcaddon': xbmcaddon, 'xbmcvfs': xbmcvfs, 'xbmcgui': MagicMock(), 'requests': MagicMock(), 'acctmgr': top,
                'acctmgr.modules': mid, 'acctmgr.modules.control': control, 'acctmgr.modules.log_utils': mid.log_utils}

    def with_it(self, work):
        for name in [n for n in sys.modules if n.split('.')[0] == 'acctmgr']:
            del sys.modules[name]
        # (nothing compiled is left in the add-on's folder: test_acctmgr_shipped.py looks at what stands there)
        with patch.dict(sys.modules, self.modules()), patch.object(sys, 'dont_write_bytecode', True):
            try:
                return work()
            finally:
                for name in [n for n in sys.modules if n.split('.')[0] == 'acctmgr']:
                    del sys.modules[name]

    def connect(self):
        """What its window does after the sign-in."""
        from acctmgr.modules.sync import debrid_pm
        debrid_pm.Auth().premiumize_auth()

    def once(self):
        from acctmgr.modules import pov_inside
        pov_inside.once()


class WhereItLies(Bench):
    def paths(self):
        from acctmgr.modules import var
        return var.chk_pov, var.path_pov_service

    def test_in_the_app(self):
        folder = self.inside()
        seen, service = self.with_it(self.paths)
        self.assertEqual(Path(seen), folder)
        self.assertTrue(seen.endswith(('/', '\\')))
        self.assertEqual(Path(service), folder / 'resources' / 'lib' / 'service.py')

    def test_in_the_viewer_s_folder(self):
        folder = self.place(self.home)
        seen, service = self.with_it(self.paths)
        self.assertEqual((Path(seen), Path(service)), (folder, folder / 'resources' / 'lib' / 'service.py'))

    def test_nowhere(self):
        self.assertEqual(Path(self.with_it(self.paths)[0]), self.home / 'addons' / POV)


class Connecting(Bench):
    def test_the_sign_in_reaches_pov_in_the_app(self):
        self.inside()
        self.settings['script.module.acctmgr'].update({'premiumize.token': 'made up', 'premiumize.username': '1'})
        self.with_it(self.connect)
        self.assertEqual({k: self.settings[POV].get(k) for k in ('pm.token', 'pm.enabled', 'pm.account_id')},
                         {'pm.token': 'made up', 'pm.enabled': 'true', 'pm.account_id': '1'})

    def test_and_in_the_viewer_s_folder_as_before(self):
        self.place(self.home)
        self.settings['script.module.acctmgr'].update({'premiumize.token': 'made up'})
        self.with_it(self.connect)
        self.assertEqual(self.settings[POV].get('pm.token'), 'made up')


class Trakt(Bench):
    """The weekly renewal reaches POV in the app; a sign-in made in POV itself stays."""

    def sync(self, mode, **pov):
        self.inside()
        self.settings['script.module.acctmgr'].update({'trakt.token': 'ours', 'trakt.username': 'me', 'trakt.expires': '1'})
        self.settings[POV].update(pov)

        def work():
            from acctmgr.modules import var
            Path(var.tk_sync_list).parent.mkdir(parents=True, exist_ok=True)
            Path(var.tk_sync_list).write_text(json.dumps({'addon_list': ['POV']}))
            sys.modules['xbmc'].getCondVisibility = lambda _: True
            sys.modules['acctmgr.modules.control'].startup_patch = lambda *_, **__: (True, 'patched')
            with patch.dict(sys.modules, {'acctmgr.modules.db': MagicMock(), 'acctmgr.modules.db.chk_auth_db': MagicMock(), 'acctmgr.modules.db.trakt_db': MagicMock()}):
                from acctmgr.modules.sync import trakt_sync
                return trakt_sync.Auth().trakt_auth(mode=mode)
        self.assertIs(self.with_it(work), True)
        return self.settings[POV]['trakt.token']

    def test_the_renewed_one_comes(self):
        for mode in ('refresh', 'startup', 'repair'):
            with self.subTest(mode):
                self.setUp()
                self.assertEqual(self.sync(mode, **{'trakt.token': 'ours of last week', 'trakt.refresh': '1'}), 'ours')

    def test_what_pov_signed_in_itself_stays(self):
        for mode in ('refresh', 'startup'):
            with self.subTest(mode):
                self.setUp()
                self.assertEqual(self.sync(mode, **{'trakt.token': 'its own', 'trakt.refresh': 'a real one'}), 'its own')

    def test_whoever_signs_in_here_gets_it_everywhere(self):
        self.assertEqual(self.sync('auth', **{'trakt.token': 'its own', 'trakt.refresh': 'a real one'}), 'ours')


class WhoConnectedBefore(Bench):
    KEPT = {'realdebrid.token': 'rd.token', 'premiumize.token': 'pm.token', 'alldebrid.token': 'ad.token', 'torbox.token': 'tb.token',
            'offcloud.token': 'oc.token', 'easynews.username': 'easynews_user'}

    def test_every_service_comes_by_itself(self):
        for here, there in self.KEPT.items():
            with self.subTest(here):
                self.setUp()
                self.inside()
                self.settings['script.module.acctmgr'].update({here: 'made up', 'easynews.password' if 'easynews' in here else 'x': 'y'})
                self.with_it(self.once)
                self.assertEqual(self.settings[POV].get(there), 'made up')
                self.assertTrue((self.data / 'pov_inside.txt').is_file())

    def test_it_is_what_its_own_window_gives(self):
        """Every field that the sign-in window writes into POV, for every service."""
        work = {'realdebrid': ('debrid_rd', 'realdebrid_auth'), 'premiumize': ('debrid_pm', 'premiumize_auth'), 'alldebrid': ('debrid_ad', 'alldebrid_auth'),
                'torbox': ('torbox_sync', 'torbox_auth'), 'offcloud': ('offcloud_sync', 'offcloud_auth'), 'easynews': ('easynews_sync', 'easynews_auth')}
        fields = ('username', 'token', 'client_id', 'refresh', 'secret', 'acct_id', 'userid', 'password')
        for service, (module, name) in work.items():
            with self.subTest(service):
                got = []
                for way in ('once', 'window'):
                    self.setUp()
                    self.inside()
                    self.settings['script.module.acctmgr'].update({'%s.%s' % (service, f): 'its ' + f for f in fields})
                    self.with_it(self.once if way == 'once' else lambda: getattr(importlib.import_module('acctmgr.modules.sync.' + module).Auth(), name)())
                    got.append({k: v for k, v in self.settings[POV].items() if v != 'false' and k != 'tb.expires'})
                self.assertTrue(got[0])
                self.assertEqual(got[0], got[1])

    def test_nobody_else_is_touched(self):
        self.inside()
        self.lies['plugin.video.umbrella'] = self.lies['plugin.video.otaku'] = str(self.base)
        self.settings['script.module.acctmgr']['premiumize.token'] = 'made up'
        self.settings['plugin.video.umbrella'] = {'premiumizetoken': 'its own'}
        self.with_it(self.once)
        self.assertEqual((self.settings['plugin.video.umbrella'], self.settings.get('plugin.video.otaku')), ({'premiumizetoken': 'its own'}, None))

    def test_what_pov_has_stays(self):
        self.inside()
        self.settings['script.module.acctmgr']['torbox.token'] = 'older'
        self.settings[POV]['tb.token'] = 'its own'
        self.with_it(self.once)
        self.assertEqual(self.settings[POV], {'tb.token': 'its own'})

    def test_whoever_takes_it_out_later_does_not_get_it_back(self):
        self.inside()
        self.settings['script.module.acctmgr']['premiumize.token'] = 'made up'
        self.with_it(self.once)
        self.settings[POV].clear()
        self.with_it(self.once)
        self.assertEqual(self.settings[POV], {})

    def test_not_outside_the_app(self):
        self.place(self.home)
        self.settings['script.module.acctmgr']['premiumize.token'] = 'made up'
        self.with_it(self.once)
        self.assertEqual((self.settings[POV], (self.data / 'pov_inside.txt').exists()), ({}, False))

    def test_pov_is_not_there_now(self):
        """(It is being exchanged just then.) The next start does it."""
        self.inside()
        self.settings['script.module.acctmgr']['premiumize.token'] = 'made up'
        kept = self.lies.pop(POV)
        self.with_it(self.once)
        self.assertFalse((self.data / 'pov_inside.txt').exists())
        self.lies[POV] = kept
        self.with_it(self.once)
        self.assertEqual(self.settings[POV].get('pm.token'), 'made up')

    def test_it_runs_before_anything_that_waits(self):
        text = (LIB / 'startup.py').read_text('utf-8')
        self.assertLess(text.index('pov_inside.once()'), text.index('\n\tTraktStartup()'))


if __name__ == '__main__':
    unittest.main()
