"""MoranSubs' Telegram connection works without DarkSubs (6 Dec 2026).

A viewer on a PC: "every time: cannot load the telethon component ... service.subtitles.All_Subs is missing". MoranSubs
took telethon and the Telegram app it connects as from DarkSubs, which the build left on purpose for MoranSubs; the
owner: "תדאג שזה יעבוד". QA Kodi (Windows) then showed a second fault: every Telegram step ended in "set_wakeup_fd
only works in main thread". Now: telethon from MoranSubs' own bundle, its own Telegram app, every step in a thread
of its own -- QA: "telethon=1.34.0 from MoranSubs | connected=True".
"""
import ast
import asyncio
import importlib.machinery
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
import zipfile
import zipimport
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / 'service.subtitles.kodipovilai/resources/lib/subs_engine/sources'
BUNDLE = ROOT / 'service.subtitles.kodipovilai/resources/lib/vendor/telethon_bundle.zip'
IMPL = SOURCES / 'telegram_impl.py'


def functions(path, names, namespace):
    """Run only the named top-level functions of a module (the module itself imports Kodi and telethon)."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


class Bundle(unittest.TestCase):
    def test_the_bundle_holds_the_four_libraries_and_their_licenses(self):
        with zipfile.ZipFile(BUNDLE) as bundle:
            names = set(bundle.namelist())
            version = bundle.read('telethon/version.py').decode('utf-8')
        self.assertIn("__version__ = '1.34.0'", version, 'the version DarkSubs runs in Kodi')
        for name in ('telethon/sync.py', 'telethon/tl/functions/messages.py', 'pyaes/__init__.py',
                     'pyasn1/__init__.py', 'rsa/__init__.py'):
            self.assertIn(name, names)
        self.assertEqual(sorted(n for n in names if n.startswith('licenses/')),
                         ['licenses/pyaes-MIT.txt', 'licenses/pyasn1-BSD-2-Clause.txt',
                          'licenses/rsa-Apache-2.0.txt', 'licenses/telethon-MIT.txt'])
        self.assertFalse([n for n in names if '__pycache__' in n or n.endswith('.pyc')])

    def test_python_imports_it_straight_from_the_zip(self):
        finder = zipimport.zipimporter(str(BUNDLE))
        for package in ('telethon', 'pyaes', 'pyasn1', 'rsa'):
            self.assertIsNotNone(finder.find_spec(package), package)

    def test_the_build_tool_pins_each_archive(self):
        tool = (ROOT / 'tools/build_telethon_bundle.py').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r"'[0-9a-f]{64}'", tool)), 4)

    def test_the_code_looks_in_the_bundle_first(self):
        source = IMPL.read_text(encoding='utf-8')
        self.assertIn("'vendor', 'telethon_bundle.zip'", source)
        self.assertLess(source.index('sys.path.insert(0, _TELETHON_PATH)'), source.index('from telethon.sync import'))
        self.assertNotRegex(source, r'(?m)^from telegram_api import', 'DarkSubs is not required to import')
        # the path the module computes is the bundle's
        here = SOURCES / 'telegram_impl.py'
        self.assertEqual(here.parent.parent.parent / 'vendor' / 'telethon_bundle.zip', BUNDLE)


class ExtractedOnce(unittest.TestCase):
    """Python keeps no bytecode for a zip's modules: the bundle is extracted once per version (reviewer, 0.3.118)."""
    def setUp(self):
        self.profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.profile, True)
        self.ns = functions(IMPL, {'_telethon_path'}, {'os': os, 'shutil': shutil, 'threading': threading, 'sys': sys,
                                                       '_TELETHON_BUNDLE': str(BUNDLE), '__profile__': self.profile})

    def test_extracted_once_and_imported_from_the_folder(self):
        stale = os.path.join(self.profile, 'telethon', '000000000000')
        os.makedirs(stale)
        path = self.ns['_telethon_path']()
        self.assertTrue(path.startswith(os.path.join(self.profile, 'telethon')), path)
        self.assertTrue(path.endswith('-%s-o%d' % (sys.implementation.cache_tag, sys.flags.optimize)), 'per Python')
        self.assertTrue(os.path.isfile(os.path.join(path, '.complete')))
        self.assertTrue(os.path.isfile(os.path.join(path, 'telethon', 'version.py')))
        # compiled here: Kodi sets PYTHONDONTWRITEBYTECODE, so Python would never cache it itself
        types_init = os.path.join(path, 'telethon', 'tl', 'types', '__init__.py')
        with open(importlib.util.cache_from_source(types_init), 'rb') as pyc:
            self.assertEqual(pyc.read(8)[4:8], b'\x03\x00\x00\x00', 'hash-checked pyc, as pyc_warm writes')
        self.assertFalse(os.path.exists(stale), "an earlier version's copy is removed")
        for package in ('telethon', 'pyaes', 'pyasn1', 'rsa'):
            self.assertIsNotNone(importlib.machinery.PathFinder.find_spec(package, [path]), package)
        marker = os.path.join(path, 'telethon', 'version.py')
        os.utime(marker, (1, 1))
        self.assertEqual(self.ns['_telethon_path'](), path)
        self.assertEqual(os.path.getmtime(marker), 1, 'not extracted again')

    def test_a_folder_without_its_mark_is_not_used(self):
        path = self.ns['_telethon_path']()
        os.remove(os.path.join(path, '.complete'))
        self.assertEqual(self.ns['_telethon_path'](), str(BUNDLE), 'held half folder: the zip this time')

    def test_anything_wrong_falls_back_to_the_zip(self):
        self.ns['_TELETHON_BUNDLE'] = os.path.join(self.profile, 'missing.zip')
        self.assertEqual(self.ns['_telethon_path'](), os.path.join(self.profile, 'missing.zip'))


