# -*- coding: utf-8 -*-
"""The app speaks with the build of Kodi 21 beside it on Android (old_build.py): through a real line of this computer, and never at Kodi's own door."""
import ast
import importlib.util
import json
import os
import socket
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
OLD, NEW = 'org.xbmc.povi', 'org.xbmc.povb'


def load():
    spec = importlib.util.spec_from_file_location('old_build_for_tests', str(LIBS / 'old_build.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Kodi:
    """The other Kodi's door."""
    def __init__(self, version='0.5.131', package=OLD, window=10000, hears=''):
        self.version, self.package, self.window, self.hears, self.asked, self.before, self.pieces, self.ends = version, package, window, hears, [], b'', 0, 'Files.GetDirectory'
        self.profile = 'ראשי'
        self.door = socket.create_server(('127.0.0.1', 0))
        self.port = self.door.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def leave(self):
        """(On Linux a door that is closed while somebody waits behind it opens once more.)"""
        try:
            self.door.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.door.close()

    def serve(self):
        while True:
            try:
                line, _ = self.door.accept()
            except OSError:
                return
            with line:
                data = line.recv(65536)
                if not data:
                    continue
                asked = json.loads(data)
                self.asked.append((asked['method'], asked['params']))
                answer = self.answer(asked['method'], asked['params'])
                if answer is not None:
                    self.send(line, self.before + json.dumps(dict(answer, id=1, jsonrpc='2.0'), ensure_ascii=False).encode())
            if asked['method'] == self.ends:
                self.door.close()

    def send(self, line, data):
        for at in range(0, len(data), self.pieces or len(data)):
            line.sendall(data[at:at + (self.pieces or len(data))])
            time.sleep(.001 if self.pieces else 0)

    def answer(self, method, params):
        if method == 'Addons.GetAddonDetails':
            if self.version is None:
                return {'error': {'code': -32602, 'message': 'Invalid params.'}}
            return {'result': {'addon': {'addonid': params['addonid'], 'type': 'xbmc.python.script', 'version': self.version,
                                         'path': '/storage/emulated/0/Android/data/%s/files/.kodi/addons/%s' % (self.package, params['addonid'])}}}
        if method == 'GUI.GetProperties':
            return {'result': {'currentwindow': {'id': self.window, 'label': 'בית'}}} if self.window else {'error': {}}
        if method == 'XBMC.GetInfoLabels':
            return {'result': {label: self.hears for label in params['labels']}}
        if method == 'Profiles.GetProfiles':
            return {'result': {'limits': {'start': 0, 'end': 2, 'total': 2}, 'profiles': [{'label': 'ראשי'}, {'label': 'ילדים'}]}}
        if method == 'Profiles.GetCurrentProfile':
            return {'result': {'label': self.profile}} if self.profile else {'error': {}}
        return {'result': 'OK'}


class Files(unittest.TestCase):
    """The two give each other their files, where Android does not let one open what the other has laid into the Music folder."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.target = (Path(folder.name) / name for name in ('source', 'target'))
        self.source.write_bytes(os.urandom(3000000))
        self.talk, self.over, self.given = load(), threading.Event(), []
        with socket.create_server(('127.0.0.1', 0)) as free:
            self.port = free.getsockname()[1]

    def hands(self, word='0123456789abcdef'):
        gives = threading.Thread(target=self.talk.hand, args=(self.port, word, str(self.source), lambda: not self.over.is_set(), lambda: self.given.append(1)), daemon=True)
        gives.start()
        self.addCleanup(gives.join, 5)
        self.addCleanup(self.over.set)
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', self.port), 1).close()       # (and somebody who only knocks holds nobody up)
                return gives
            except OSError:
                time.sleep(.02)

    def test_the_whole_file_and_only_for_the_word(self):
        self.assertFalse(self.talk.fetch(self.port, '0123456789abcdef', str(self.target)), 'nobody is there')
        gives = self.hands()
        self.assertFalse(self.talk.fetch(self.port, 'f' * 16, str(self.target)))
        self.assertEqual((self.target.read_bytes(), self.given), (b'', []))
        for count in (1, 2):
            self.assertTrue(self.talk.fetch(self.port, '0123456789abcdef', str(self.target)))
            self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
            time.sleep(.1)
            self.assertEqual(len(self.given), count)
        self.assertFalse(self.talk.fetch(self.port, '0123456789abcdef', str(self.target), 1000000), 'more than it may be')
        with self.assertRaises(OSError):            # the port belongs to somebody
            self.talk.hand(self.port, 'x', str(self.source), lambda: True)
        begun = time.monotonic()
        self.over.set()
        gives.join(5)
        self.assertLess(time.monotonic() - begun, 2)
        self.assertFalse(gives.is_alive())

    def test_one_that_android_has_put_to_sleep_behind_its_open_door(self):
        with socket.create_server(('127.0.0.1', self.port)):
            begun = time.monotonic()
            self.assertFalse(self.talk.fetch(self.port, 'x', str(self.target)))
            self.assertLess(time.monotonic() - begun, 5)

    def test_a_file_that_is_gone(self):
        self.hands()
        self.source.unlink()
        self.assertFalse(self.talk.fetch(self.port, '0123456789abcdef', str(self.target)))
        self.assertEqual(self.given, [])


class Door(unittest.TestCase):
    def kodi(self, **how):
        kodi, talk = Kodi(**how), load()
        talk.PORT = kodi.port
        self.addCleanup(kodi.door.close)
        return kodi, talk

    def test_what_the_old_build_says(self):
        kodi, talk = self.kodi()
        self.assertEqual(talk.there(OLD), {'version': (0, 5, 131), 'window': 10000, 'hears': False, 'gives': ''})
        self.assertEqual([method for method, _ in kodi.asked], ['Addons.GetAddonDetails', 'GUI.GetProperties'], 'a label no old Wizard has named is not asked for')
        for version, hears, said in (('0.5.132', '1', True), ('0.5.132', '', False), ('0.6.0', '1', True), ('0.5.99', '1', False)):
            _, talk = self.kodi(version=version, hears=hears)
            self.assertEqual(talk.there(OLD)['hears'], said, version)
        _, talk = self.kodi(version='0.5.132', hears='0123456789abcdef:33000000')
        self.assertEqual((talk.there(OLD)['hears'], talk.there(OLD)['gives']), (True, '0123456789abcdef:33000000'))
        _, talk = self.kodi(window=0)
        self.assertEqual(talk.there(OLD)['window'], 0)

    def test_somebody_else_is_at_that_door(self):
        for how in ({'package': NEW}, {'package': 'org.xbmc.kodi'}, {'version': None}):
            _, talk = self.kodi(**how)
            self.assertIsNone(talk.there(OLD), how)
        _, talk = self.kodi(package='org.xbmc.kodi')
        self.assertTrue(talk.there('org.xbmc.kodi'))

    def test_nobody_is_there(self):
        kodi, talk = self.kodi()
        kodi.leave()
        begun = time.monotonic()
        self.assertEqual((talk.there(OLD), talk.listens(), talk.close(lambda seconds: None)), (None, False, True))
        self.assertLess(time.monotonic() - begun, 12)

    def test_news_come_through_the_same_line_and_in_pieces(self):
        kodi, talk = self.kodi()
        kodi.before = '{"jsonrpc":"2.0","method":"GUI.OnScreensaverDeactivated","params":{"data":"שלום"}}\n[1]{"id":7,"result":1}'.encode()
        for kodi.pieces in (0, 1, 7):
            self.assertEqual(talk.there(OLD)['version'], (0, 5, 131))

    def test_one_that_says_nothing_holds_nobody_up(self):
        kodi, talk = self.kodi()
        kodi.answer = lambda method, params: None
        begun = time.monotonic()
        self.assertIsNone(talk.call('JSONRPC.Ping', seconds=.5))
        with socket.create_server(('127.0.0.1', 0)) as mute:
            talk.PORT = mute.getsockname()[1]
            self.assertIsNone(talk.call('JSONRPC.Ping', seconds=.5))
        self.assertLess(time.monotonic() - begun, 6)

    def test_it_is_told_to_end(self):
        kodi, talk = self.kodi()
        waits = []
        self.assertTrue(talk.close(lambda seconds: (waits.append(seconds), time.sleep(.02))))
        self.assertEqual((kodi.asked[2:], waits[-1]), ([('Files.GetDirectory', {'directory': 'plugin://plugin.program.kodipovilwizard/?action=force_close'})], 2))
        kodi, talk = self.kodi()                    # a Wizard that does not do it: Kodi's own way out
        kodi.ends, waits = 'Application.Quit', []
        self.assertTrue(talk.close(lambda seconds: (waits.append(seconds), time.sleep(.02)), patience=3))
        self.assertEqual([method for method, _ in kodi.asked][2:], ['Files.GetDirectory', 'Application.Quit'])
        self.assertGreaterEqual(len(waits), 5)
        kodi, talk = self.kodi()
        kodi.ends, waits = None, []
        self.assertFalse(talk.close(waits.append, patience=3, most=5))
        self.assertEqual(waits, [1] * 5)

    def test_a_child_s_profile_ends_the_other_way(self):
        """There the Wizard shows a message for whoever stands before it, and Kodi answers nobody else until it is read."""
        for profile, order in (('ילדים', 'Application.Quit'), ('', 'Files.GetDirectory')):
            kodi, talk = self.kodi()
            kodi.profile, kodi.ends = profile, order
            self.assertTrue(talk.close(lambda seconds: time.sleep(.02)))
            self.assertEqual([method for method, _ in kodi.asked if not method.startswith('Profiles.')], [order])

    def test_the_wizard_still_knows_that_order(self):
        """At once and without a question, before it makes its menu."""
        router = (LIBS / 'common' / 'router.py').read_text('utf-8')
        at = router.index("if action == 'force_close':")
        self.assertIn('tools.kill_kodi(over=True)', router[at:at + 300])
        self.assertLess(at, router.index("if mode is None"))
        # and a child may leave Kodi: the line "יציאה" of every skin's menu leads here, and in a child's profile it only said that
        # the build is managed elsewhere
        asks = next(node.test for node in ast.walk(ast.parse(router)) if isinstance(node, ast.If) and 'active_policy' in ast.dump(node.test))
        refused = eval('lambda action, mode, profile_age_guard: ' + ast.unparse(asks))
        child, adult = (types.SimpleNamespace(active_policy=lambda policy=policy: policy) for policy in ({'age': 7}, None))
        self.assertEqual([refused(action, mode, who) for who in (child, adult) for action, mode in (('force_close', None), (None, None), (None, 'maint'), (None, 'profiles'))],
                         [False, True, True, False] + [False] * 4)

    def test_cancelled_while_it_ends(self):
        kodi, talk = self.kodi()
        kodi.ends = None

        def stop(seconds):
            raise KeyError('stop')
        self.assertRaises(KeyError, talk.close, stop)

    def test_the_app_and_the_old_build_mean_the_same_word(self):
        talk = load()
        named = (LIBS / 'common' / 'known_labels.py').read_text('utf-8')
        self.assertIn('Window(10000).Property(%s)' % talk.EAR, named.split(), 'Kodi 21 can fall over a label that nobody has named')
        self.assertIn('KODIS_DOOR, OWN_DOOR = %d, 9022' % talk.PORT, (LIBS / 'inside_dress.py').read_text('utf-8'))


if __name__ == '__main__':
    unittest.main()
