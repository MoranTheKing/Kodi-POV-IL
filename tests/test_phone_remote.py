"""Wizard 0.5.63 / Onyx 1.0.53: "הטלפון כשלט ומקלדת" -- the phone as the keyboard and the remote (phone_remote.py).

A small page on the home network, behind a new random token each start: what is typed there goes into Kodi's keyboard
(Input.SendText), its buttons are a remote. The server runs here against a stand-in Kodi, on this computer only.
"""
import importlib.util
import json
import pathlib
import re
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
XML = ROOT / 'skin.povil.onyx/xml'


def load():
    spec = importlib.util.spec_from_file_location('povil_phone_under_test', WIZARD / 'resources/libs/phone_remote.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeKodi(object):
    def __init__(self, conds=(), labels=None):
        self.calls, self.conds, self.labels = [], set(conds), labels or {}

    def rpc(self, method, params):
        self.calls.append((method, params))

    def label(self, name):
        return self.labels.get(name, '')

    def cond(self, name):
        return name in self.conds


class Server(unittest.TestCase):
    def setUp(self):
        self.p = load()
        self.kodi = FakeKodi(conds={'Window.IsActive(virtualkeyboard)'},
                             labels={'Control.GetLabel(311)': 'חיפוש סרטים', 'Control.GetLabel(312).index(1)': 'מכת'})
        self.token = 'T0ken_abc-123'
        self.server, self.port, self.seen = self.p.serve(self.token, self.kodi, '127.0.0.1', range(18686, 18706))
        self.assertIsNotNone(self.server)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def url(self, path):
        return 'http://127.0.0.1:%d%s' % (self.port, path)

    def get(self, path):
        with urllib.request.urlopen(self.url(path), timeout=5) as r:
            return r.status, r.headers, r.read()

    def post(self, path, body):
        data = body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')
        req = urllib.request.Request(self.url(path), data=data, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def status(self, path):
        try:
            return self.get(path)[0]
        except urllib.error.HTTPError as e:
            return e.code

    def test_nothing_without_the_token(self):
        for path in ('/', '/state', '/x', '/T0ken_abc-12', '/T0ken_abc-1234', '/%s/state/x' % self.token, '/favicon.ico'):
            self.assertEqual(self.status(path), 404, path)
        self.assertEqual(self.post('/wrong/key', {'k': 'up'}), 404)
        self.assertEqual(self.kodi.calls, [])

    def test_the_page(self):
        code, headers, body = self.get('/' + self.token)
        page = body.decode('utf-8')
        self.assertEqual((code, headers['Content-Type'], headers['Cache-Control']), (200, 'text/html; charset=utf-8', 'no-store'))
        self.assertIn('dir="rtl"', page)
        self.assertNotRegex(page, r'(?:src|href)=["\']?https?://', 'nothing from outside the home network')
        # every button of the page is a key the server knows
        for key in re.findall(r'data-k="([a-z]+)"', page):
            self.assertIn(key, self.p.KEYS, key)

    def test_the_remote(self):
        for key in ('up', 'ok', 'back', 'playpause', 'volup'):
            self.assertEqual(self.post('/%s/key' % self.token, {'k': key}), 200)
        self.assertEqual(self.kodi.calls, [('Input.Up', {}), ('Input.Select', {}), ('Input.Back', {}),
                                           ('Input.ExecuteAction', {'action': 'playpause'}),
                                           ('Input.ExecuteAction', {'action': 'volumeup'})])
        self.assertEqual(self.post('/%s/key' % self.token, {'k': 'shutdown'}), 400, 'only the page\'s keys')
        self.assertEqual(self.post('/%s/key' % self.token, {'k': 'Input.Up'}), 400)
        self.assertNotIn('stop', self.p.KEYS, 'never a stop: a YouTube stream freezes Kodi when stopped from outside')

    def test_typing(self):
        self.assertEqual(self.post('/%s/text' % self.token, {'text': 'מכת המחץ', 'done': False}), 200)
        self.assertEqual(self.post('/%s/text' % self.token, {'text': 'מכת המחץ', 'done': True}), 200)
        self.assertEqual(self.post('/%s/text' % self.token, {'text': 'x' * 900, 'done': 'yes'}), 200)
        self.assertEqual(self.kodi.calls[0], ('Input.SendText', {'text': 'מכת המחץ', 'done': False}))
        self.assertEqual(self.kodi.calls[1], ('Input.SendText', {'text': 'מכת המחץ', 'done': True}))
        self.assertEqual(self.kodi.calls[2], ('Input.SendText', {'text': 'x' * self.p.MAX_TEXT, 'done': False}))

    def test_bad_requests(self):
        self.assertEqual(self.post('/%s/text' % self.token, b'not json'), 400)
        self.assertEqual(self.post('/%s/text' % self.token, b'[1, 2]'), 400)
        self.assertEqual(self.post('/%s/text' % self.token, b'{"text": "' + b'a' * 5000 + b'"}'), 413)
        self.assertEqual(self.kodi.calls, [])

    def test_the_state(self):
        code, _headers, body = self.get('/%s/state' % self.token)
        self.assertEqual(json.loads(body.decode('utf-8')),
                         {'keyboard': True, 'heading': 'חיפוש סרטים', 'text': 'מכת', 'title': '', 'paused': False})
        # a password's keyboard: its text never leaves the television
        self.kodi.conds.add('System.HasHiddenInput')
        self.assertEqual(json.loads(self.get('/%s/state' % self.token)[2].decode('utf-8'))['text'], '')

    def test_a_request_keeps_it_alive(self):
        self.seen[0] = 0
        self.post('/%s/key' % self.token, {'k': 'up'})
        self.assertGreater(self.seen[0], 0)

    def test_a_silent_connection_ends(self):
        """Reviewer, Dec 2026: a connection that sends nothing (or less than it promised) held its thread forever."""
        import socket
        import time
        self.assertEqual(self.p.REQUEST_TIMEOUT, 10)
        self.p.REQUEST_TIMEOUT = 1
        server, port, _seen = self.p.serve('x' * 16, FakeKodi(), '127.0.0.1', range(18720, 18740))
        try:
            idle = socket.create_connection(('127.0.0.1', port), timeout=5)
            short = socket.create_connection(('127.0.0.1', port), timeout=5)
            short.sendall(b'POST /' + b'x' * 16 + b'/text HTTP/1.1\r\nContent-Length: 100\r\n\r\nabcd')
            started = time.time()
            for sock in (idle, short):
                data = b''
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                sock.close()
            self.assertLess(time.time() - started, 4, 'both closed by the server after the timeout')
        finally:
            server.shutdown()
            server.server_close()
            self.p.REQUEST_TIMEOUT = 10

    def test_one_port_one_server(self):
        other, port, _seen = self.p.serve('x', FakeKodi(), '127.0.0.1', [self.port])
        self.assertEqual((other, port), (None, 0), 'the port in use is not taken twice')


class Parts(unittest.TestCase):
    def setUp(self):
        self.p = load()

    def test_what_is_playing(self):
        kodi = FakeKodi(conds={'Player.HasVideo', 'Player.Paused'},
                        labels={'VideoPlayer.Title': 'פרק 3', 'VideoPlayer.TVShowTitle': 'מכת המחץ'})
        s = self.p.state(kodi)
        self.assertEqual((s['keyboard'], s['title'], s['paused']), (False, 'מכת המחץ · פרק 3', True))
        kodi = FakeKodi(conds={'Player.HasVideo'}, labels={'VideoPlayer.Title': 'סהרורית'})
        self.assertEqual(self.p.state(kodi)['title'], 'סהרורית')

    def test_the_address(self):
        self.assertEqual(self.p.lan_ip('192.168.1.20'), '192.168.1.20')
        for bad in ('', 'Busy', '127.0.0.1', '0.0.0.0', '169.254.3.4', '300.1.1.1'):
            self.assertNotEqual(self.p.lan_ip(bad), bad, bad)

    def test_the_qr_with_the_wizards_own_segno(self):
        """The Wizard bundles an older segno (color/background, not dark/light): the QA Kodi's first start failed."""
        import sys
        import tempfile
        source = (WIZARD / 'resources/libs/phone_remote.py').read_text(encoding='utf-8')
        call = re.search(r'segno\.make_qr\(url, error=\'m\'\)\.save\(path, (.*)\)\n', source).group(1)
        sys.path.insert(0, str(WIZARD))
        try:
            import segno
            with tempfile.TemporaryDirectory() as folder:
                path = str(pathlib.Path(folder) / 'qr.png')
                eval("segno.make_qr('http://192.168.1.20:8686/abc', error='m').save(path, %s)" % call,
                     {'segno': segno, 'path': path})
                self.assertGreater(pathlib.Path(path).stat().st_size, 100)
        finally:
            sys.path.remove(str(WIZARD))
            sys.modules.pop('segno', None)

    def test_alive(self):
        class Home(object):
            def __init__(self, **props):
                self.props = {'povil.phone.%s' % k: v for k, v in props.items()}

            def getProperty(self, name):
                return self.props.get(name, '')
        self.assertTrue(self.p.alive(Home(id='a1', beat='100'), now=101))
        self.assertFalse(self.p.alive(Home(id='a1', beat='100'), now=200), 'no beat for a while: gone')
        self.assertFalse(self.p.alive(Home(id='a1', beat=''), now=200))
        self.assertFalse(self.p.alive(Home(id='a1', beat='x'), now=200))
        self.assertFalse(self.p.alive(Home(beat='100'), now=101), 'no id: none of ours')
        # asked to stop: a new start does not show its window (it waits for it to end, then starts its own)
        self.assertFalse(self.p.alive(Home(id='a1', beat='100', stop='a1'), now=101))
        self.assertTrue(self.p.alive(Home(id='b2', beat='100', stop='a1'), now=101), 'an older stop is not this one\'s')
        source = (WIZARD / 'resources/libs/phone_remote.py').read_text(encoding='utf-8')
        self.assertIn("if home.getProperty(PROP % 'id') == ident:", source, 'a remote clears only what is its own')
        self.assertNotIn("PROP % 'id', token", source, 'the id is not the secret')


class Skin(unittest.TestCase):
    def test_the_keyboard_button_and_card(self):
        keyboard = (XML / 'DialogKeyboard.xml').read_text(encoding='utf-8')
        button = re.search(r'<control type="button" id="3011" description="Phone keyboard">.*?</control>', keyboard, re.S).group(0)
        self.assertIn('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=phone_remote&amp;quiet=1)', button)
        self.assertIn('String.Contains(Window(home).Property(povil.wizard.modes),phone_remote)', button)
        self.assertIn('description="Phone keyboard card"', keyboard)
        self.assertIn('$INFO[Window(home).Property(povil.phone.qr)]', keyboard)
        # the last row still fits the keyboard (330 + 200 + 180 + 200 + 303 and four gaps of 5)
        import xml.etree.ElementTree as ET
        row = next(c for c in ET.fromstring(keyboard).iter('control') if c.findtext('description') == '5th Row')
        widths = [int(c.findtext('width')) for c in row.findall('control')]
        self.assertEqual(sum(widths) + int(row.findtext('itemgap')) * (len(widths) - 1), 1336)

    def test_the_window_and_the_tile(self):
        window = (XML / 'Custom_POVILPhone.xml').read_text(encoding='utf-8')
        self.assertIn('<window type="dialog" id="1171">', window)
        self.assertIn('$INFO[Window(home).Property(povil.phone.qr)]', window)
        self.assertIn('mode=phone_remote&amp;action=stop', window)
        self.assertEqual(load().WINDOW, 1171)
        home = (XML / 'Home.xml').read_text(encoding='utf-8')
        self.assertIn('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=phone_remote)', home)
        self.assertTrue((ROOT / 'skin.povil.onyx/media/povil/phone.png').is_file())

    def test_the_wizard_says_it_has_it(self):
        startup = (WIZARD / 'startup.py').read_text(encoding='utf-8')
        self.assertRegex(startup, r"'povil\.wizard\.modes', '[^']*\bphone_remote\b")
        self.assertIn("_query.get('mode') == 'phone_remote'", (WIZARD / 'default.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