class TelegramApp(unittest.TestCase):
    def namespace(self, own_id=0, own_hash='', darksubs=None):
        app = types.ModuleType('telegram_app')
        app.API_ID, app.API_HASH = own_id, own_hash
        sources = types.ModuleType('resources.lib.subs_engine.sources')
        sources.telegram_app = app
        modules = {'resources': types.ModuleType('resources'), 'resources.lib': types.ModuleType('resources.lib'),
                   'resources.lib.subs_engine': types.ModuleType('resources.lib.subs_engine'),
                   'resources.lib.subs_engine.sources': sources,
                   'resources.lib.subs_engine.sources.telegram_app': app,
                   'telegram_api': darksubs}
        namespace = functions(IMPL, {'_telegram_app'}, {'sys': sys, '_DARKSUBS_MODULES': '/nowhere'})
        return namespace, modules

    def test_moransubs_own_app_comes_first(self):
        darksubs = types.SimpleNamespace(api_id=1, api_hash='d', bot_token='b')
        namespace, modules = self.namespace(12345, 'h' * 32, darksubs)
        with mock.patch.dict(sys.modules, modules):
            self.assertEqual(namespace['_telegram_app'](), (12345, 'h' * 32, None))

    def test_darksubs_app_only_while_moransubs_has_none(self):
        darksubs = types.SimpleNamespace(api_id=1, api_hash='d', bot_token='b')
        namespace, modules = self.namespace(darksubs=darksubs)
        with mock.patch.dict(sys.modules, modules):
            self.assertEqual(namespace['_telegram_app'](), (1, 'd', 'b'))

    def test_no_app_at_all_is_none_not_an_import_error(self):
        namespace, modules = self.namespace()
        modules['telegram_api'] = None          # import fails
        with mock.patch.dict(sys.modules, modules):
            self.assertEqual(namespace['_telegram_app'](), (None, None, None))

    def test_moransubs_ships_its_own_app(self):
        # the app is the owner's: checked by shape only, and a failure prints neither value
        spec = importlib.util.spec_from_file_location('povil_telegram_app', SOURCES / 'telegram_app.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        self.assertTrue(isinstance(app.API_ID, int) and app.API_ID > 0, 'MoranSubs\' own Telegram app (my.telegram.org)')
        self.assertTrue(re.fullmatch(r'[0-9a-f]{32}', app.API_HASH or ''), 'its hash')

    def test_the_app_is_not_readable_in_the_code(self):
        source = (SOURCES / 'telegram_app.py').read_text(encoding='utf-8')
        self.assertFalse(re.search(r'[0-9a-f]{32}|\d{6,}', source), 'encoded only (tools/encode_telegram_app.py)')
        self.assertEqual(len(re.findall(r"(?m)^_APP = b'[A-Za-z0-9+/=]+'$", source)), 1)

    def test_the_standalone_ships_the_bundle(self):
        spec = importlib.util.spec_from_file_location('povil_standalone', ROOT / 'tools/build_standalone_moransubs.py')
        standalone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(standalone)
        for rel in ('resources/lib/vendor/telethon_bundle.zip', 'resources/lib/subs_engine/sources/telegram_app.py',
                    'resources/lib/subs_engine/sources/telegram_impl.py'):
            self.assertTrue(standalone.include(Path(rel)), rel)


