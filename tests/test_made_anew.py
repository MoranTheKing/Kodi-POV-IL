"""The viewer's own television channels did not come along into the Kodi 22 app (made_anew.py; two viewers, 1 Jan 2027)."""
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
TV, HELPER, RTMP, ADAPTIVE = 'pvr.iptvsimple', 'inputstream.ffmpegdirect', 'inputstream.rtmp', 'inputstream.adaptive'
SERVER = 'https://kodi.test/addons/piers'
MINE, OTHER = 'windows-x86_64', 'android-armv7'


def load(name, modules):
    with mock.patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location(name + '_for_made_anew', LIBS / (name + '.py'))
        one = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(one)
    return one


def package(ident, version, big=0):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as pack:
        pack.writestr('%s/addon.xml' % ident, '<addon id="%s" version="%s"><extension point="kodi.x" library_windx="a.dll"/></addon>' % (ident, version))
        pack.writestr('%s/a.dll' % ident, b'\0' * (big or 9))
    return out.getvalue()


class Kodi(unittest.TestCase):
    """A Kodi 22 with the app in it, and Kodi's own server."""
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.addons, self.data, self.base = self.room / 'addons', self.room / 'data', self.room / 'Database'
        for folder in (self.addons, self.data, self.base, self.room / 'kodis'):
            folder.mkdir()
        (self.room / 'kodis/addon.xml').write_text('<addon id="repository.xbmc.org"><extension><dir><info>%s/addons.xml.gz</info><datadir>%s</datadir></dir></extension></addon>' % (SERVER, SERVER), 'utf-8')
        base = sqlite3.connect(str(self.base / 'Addons33.db'))
        base.execute('CREATE TABLE installed (addonID TEXT, enabled INT, disabledReason INT)')
        base.commit()
        base.close()
        self.seen, self.channels, self.told, self.asked, self.orders, self.abort = {ADAPTIVE: ['22.3.1', True]}, False, [], [], [], False
        self.files, self.rest, self.python, self.deaf = {}, 0, True, ()
        self.offer([(TV, '22.7.1', MINE, [HELPER, ADAPTIVE, RTMP, 'kodi.binary.global.main']), (TV, '22.9.0', OTHER, []), (HELPER, '22.2.12', MINE, []), (HELPER, '22.2.12', OTHER, []),
                    (RTMP, '22.1.3', MINE, []), (ADAPTIVE, '22.3.9', MINE, []), ('pvr.other', '22.0.1', MINE, []), ('script.a', '1.0', 'all', [])])
        test = self

        class Monitor:
            def waitForAbort(self, seconds):
                test.assertGreater(seconds, 0, 'waitForAbort(0) waits for ever')
                return test.abort

            def abortRequested(self):
                return test.abort
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, Monitor=Monitor, executeJSONRPC=self.rpc, executebuiltin=self.order, log=lambda *what: None,
                                     getCondVisibility=lambda what: what == 'System.Platform.Windows' or what.startswith('PVR.') and self.channels)
        gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(notification=lambda heading, text, *more: self.told.append(text)))
        config = types.SimpleNamespace(CONFIG=types.SimpleNamespace(ADDONS=str(self.addons), PLUGIN_DATA=str(self.data), DATABASE=str(self.base), ADDONTITLE='Wizard', ADDON_ICON='icon'))
        plain = {'xbmc': xbmc, 'xbmcgui': gui, 'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: path),
                 'xbmcaddon': types.SimpleNamespace(Addon=lambda ident: types.SimpleNamespace(getAddonInfo=lambda what: str(self.room / 'kodis')) if ident == 'repository.xbmc.org' else self.fail(ident))}
        libs = types.ModuleType('resources.libs')
        self.staged = libs.staged_addon_install = load('staged_addon_install', plain)
        libs.moving = load('moving', plain)
        libs.kodi_command = types.SimpleNamespace(may_switch=lambda monitor: not self.abort)
        libs.db = types.SimpleNamespace(latest_db=lambda name: name + '33.db')
        libs.live_update = types.SimpleNamespace(through_kodi=lambda entry, path: self.get(entry['zip'], path))
        spec = importlib.util.spec_from_file_location('povil_place_for_made_anew', LIBS / 'patches/povil_place.py')
        place = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(place)
        updater = types.SimpleNamespace(ModularUpdater=types.SimpleNamespace(_download_background_zip=self.by_python))
        modules = dict(plain, **{'resources': types.ModuleType('resources'), 'resources.libs': libs, 'resources.libs.live_update': libs.live_update, 'resources.libs.modular_updater': updater,
                                 'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda text, level=1: None)), 'resources.libs.common.config': config,
                                 'resources.libs.patches': types.SimpleNamespace(povil_place=place)})
        patched = mock.patch.dict(sys.modules, modules)
        patched.start()
        self.addCleanup(patched.stop)
        self.it = load('made_anew', modules)
        self.it.device = lambda: MINE

    def offer(self, row, big=0):
        text = '<addons>'
        for ident, version, system, needs in row:
            path = '%s+%s/%s-%s.zip' % (ident, system, ident, version)
            self.files['%s/%s' % (SERVER, path)] = package(ident, version, big)
            text += '<addon id="%s" version="%s"><requires>%s</requires><extension point="xbmc.addon.metadata"><platform>%s</platform><path>%s</path></extension></addon>' % (
                ident, version, ''.join('<import addon="%s"/>' % need for need in needs), system, path)
        self.files[SERVER + '/addons.xml.gz'] = gzip.compress((text + '</addons>').encode())

    def get(self, address, path):
        self.asked.append(address)
        what, _, word = address.partition('?')
        found = self.files[what]
        Path(path).write_bytes((hashlib.sha256(found).hexdigest() + '  name').encode() if word == 'sha256' else found)

    def by_python(self, address, path, entry):
        if not self.python:
            raise IOError('record layer failure')
        self.get(address, path)

    def order(self, command):
        self.orders.append(command)
        if command == 'UpdateLocalAddons':
            for folder in self.addons.iterdir():
                if (folder / 'addon.xml').is_file():
                    version = re.search(r'version="([^"]+)"', (folder / 'addon.xml').read_text('utf-8')).group(1)
                    self.seen[folder.name] = [version, folder.name in self.seen and self.seen[folder.name][1]]        # (one that is new to Kodi is off: AddonDatabase.cpp)

    def rpc(self, text):
        one = json.loads(text)
        ident = one['params']['addonid']
        if ident not in self.seen:
            return json.dumps({'error': {'code': -32602}})
        if one['method'] == 'Addons.SetAddonEnabled':
            self.orders.append((ident, one['params']['enabled']))
            self.channels = self.channels or ident == TV and ident not in self.deaf and one['params']['enabled'] and not self.seen[ident][1]
            if ident in self.deaf:
                return json.dumps({'error': {'code': -32602}})
            self.seen[ident][1] = one['params']['enabled']
            return json.dumps({'result': 'OK'})
        return json.dumps({'result': {'addon': dict(zip(('version', 'enabled'), self.seen[ident]))}})

    def moved(self, *made):
        (self.data / 'moved.json').write_text(json.dumps({'answer': 'yes', 'made': made}), 'utf-8')

    def old(self, ident, version='21.1.0', library=True, reason=2):
        (self.addons / ident).mkdir()
        (self.addons / ident / 'addon.xml').write_text('<addon id="%s" version="%s"><extension point="kodi.x"%s/></addon>' % (ident, version, ' library_windx="a.dll"' if library else ''), 'utf-8')
        self.seen[ident] = [version, not reason]
        base = sqlite3.connect(str(self.base / 'Addons33.db'))
        base.execute('INSERT INTO installed VALUES (?,?,?)', (ident, int(not reason), reason))
        base.commit()
        base.close()

    def at_rest(self):
        self.rest += 1
        return True

    def run_it(self, at_rest=None):
        from xbmc import Monitor
        return self.it.run(Monitor(), at_rest or self.at_rest)

    def mark(self):
        path = self.data / 'made_anew.json'
        return json.loads(path.read_text('utf-8')) if path.exists() else None

    def test_it_comes_by_itself_with_what_it_needs(self):
        self.moved(HELPER, RTMP, TV, 'audioencoder.gone')
        self.run_it()
        self.assertEqual({name: self.seen.get(name) for name in (TV, HELPER, RTMP, ADAPTIVE)},
                         {TV: ['22.7.1', True], HELPER: ['22.2.12', True], RTMP: ['22.1.3', True], ADAPTIVE: ['22.3.1', True]})
        switched = [one[0] for one in self.orders if one[1:] == (True,)]
        self.assertEqual(switched[-1], TV)                          # (its needs are on before it)
        self.assertTrue(self.channels)
        self.assertEqual(self.told, [self.it.CAME])
        self.assertEqual(self.mark(), {HELPER: 'here', RTMP: 'here', TV: 'here', 'audioencoder.gone': 1})
        self.assertEqual(os.listdir(self.data / 'ota-packages'), [])
        self.assertFalse([one for one in self.asked if OTHER in one])

    def test_only_the_television_client_stayed_behind(self):
        self.moved(TV)
        self.run_it()
        self.assertEqual([self.seen[name][1] for name in (TV, HELPER, RTMP)], [True] * 3)
        self.assertFalse([one for one in self.asked if ADAPTIVE in one])        # (the app has it)

    def test_what_the_installer_copied_is_replaced(self):
        for name in (TV, HELPER, RTMP):
            self.old(name)
        self.old('script.b', library=False)         # (a script that Kodi refuses is not ours to replace)
        self.old('pvr.other', reason=1)             # (and this one the viewer switched off)
        self.run_it()
        self.assertEqual([self.seen[name] for name in (TV, HELPER, 'script.b', 'pvr.other')], [['22.7.1', True], ['22.2.12', True], ['21.1.0', False], ['21.1.0', False]])
        self.assertTrue(self.channels)

    def test_who_takes_it_out_is_left_alone(self):
        self.moved(TV)
        self.run_it()
        del self.seen[TV]
        self.asked, self.orders, self.rest = [], [], 0
        self.run_it()
        self.assertEqual((self.asked, self.orders, self.rest), ([], [], 0))

    def test_nobody_else_is_asked_anything(self):
        for made in (None, ()):
            if made is not None:
                self.moved(*made)
            self.run_it()
        self.assertEqual((self.asked, self.orders, self.rest, self.mark()), ([], [], 0, None))

    def test_who_has_brought_it_by_hand_may_take_it_out_again(self):
        self.moved(ADAPTIVE)
        self.run_it()
        self.assertEqual(self.mark(), {ADAPTIVE: 'here'})
        del self.seen[ADAPTIVE]
        self.run_it()
        self.assertEqual((self.asked, self.orders, self.rest), ([], [], 0))

    def test_kodi_s_own_update_was_quicker(self):
        self.old(TV)

        def rest():
            self.rest += 1
            if self.rest == 2:
                (self.addons / TV / 'addon.xml').write_text('<addon id="%s" version="22.7.1"/>' % TV, 'utf-8')
                self.seen[TV] = ['22.7.1', True]
            return True
        self.run_it(rest)
        self.assertFalse([one for one in self.orders if one[0] == TV])
        self.assertEqual(self.mark(), {TV: 'here', HELPER: 'here', RTMP: 'here'})

    def test_a_film_has_begun_meanwhile(self):
        self.moved(TV)
        answers = [True, False]
        self.run_it(lambda: answers.pop(0))
        self.assertEqual((self.orders, self.mark(), TV in self.seen), ([], None, False))
        self.asked = []
        self.run_it()                               # (the next start: the packages lie there ready)
        self.assertTrue(self.channels)
        self.assertFalse([one for one in self.asked if one.endswith('.zip')])

    def test_a_line_that_breaks_python_s_way(self):
        self.moved(TV)
        self.python = False
        self.run_it()
        self.assertTrue(self.channels)

    def test_nothing_but_what_kodi_s_server_vouches_for(self):
        self.moved(TV)
        address = '%s/%s+%s/%s-22.7.1.zip' % (SERVER, TV, MINE, TV)
        for name in (SERVER + '/addons.xml.gz', address):
            right = self.get

            def another(asked, path, name=name):
                right(asked, path)
                if asked == name:
                    Path(path).write_bytes(package(TV, '22.7.1', 20))
            self.get = another
            if name == address:
                self.run_it()                       # (its helpers come, it does not)
            else:
                with self.assertRaises(ValueError):
                    self.run_it()
            self.get = right
            self.assertEqual(((self.mark() or {}).get(TV), TV in self.seen, (self.addons / TV).exists()), (1 if name == address else None, False, False))
        self.run_it()                               # (a failure is tried again at the next start)
        self.assertTrue(self.channels)

    def test_kodi_closes(self):
        self.moved(TV)
        self.abort = True
        self.run_it()
        self.assertEqual((self.orders, self.mark()), ([], None))

    def test_a_library_of_twenty_megabytes(self):
        self.offer([(HELPER, '22.2.12', MINE, [])], big=20 * 1024 * 1024)        # (as large as it is on Windows; an add-on of ours may have 16)
        self.moved(HELPER)
        self.run_it()
        self.assertEqual(self.seen[HELPER], ['22.2.12', True])
        self.assertEqual(self.told, [])             # (no channels, no news)


    def test_kodi_closes_right_after_they_took_their_place(self):
        """Kodi has them in its list then, switched off. That is not "here": the next start goes on, without fetching them again."""
        self.moved(TV)
        order = self.order

        def last(command):
            order(command)
            self.abort = True
        self.it.xbmc.executebuiltin = last
        self.run_it()
        self.assertEqual((self.seen[TV], self.mark()), (['22.7.1', False], {TV: 1, HELPER: 1, RTMP: 1}))
        self.abort, self.asked, self.it.xbmc.executebuiltin = False, [], order
        self.run_it()
        self.assertEqual([self.seen[name][1] for name in (TV, HELPER, RTMP)], [True] * 3)
        self.assertTrue(self.channels)
        self.assertEqual(self.mark(), {TV: 'here', HELPER: 'here', RTMP: 'here'})
        self.assertFalse([one for one in self.asked if one.endswith('.zip')])

    def test_the_power_goes_while_they_change_places(self):
        """The installer's way, no moved.json: the old folder is gone, Kodi forgets the add-on, and only our own mark still knows of it."""
        self.old(TV)
        with mock.patch.object(self.staged, 'activate_prepared', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        import shutil
        shutil.rmtree(str(self.addons / TV))
        del self.seen[TV]
        base = sqlite3.connect(str(self.base / 'Addons33.db'))
        base.execute('DELETE FROM installed')
        base.commit()
        base.close()
        self.run_it()
        self.assertEqual(self.seen[TV], ['22.7.1', True])

    def test_one_that_fails_does_not_stop_the_others(self):
        self.moved('pvr.other', TV)
        del self.files['%s/pvr.other+%s/pvr.other-22.0.1.zip' % (SERVER, MINE)]
        self.run_it()
        self.assertTrue(self.channels)
        self.assertEqual((self.mark().get('pvr.other'), self.mark()[TV]), (None, 'here'))

    def test_without_what_it_needs_it_does_not_come(self):
        self.moved(TV, 'pvr.other')
        del self.files['%s/%s+%s/%s-22.2.12.zip' % (SERVER, HELPER, MINE, HELPER)]
        self.run_it()
        self.assertEqual((TV in self.seen, self.seen['pvr.other'], self.mark()), (False, ['22.0.1', True], {'pvr.other': 'here', RTMP: 'here'}))

    def test_kodi_refuses_what_was_fetched(self):
        """Not at every start for ever, and not fetched again each time."""
        self.old(TV)
        self.deaf = (TV,)
        for _ in range(self.it.TRIES):
            self.asked = []
            self.run_it()
        self.assertFalse([one for one in self.asked if one.endswith('.zip')])
        self.assertEqual(self.mark()[TV], self.it.TRIES)
        self.asked, self.orders, self.rest = [], [], 0
        self.run_it()
        self.assertEqual((self.asked, self.orders, self.rest), ([], [], 0))

    def test_a_start_without_a_network_is_no_try(self):
        self.moved(TV)
        files, self.files = self.files, {}
        for _ in range(self.it.TRIES + 1):
            with self.assertRaises(KeyError):
                self.run_it()
        self.files = files
        self.run_it()
        self.assertTrue(self.channels)

    def test_a_weak_line_is_no_try_either(self):
        """The list came, the packages did not: as often as it takes."""
        self.moved(TV)
        files = dict(self.files)
        for name in list(self.files):
            if name.endswith('.zip'):
                del self.files[name]
        for _ in range(self.it.TRIES + 2):
            self.run_it()
        self.assertEqual((self.mark(), self.orders), ({}, []))
        self.files = files
        self.run_it()
        self.assertTrue(self.channels)

    def test_the_older_kodi_s_copy_has_the_same_number(self):
        self.old(TV, '22.7.1')
        self.run_it()
        self.assertTrue([one for one in self.asked if one.endswith('%s-22.7.1.zip' % TV)])
        self.assertEqual(self.seen[TV], ['22.7.1', True])

    def test_kodi_has_a_newer_one(self):
        self.old(TV)
        text = (self.addons / TV / 'addon.xml').read_text('utf-8')
        (self.addons / TV / 'addon.xml').write_text(text.replace('21.1.0', '22.8.0'), 'utf-8')
        self.seen[TV] = ['22.8.0', False]
        (self.data / 'made_anew.json').write_text('{"%s": 1}' % TV)         # (it came at a start that was cut off, and Kodi has found a newer one since)
        self.run_it()
        self.assertEqual(self.seen[TV], ['22.8.0', True])


class Device(unittest.TestCase):
    def test_the_names_are_those_of_kodi_s_repository(self):
        for windows, bits, name in ((True, 8, 'windows-x86_64'), (True, 4, 'windows-i686'), (False, 8, 'android-aarch64'), (False, 4, 'android-armv7')):
            kodi = types.SimpleNamespace(LOGINFO=1, getCondVisibility=lambda what: windows and what == 'System.Platform.Windows')
            libs = mock.MagicMock()
            it = load('made_anew', {'xbmc': kodi, 'xbmcgui': libs, 'xbmcvfs': libs, 'xbmcaddon': libs, 'resources': libs, 'resources.libs': libs, 'resources.libs.common': libs,
                                    'resources.libs.common.config': libs, 'resources.libs.patches': libs})
            with mock.patch.object(it, 'struct', types.SimpleNamespace(calcsize=lambda what: bits)):
                self.assertEqual(it.device(), name)


class WhoWasSwitchedOff(unittest.TestCase):
    def test_what_was_off_in_the_older_build_stays_away(self):
        moving = load('moving', {'xbmc': mock.Mock()})
        with tempfile.TemporaryDirectory() as room:
            self.assertEqual(moving.switched_on(room, [TV, HELPER]), [TV, HELPER])
            folder = Path(room, 'userdata/Database')
            folder.mkdir(parents=True)
            (folder / 'Addons27.db').write_bytes(b'not one')
            base = sqlite3.connect(str(folder / 'Addons33.db'))
            base.execute('CREATE TABLE installed (addonID TEXT, enabled INT)')
            base.executemany('INSERT INTO installed VALUES (?,?)', [(TV, 0), (HELPER, 1)])
            base.commit()
            base.close()
            self.assertEqual(moving.switched_on(room, [TV, HELPER, RTMP]), [HELPER, RTMP])
            base = sqlite3.connect(str(folder / 'Addons34.db'))
            base.execute('CREATE TABLE installed (addonID TEXT, enabled INT, disabledReason INT)')
            base.executemany('INSERT INTO installed VALUES (?,?,?)', [(TV, 0, 2), (HELPER, 0, 1), (RTMP, 1, 0)])      # (2: Kodi 22 was once opened on that folder)
            base.commit()
            base.close()
            self.assertEqual(moving.switched_on(room, [TV, HELPER, RTMP]), [TV, RTMP])


if __name__ == '__main__':
    unittest.main()
