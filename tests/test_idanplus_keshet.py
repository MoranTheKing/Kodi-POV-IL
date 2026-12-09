"""Wizard 0.5.82: Keshet 12's episodes in Idan Plus 4.0.6 (patches/idanplus_keshet.py).

A viewer, 9 Dec 2026: Idan Plus "does not come up at all". In the QA Kodi 5 of 6 Keshet 12 episodes stopped at once
(Kodi: "Error creating demuxer"): Mako's AWS CDN no longer answers with an HLS playlist; Akamai does (6 of 6 played).
"""
import importlib.util
import io
import runpy
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(path, name, modules=None):
    with mock.patch.dict(sys.modules, modules or {}):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


ik = load(PATCHES / 'idanplus_keshet.py', 'povil_idanplus_keshet_under_test')


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener(body=None, error=None):
    seen = []

    def open_(req, timeout=None):
        seen.append((req.full_url, dict(req.header_items()), timeout))
        if error:
            raise error
        return Answer(body)
    open_.seen = seen
    return open_


class Order(unittest.TestCase):
    def test_akamai_first(self):
        self.assertEqual(ik.order(), ['AKAMAI', 'AWS'])
        self.assertEqual(ik.order(False), ['AKAMAI', 'AWS'])
        self.assertEqual(ik.order(True), ['AWS', 'AKAMAI'])          # Idan Plus's "switch CDN": the other one first


class Checked(unittest.TestCase):
    LINK = 'https://cdn.example.invalid/vod/master_720.m3u8?b=1&t=x'

    def test_an_hls_playlist_is_kept(self):
        for body in (b'#EXTM3U\n#EXT-X-VERSION:3\n', b'\xef\xbb\xbf#EXTM3U\n', b'\n  #EXTM3U\n'):
            o = opener(body)
            self.assertEqual(ik.checked(self.LINK, 'UA-155', opener=o), self.LINK)
        url, headers, timeout = o.seen[0]
        self.assertEqual((url, headers.get('User-agent'), timeout), (self.LINK, 'UA-155', 10))   # as Kodi asks: no cookies

    def test_a_kodi_header_suffix_is_not_requested(self):
        o = opener(b'#EXTM3U\n')
        self.assertEqual(ik.checked(self.LINK + '|User-Agent=x', 'UA', opener=o), self.LINK + '|User-Agent=x')
        self.assertEqual(o.seen[0][0], self.LINK)

    def test_what_aws_answers_now_sends_play_to_the_other_cdn(self):
        for body in (b'<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>', b'<html>403</html>', b''):
            self.assertIsNone(ik.checked(self.LINK, 'UA', opener=opener(body)), body)
        denied = urllib.error.HTTPError(self.LINK, 403, 'Forbidden', {}, None)
        self.assertIsNone(ik.checked(self.LINK, 'UA', opener=opener(error=denied)))

    def test_no_answer_keeps_the_link(self):
        for error in (TimeoutError('timed out'), urllib.error.URLError('no network'), OSError('reset')):
            self.assertEqual(ik.checked(self.LINK, 'UA', opener=opener(error=error)), self.LINK, error)

    def test_nothing_to_check(self):
        for link in (None, ''):
            self.assertEqual(ik.checked(link, 'UA', opener=opener(error=AssertionError('asked'))), link)

    def test_the_link_is_never_logged(self):
        lines = []
        xbmc = types.SimpleNamespace(LOGINFO=1, log=lambda text, level=0: lines.append(text))
        with mock.patch.dict(sys.modules, {'xbmc': xbmc}):
            ik.checked(self.LINK, 'UA', opener=opener(b'<html/>'))
            ik.checked(self.LINK, 'UA', opener=opener(error=urllib.error.HTTPError(self.LINK, 403, 'x', {}, None)))
            ik.checked(self.LINK, 'UA', opener=opener(error=TimeoutError()))
        self.assertEqual(len(lines), 3)
        self.assertFalse(any('example' in line or 'm3u8' in line for line in lines), lines)


# Idan Plus 4.0.6 resources/lib/keshet.py, the lines the hooks stand by
KESHET = (
    "UA155 = 'Mozilla/5.0 Chrome/155'\n"
    "def Play(url, swichCdn=False):\n"
    "\tcdns = ['AKAMAI', 'AWS'] if swichCdn else ['AWS', 'AKAMAI']\n"
    "\tused = cdns[0]\n"
    "\treturn cdns\n"
    "\n"
    "def GetLink(url, ticket, headers, session, quality, common):\n"
    "\tlink = common.GetStreams('{0}&{1}'.format(url, ticket) if '?' in url else '{0}?{1}'.format(url, ticket), "
    "headers=headers, session=session, quality=quality, strict=True)\n"
    "\treturn link, None\n")


class Hooks(unittest.TestCase):
    IDS = ('idanplus_keshet_cdn_order', 'idanplus_keshet_checked')

    def engine(self):
        logging = types.SimpleNamespace(log=lambda *a, **k: None)
        stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3),
                 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
                 'resources.libs.common': types.SimpleNamespace(logging=logging)}
        eng = load(ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py', 'povil_engine_keshet', stubs)
        return eng.PatchEngine.__new__(eng.PatchEngine)

    def patched(self, newline='\n'):
        e = self.engine()
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        text = KESHET.replace('\n', newline)
        for pid in self.IDS:
            p = cfg[pid]
            self.assertEqual((p['addon_id'], p['target_file'], p['optional']),
                             ('plugin.video.idanplus', 'resources/lib/keshet.py', True))
            text, _c, status = e._apply_single_patch(text, dict(p), newline)
            self.assertEqual(status, 'applied', pid)
            self.assertEqual(e._apply_single_patch(text, dict(p), newline)[2], 'skipped_current', pid)
        return text

    def test_the_hooks_run_in_keshet(self):
        for newline in ('\n', '\r\n'):
            text = self.patched(newline)
            scope = {}
            stubs = {'idanplus_keshet': ik, 'xbmcvfs': types.SimpleNamespace(translatePath=lambda value: '')}
            with mock.patch.dict(sys.modules, stubs), mock.patch.object(sys, 'path', list(sys.path)):
                exec(compile(text, 'keshet', 'exec'), scope)
                self.assertEqual(scope['Play']('x'), ['AKAMAI', 'AWS'])
                self.assertEqual(scope['Play']('x', swichCdn=True), ['AWS', 'AKAMAI'])
                common = types.SimpleNamespace(GetStreams=lambda *a, **k: 'https://cdn.example.invalid/v.m3u8?t=1')
                with mock.patch.object(ik, 'checked', side_effect=lambda link, ua: None if ua == "Mozilla/5.0 Chrome/155" else link):
                    self.assertEqual(scope['GetLink']('u', 't', {}, None, 'best', common), (None, None))


if __name__ == '__main__':
    unittest.main()