class OwnThread(unittest.TestCase):
    def setUp(self):
        self.abort = False
        monitor = types.SimpleNamespace(abortRequested=lambda: self.abort)
        self.ns = functions(IMPL, {'_run'}, {'asyncio': asyncio, 'threading': threading,
                                              'xbmc': types.SimpleNamespace(Monitor=lambda: monitor),
                                              'log': types.SimpleNamespace(warning=lambda *a: None)})

    def test_a_step_runs_in_a_thread_of_its_own_and_gives_its_answer(self):
        async def step():
            return threading.current_thread().name
        self.assertEqual(self.ns['_run'](step()), 'MoranSubsTelegram')

    def test_its_error_reaches_the_caller(self):
        async def step():
            raise ValueError('flood')
        with self.assertRaises(ValueError):
            self.ns['_run'](step())

    def test_kodi_stopping_cancels_the_step(self):
        cancelled = []

        async def step():
            try:
                await asyncio.sleep(60)          # a flood wait
            except asyncio.CancelledError:
                cancelled.append(True)
                raise
        self.abort = True
        start = time.monotonic()
        self.assertIsNone(self.ns['_run'](step()))
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(cancelled, [True])
        self.assertFalse([t for t in threading.enumerate() if t.name == 'MoranSubsTelegram'])

    def test_every_step_but_the_download_thread_goes_through_it(self):
        source = IMPL.read_text(encoding='utf-8')
        calls = [line.strip() for line in source.splitlines() if 'asyncio.run(' in line and not line.strip().startswith('#')]
        self.assertEqual(calls, ["box['value'] = asyncio.run(step())",
                                 'asyncio.run(async_download_subtitle(telegram_message_file_id))'])
        self.assertIn('download_thread = threading.Thread(target=run_async_download_subtitle', source)


class NoBotNoPost(unittest.TestCase):
    def test_without_darksubs_bot_nothing_is_posted(self):
        source = IMPL.read_text(encoding='utf-8')
        body = source[source.index('def upload_subtitle_to_telegram'):]
        self.assertLess(body.index('if not bot_token:'), body.index('_run(async_search_subtitles'),
                        'no Telegram work at all without a bot (reviewer, 0.3.118)')
        self.assertLess(body.index('if not bot_token:'), body.index('requests.post(document'))

    def delegator(self, own_app, darksubs_file):
        app = types.ModuleType('telegram_app')
        app.API_ID, app.API_HASH = (5, 'h' * 32) if own_app else (0, '')
        sources = types.ModuleType('resources.lib.subs_engine.sources')
        sources.telegram_app = app
        engine = types.ModuleType('resources.lib.subs_engine')
        engine.log = types.SimpleNamespace(warning=lambda *a: None)
        modules = {'resources': types.ModuleType('resources'), 'resources.lib': types.ModuleType('resources.lib'),
                   'resources.lib.subs_engine': engine, 'resources.lib.subs_engine.sources': sources,
                   'resources.lib.subs_engine.sources.telegram_app': app,
                   'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: darksubs_file)}
        return modules

    def run_upload(self, own_app, darksubs_file):
        loads = []
        with mock.patch.dict(sys.modules, self.delegator(own_app, darksubs_file)):
            spec = importlib.util.spec_from_file_location('povil_telegram_upload', SOURCES / 'telegram.py')
            tg = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tg)
            impl = types.SimpleNamespace(upload_subtitle_to_telegram=lambda *a, **k: loads.append('posted'))
            with mock.patch.object(tg, '_load_impl', side_effect=lambda: loads.append('telethon') or impl):
                tg.upload_subtitle_to_telegram('a.srt', 'a.srt', '', 'x')
        return loads

    def test_the_download_does_not_even_load_telethon_without_a_bot(self):
        here = str(Path(__file__))                   # a file that exists: DarkSubs' telegram_api.py
        self.assertEqual(self.run_upload(own_app=True, darksubs_file=here), [], "MoranSubs' own app has no bot")
        self.assertEqual(self.run_upload(own_app=False, darksubs_file=here + '.missing'), [], 'no DarkSubs')
        self.assertEqual(self.run_upload(own_app=False, darksubs_file=here), ['telethon', 'posted'],
                         "DarkSubs' app and bot: as before")


class LoginWithoutApp(unittest.TestCase):
    def test_login_says_so_instead_of_failing(self):
        shown = []
        gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(ok=lambda *a: shown.append(a)))
        log = types.SimpleNamespace(warning=lambda *a: None)
        engine = types.ModuleType('resources.lib.subs_engine')
        engine.log = log
        with mock.patch.dict(sys.modules, {'xbmcgui': gui, 'resources': types.ModuleType('resources'),
                                           'resources.lib': types.ModuleType('resources.lib'),
                                           'resources.lib.subs_engine': engine}):
            spec = importlib.util.spec_from_file_location('povil_telegram_delegator', SOURCES / 'telegram.py')
            tg = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tg)
            impl = types.SimpleNamespace(api_id=None, api_hash=None,
                                         run_async_login_to_telegram=lambda: shown.append('login'))
            with mock.patch.object(tg, '_load_impl', return_value=impl):
                tg.login()
        self.assertNotIn('login', shown)
        self.assertIn('החיבור לטלגרם עוד לא זמין', shown[0][1])


if __name__ == '__main__':
    unittest.main()
