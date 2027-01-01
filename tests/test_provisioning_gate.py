"""Safety gates for migrating an installed build and certifying a fresh one."""

import ast
import json
import io
import os
import tempfile
import types
import unittest
import sys
from pathlib import Path
from unittest.mock import patch

import povil_place_for_tests


ROOT = Path(__file__).resolve().parents[1]


def _load_function(path, name, globals_dict, class_name=None):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = tree.body
    if class_name:
        nodes = next(n for n in nodes if isinstance(n, ast.ClassDef)
                     and n.name == class_name).body
    fn = next(n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == name)
    module = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    namespace = dict(globals_dict)
    namespace.setdefault("youtube_platform", types.SimpleNamespace(eligible=list))
    namespace.setdefault('povil_place', povil_place_for_tests.for_scope(namespace))
    exec(compile(module, str(path), 'exec'), namespace)
    return namespace[name]


class ProvisioningGateTests(unittest.TestCase):
    def test_native_fallback_confirms_only_exact_install_modal_in_correct_window(self):
        calls = []
        labels = {24076: 'Add-on installation', 24100: 'This feature requires an add-on:',
                  24101: 'Download this add-on?'}
        heading = ['Add-on installation']
        body = ['This feature requires an add-on:\nYouTube\nDownload this add-on?']
        dialog = [10100]
        fn = _load_function(ROOT / 'plugin.program.kodipovilwizard/resources/libs/modular_updater.py',
            '_confirm_native_install', {'xbmc': types.SimpleNamespace(
                getInfoLabel=lambda key: body[0] if key == 'Control.GetLabel(9)' else heading[0], getLocalizedString=lambda key: labels[key],
                executebuiltin=calls.append), 'xbmcgui': types.SimpleNamespace(
                getCurrentWindowDialogId=lambda: dialog[0], Window=lambda _id:
                types.SimpleNamespace(getControl=lambda _i: types.SimpleNamespace(getText=lambda: body[0])))},
            class_name='ModularUpdater')
        self.assertTrue(fn()); self.assertEqual(calls, ['SendClick(10100,11)'])
        for other_heading, other_body, other_dialog in (
                ('Skin', 'Keep this skin?', 10100),
                ('Add-on installation', 'Allow unknown sources?', 10100),
                ('Security warning', body[0], 10100),
                ('Add-on installation', body[0], 10101)):
            heading[0], body[0], dialog[0] = other_heading, other_body, other_dialog
            self.assertFalse(fn())
        self.assertEqual(calls, ['SendClick(10100,11)'])

    def test_background_zip_download_is_atomic_and_size_bounded(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        fn = _load_function(path, '_download_background_zip', {
            'CONFIG': types.SimpleNamespace(USER_AGENT='Kodi POV IL QA'),
            'xbmc': types.SimpleNamespace(Monitor=lambda: types.SimpleNamespace(
                abortRequested=lambda: False)), 'os': os},
            class_name='ModularUpdater')

        def response(data):
            stream = io.BytesIO(data)
            stream.status = 200
            return stream

        with tempfile.TemporaryDirectory() as directory:
            target = str(Path(directory) / 'addon.zip')
            Path(target).write_bytes(b'previous')
            opener = types.SimpleNamespace(open=lambda *_a, **_kw: response(b'new'))
            with patch('urllib.request.build_opener', return_value=opener):
                with self.assertRaisesRegex(IOError, 'size mismatch'):
                    fn('https://example.invalid/addon.zip', target, {'size': 4})
                self.assertEqual(Path(target).read_bytes(), b'previous')
                self.assertFalse(Path(target + '.part').exists())
                fn('https://example.invalid/addon.zip', target, {'size': 3})
            self.assertEqual(Path(target).read_bytes(), b'new')

    def test_legacy_build_does_not_need_new_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for addon_id in ('service.subtitles.kodipovilai', 'plugin.video.pov'):
                addon_xml = root / addon_id / 'addon.xml'
                addon_xml.parent.mkdir()
                addon_xml.write_text('<addon/>', encoding='utf-8')
            state = {'buildname': 'Kodi POV IL', 'installed': 'true'}
            config = types.SimpleNamespace(
                ADDONS=str(root), USERDATA=str(root),
                get_setting=lambda key: state.get(key, ''))
            fn = _load_function(ROOT / 'plugin.program.kodipovilwizard' / 'startup.py',
                                '_is_existing_pre_modular_build',
                                {'CONFIG': config, 'os': os})
            self.assertTrue(fn())
            (root / 'plugin.video.pov' / 'addon.xml').unlink()
            self.assertFalse(fn())
            (root / 'plugin.video.pov' / 'addon.xml').write_text('<addon/>')
            state['installed'] = ''
            self.assertFalse(fn())
            (root / 'kodipovil.legacy_migration').write_text('bridge')
            self.assertTrue(fn())
            (root / 'service.subtitles.kodipovilai' / 'addon.xml').unlink()
            self.assertFalse(fn())

    def test_fresh_marker_requires_every_addon_and_config(self):
        versions = {'plugin.video.pov': '6.09.05',
                    'service.subtitles.kodipovilai': '0.3.15'}
        state = {'config_applied_version': '2.0.7'}
        messages = []
        config = types.SimpleNamespace(get_setting=lambda key: state.get(key, ''))
        logging = types.SimpleNamespace(log=lambda message, **kw: messages.append(message))
        native_present = {'plugin.video.pov': True, 'plugin.video.idanplus': True,
                          'skin.povil.onyx': True, 'script.fentastic.helper': True}
        xbmc = types.SimpleNamespace(
            LOGERROR=4, LOGINFO=1,
            getCondVisibility=lambda condition: native_present.get(
                condition.removeprefix('System.HasAddon(').removesuffix(')'), False))
        fn = _load_function(
            ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
            / 'modular_updater.py', '_fresh_install_complete',
            {'CONFIG': config, 'logging': logging, 'xbmc': xbmc},
            class_name='ModularUpdater')
        updater = types.SimpleNamespace(
            get_local_version=lambda aid: versions.get(aid),
            _version_tuple=lambda ver: tuple(int(part) for part in ver.split('.')),
            ON_DEMAND_SKINS=frozenset(('skin.povil.onyx',)),
            OPTIONAL_SKINS=frozenset(),
            _pending_addon_receipt=lambda _aid: False,
            _service_staged_for_restart=lambda *_a: False,
            CORE_PROVISION_IDS=('plugin.video.pov', 'plugin.video.idanplus'))
        manifest = {'addons': {aid: {'version': ver} for aid, ver in versions.items()},
                    'config': {'config_version': '2.0.7'}}
        manifest['addons']['skin.povil.onyx'] = {'version': '1.0.11'}
        # Onyx is optional: published but not installed never blocks a fresh install
        manifest['addons']['skin.povil.onyx'] = {'version': '1.0.0'}
        self.assertFalse(fn(updater, manifest), 'missing default skin must block completion')
        versions['skin.povil.onyx'] = '1.0.11'
        self.assertTrue(fn(updater, manifest))
        native_present['plugin.video.idanplus'] = False
        self.assertFalse(fn(updater, manifest), 'missing native core must block completion')
        native_present['plugin.video.idanplus'] = True
        versions['plugin.video.pov'] = '6.09.04'
        self.assertFalse(fn(updater, manifest))
        versions['plugin.video.pov'] = '6.09.05'
        state['config_applied_version'] = ''
        self.assertFalse(fn(updater, manifest))
        self.assertTrue(any('incomplete' in message for message in messages))

    def test_fresh_queue_installs_the_default_skin(self):
        config = types.SimpleNamespace(USER_AGENT='Kodi POV IL QA')
        logs = types.SimpleNamespace(log=lambda *_a, **_kw: None)
        xbmc = types.SimpleNamespace(LOGINFO=1)
        fn = _load_function(
            ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
            / 'modular_updater.py', 'run_update_check',
            {'CONFIG': config, 'logging': logs, 'xbmc': xbmc},
            class_name='ModularUpdater')
        manifest = {'addons': {
            'plugin.program.kodipovilwizard': {'id': 'plugin.program.kodipovilwizard',
                                                'version': '0.4.3'},
            'service.subtitles.kodipovilai': {'id': 'service.subtitles.kodipovilai',
                                              'version': '0.3.18'},
            'skin.povil.onyx': {'id': 'skin.povil.onyx', 'version': '1.0.11'},
            # optional: a fresh install never downloads it (Switch Skin does)
            'skin.povil.onyx': {'id': 'skin.povil.onyx', 'version': '1.0.0'}},
            'config': {'config_version': '2.0.7'}}
        seen = []
        updater = types.SimpleNamespace(
            _load_manifest=lambda: manifest,
            get_local_version=lambda _id: None,
            _on_disk=lambda _id: False,
            ON_DEMAND_SKINS=frozenset(('skin.povil.onyx',)),
            OPTIONAL_SKINS=frozenset(),
            _pending_addon_receipt=lambda _aid: False,
            _standalone_service_on_disk=lambda: False,
            _complete_pending_service_handoff=lambda: False,
            install_missing=True, fresh=True,
            _record_build_identity=lambda _manifest: True,
            _config_pending=lambda _manifest: True,
            execute_updates=lambda queue: seen.extend(queue) or True)
        self.assertTrue(fn(updater))
        self.assertEqual([item['id'] for item in seen],
                         ['plugin.program.kodipovilwizard',
                          'service.subtitles.kodipovilai', 'skin.povil.onyx'])
        # No old service exists. The conservative unknown-addon probe must
        # never prevent an initial installation (real Kodi returns an error).
        updater._runtime_addon_enabled = lambda _aid: True
        updater._service_handoff_ready = lambda: False
        # Legacy (or versionless) live service: the gate stays shut.
        updater._service_update_allowed = lambda: False
        seen.clear()
        self.assertTrue(fn(updater))
        self.assertIn('service.subtitles.kodipovilai', [item['id'] for item in seen])
        # A manually requested fresh provisioning on an existing profile still
        # protects its live service, regardless of the fresh flag.
        updater.get_local_version = lambda aid: ('0.2.566' if aid.startswith('service.') else None)
        updater._on_disk = lambda aid: aid == 'service.subtitles.kodipovilai'
        updater._version_tuple = lambda ver: tuple(map(int, ver.split('.')))
        xbmc.LOGWARNING = 2
        seen.clear()
        self.assertTrue(fn(updater))
        self.assertNotIn('service.subtitles.kodipovilai', [item['id'] for item in seen])
        # Broken/versionless existing metadata is still an existing tree;
        # inability to parse its version cannot waive live-service protection.
        updater.get_local_version = lambda _aid: None
        seen.clear()
        self.assertTrue(fn(updater))
        self.assertNotIn('service.subtitles.kodipovilai', [item['id'] for item in seen])

    def test_legacy_pov_host_keeps_its_old_repair_service(self):
        fn = _load_function(
            ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
            / 'modular_updater.py', 'run_update_check',
            {'logging': types.SimpleNamespace(log=lambda *_a, **_k: None),
             'xbmc': types.SimpleNamespace(LOGINFO=1, LOGWARNING=2),
             'CONFIG': types.SimpleNamespace(ADDON_DATA='/tmp/qa', ADDON_ID='wizard'),
             'os': os},
            class_name='ModularUpdater')
        manifest = {'addons': {
            'service.subtitles.kodipovilai': {
                'id': 'service.subtitles.kodipovilai', 'version': '0.3.15'},
            'plugin.program.orderfavourites-hebrew': {
                'id': 'plugin.program.orderfavourites-hebrew', 'version': '1.4.5'}}}
        queued = []
        updater = types.SimpleNamespace(
            _load_manifest=lambda: manifest,
            get_local_version=lambda aid: ('0.2.566' if aid.startswith('service.')
                                           else '1.2.1'),
            _service_handoff_ready=lambda: False,
            _service_update_allowed=lambda: False,
            _runtime_addon_enabled=lambda _aid: True,
            _complete_pending_service_handoff=lambda: False,
            _standalone_service_on_disk=lambda: False,
            _version_tuple=lambda version: tuple(int(x) for x in version.split('.')),
            ON_DEMAND_SKINS=frozenset(), OPTIONAL_SKINS=frozenset(), background=True,
            _record_build_identity=lambda _manifest: False,
            _config_pending=lambda _manifest: False,
            execute_updates=lambda items: queued.extend(items) or True)
        resources = types.ModuleType('resources')
        libs = types.ModuleType('resources.libs')
        patch_engine = types.ModuleType('resources.libs.patch_engine')
        patch_engine.PatchEngine = lambda: types.SimpleNamespace(
            legacy_pov_host_present=lambda: True)
        receipt = types.ModuleType('resources.libs.addon_install_receipt')
        receipt.needs_retry = lambda *_args: False
        libs.addon_install_receipt = receipt
        with patch.dict(sys.modules, {
                'resources': resources, 'resources.libs': libs,
                'resources.libs.patch_engine': patch_engine,
                'resources.libs.addon_install_receipt': receipt}):
            self.assertTrue(fn(updater))
            self.assertEqual([item['id'] for item in queued],
                             ['plugin.program.orderfavourites-hebrew'])
            queued.clear()
            updater.get_local_version = lambda aid: manifest['addons'][aid]['version']
            receipt.needs_retry = lambda _data, aid: (
                aid == 'plugin.program.orderfavourites-hebrew')
            self.assertTrue(fn(updater))
            self.assertEqual([item['id'] for item in queued],
                             ['plugin.program.orderfavourites-hebrew'],
                             'same-version interrupted extraction must retry')
            queued.clear()
            updater.get_local_version = lambda aid: (
                None if aid == 'plugin.program.orderfavourites-hebrew'
                else manifest['addons'][aid]['version'])
            self.assertTrue(fn(updater))
            self.assertEqual([item['id'] for item in queued],
                             ['plugin.program.orderfavourites-hebrew'],
                             'missing addon.xml during interrupted extraction must retry')

    def test_modular_service_updates_without_legacy_migration(self):
        # A legacy (0.2.x) service owns repairs of a legacy-edited POV and
        # waits for the clean-host migration; an already-modular service has
        # no such duty, and holding it back stranded migrated devices.
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        fn = _load_function(path, '_service_update_allowed', {},
                            class_name='ModularUpdater')

        def owner(local, ready):
            calls = []
            return types.SimpleNamespace(
                get_local_version=lambda _aid: local,
                _service_handoff_ready=lambda: calls.append(1) or ready), calls

        modular, calls = owner('0.3.24', False)
        self.assertTrue(fn(modular))
        self.assertEqual(calls, [])  # no patch-engine pass needed
        self.assertTrue(fn(owner('0.3.29', False)[0]))
        self.assertFalse(fn(owner('0.2.566', False)[0]))
        self.assertTrue(fn(owner('0.2.566', True)[0]))
        self.assertFalse(fn(owner(None, False)[0]))
        self.assertFalse(fn(owner('garbage', False)[0]))

    def test_every_moransubs_gate_uses_the_same_decision(self):
        # Preparing, completing, the disabled-service branch and direct
        # replacement must agree; a prepared-but-never-completed handoff
        # makes the service yield on every boot.
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        tree = ast.parse(path.read_text(encoding='utf-8'))
        owners = []
        gates = 0
        for func in ast.walk(tree):
            if not isinstance(func, ast.FunctionDef):
                continue
            for node in ast.walk(func):
                if (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)):
                    if node.func.attr == '_service_handoff_ready':
                        owners.append(func.name)
                    elif (node.func.attr == '_service_update_allowed'
                          and func.name != '_service_update_allowed'):
                        gates += 1
        self.assertEqual(owners, ['_service_update_allowed'])
        self.assertGreaterEqual(gates, 4)

    def test_service_handoff_requires_all_active_patches(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        fn = _load_function(path, '_service_handoff_ready', {
            'logging': types.SimpleNamespace(log=lambda *_a, **_k: None),
            'xbmc': types.SimpleNamespace(LOGWARNING=2)},
            class_name='ModularUpdater')
        resources = types.ModuleType('resources')
        libs = types.ModuleType('resources.libs')
        patch_engine = types.ModuleType('resources.libs.patch_engine')
        state = {'stats': {
            'skipped_current': 70, 'anchor_missing': 0, 'failed': 0,
            'missing': 0, 'malformed': 0}}
        patch_engine.PatchEngine = lambda: types.SimpleNamespace(
            run=lambda: state['stats'])
        with patch.dict(sys.modules, {
                'resources': resources, 'resources.libs': libs,
                'resources.libs.patch_engine': patch_engine}):
            self.assertTrue(fn())
            state['stats'] = dict(state['stats'], anchor_missing=1)
            self.assertFalse(fn())
            state['stats'] = dict(state['stats'], anchor_missing=0,
                                  legacy_host_deferred=1)
            self.assertFalse(fn())

    def test_live_service_must_be_proven_disabled_before_swap(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        replies = [
            '{"result":{"addon":{"addonid":"service.subtitles.kodipovilai",'
            '"enabled":false}}}',
            '{"result":{"addon":{"addonid":"service.subtitles.kodipovilai",'
            '"enabled":true}}}',
            '{"error":{"code":-32602}}',
        ]
        xbmc = types.SimpleNamespace(executeJSONRPC=lambda _body: replies.pop(0))
        fn = _load_function(path, '_runtime_addon_enabled',
                            {'json': json, 'xbmc': xbmc}, class_name='ModularUpdater')
        self.assertFalse(fn('service.subtitles.kodipovilai'))
        self.assertTrue(fn('service.subtitles.kodipovilai'))
        self.assertTrue(fn('service.subtitles.kodipovilai'))

    def test_manual_update_never_sends_existing_service_to_in_place_installer(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        fn = _load_function(path, 'execute_updates', {
            'CONFIG': types.SimpleNamespace(PACKAGES='unused', ADDONTITLE='QA'),
            'tools': types.SimpleNamespace(ensure_folders=lambda _path: None),
            'logging': types.SimpleNamespace(log=lambda *_a, **_k: None),
            'xbmc': types.SimpleNamespace(LOGINFO=1, LOGWARNING=2,
                                           executebuiltin=lambda *_a: None),
        }, class_name='ModularUpdater')
        seen = []
        modules = {name: types.ModuleType(name) for name in (
            'resources', 'resources.libs', 'resources.libs.config_apply')}
        modules['resources.libs.config_apply'].apply_config_pack = (
            lambda *_a, **_k: seen.append('config') or {'skin_touched': False})
        modules['resources.libs'].config_apply = modules['resources.libs.config_apply']
        updater = types.SimpleNamespace(
            background=False, fresh=False, _manifest={'config': {}}, _finish_loaded_skin_swap=lambda done: None,
            _missing_native=[],
            _runtime_addon_enabled=lambda _aid: seen.append('runtime') or True,
            _service_handoff_ready=lambda: seen.append('patches') or True)
        with patch.dict(sys.modules, modules):
            self.assertTrue(fn(updater, [
                {'id': 'service.subtitles.kodipovilai', 'version': '0.3.15'}]))
        self.assertEqual(seen, ['config'])

    def test_our_subtitles_come_back_where_they_are_gone_altogether(self):
        """1 Jan 2027: Kodi knows nothing of an add-on that is not there, which counted as "it runs": refused at every start, for good."""
        path = ROOT / 'plugin.program.kodipovilwizard/resources/libs/modular_updater.py'
        ident = 'service.subtitles.kodipovilai'

        class Enough(Exception):
            pass

        def stop(_path):
            raise Enough()
        for on_disk, runs, allowed, refused in ((False, True, True, False), (False, True, False, True), (True, True, True, True), (True, False, True, False)):
            told = []
            fn = _load_function(path, 'execute_updates', {
                'CONFIG': types.SimpleNamespace(PACKAGES='unused'), 'tools': types.SimpleNamespace(ensure_folders=stop),
                'logging': types.SimpleNamespace(log=lambda text, **_k: told.append(text)), 'xbmc': types.SimpleNamespace(LOGINFO=1, LOGWARNING=2)},
                class_name='ModularUpdater')
            updater = types.SimpleNamespace(background=True, fresh=False, _on_disk=lambda _aid: on_disk, _runtime_addon_enabled=lambda _aid: runs,
                                            _service_update_allowed=lambda: allowed)
            with self.assertRaises(Enough):
                fn(updater, [{'id': ident}])
            self.assertEqual(any('Refusing' in text for text in told), refused, (on_disk, runs, allowed))

    def test_offline_boot_does_not_fetch_manifest_twice(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        logs = types.SimpleNamespace(log=lambda *_a, **_kw: None)
        xbmc = types.SimpleNamespace(LOGINFO=1)
        globals_dict = {'logging': logs, 'xbmc': xbmc}
        check = _load_function(path, 'run_update_check', globals_dict,
                               class_name='ModularUpdater')
        heal = _load_function(path, 'heal_missing_addons', globals_dict,
                              class_name='ModularUpdater')
        calls = []
        updater = types.SimpleNamespace(
            background=True,
            _complete_pending_service_handoff=lambda: False,
            _load_manifest=lambda: calls.append('fetch') or None)
        self.assertFalse(check(updater))
        heal(updater)
        self.assertEqual(calls, ['fetch'])

    def test_after_a_robbery_everything_comes_back_in_one_start(self):
        """1 Jan 2027: POV, our subtitles and certifi were gone. The subtitles wait for POV's hooks, and waited for the next start."""
        path = ROOT / 'plugin.program.kodipovilwizard/resources/libs/modular_updater.py'
        pov, subtitles, other = 'plugin.video.pov', 'service.subtitles.kodipovilai', 'plugin.program.x'
        for comes in (True, False):
            disk, done, lost = set(), [], ['script.module.certifi']
            xbmc = types.SimpleNamespace(LOGERROR=4, LOGWARNING=2, LOGINFO=1, executebuiltin=lambda order: None,
                                         getCondVisibility=lambda what: what.split('(')[1][:-1] in disk)
            headless = types.SimpleNamespace(lost_modules=lambda: lost, start_services=lambda idents: done.append(('started', idents)),
                                             HeadlessInstaller=lambda: types.SimpleNamespace(install=lambda ids: done.append(('modules', ids))))

            def updates(queue):
                came = [mod['id'] for mod in queue if mod['id'] != subtitles or pov in disk]
                disk.update(came)
                done.append(('laid in', came))

            def provisioning(ids=None):
                disk.update(ids or ([pov] if comes else []))
                done.append(('brought', ids))
            heal = _load_function(path, 'heal_missing_addons', {'logging': types.SimpleNamespace(log=lambda *_a, **_k: None), 'xbmc': xbmc},
                                  class_name='ModularUpdater')
            updater = types.SimpleNamespace(_manifest={'addons': {name: {'id': name} for name in (other, subtitles)}}, PROVISION_IDS=[pov],
                                            _on_disk=lambda ident: ident in disk, execute_updates=updates, post_install_provisioning=provisioning)
            with patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                                          'resources.libs.headless_installer': headless}):
                heal(updater)
            first = [('laid in', [other]), ('modules', lost), ('brought', None)]
            self.assertEqual(updater.brought, [pov] if comes else [])
            self.assertEqual(done, first + ([('laid in', [subtitles]), ('started', [pov, subtitles])] if comes else []))

    def test_manifest_fetch_is_bounded_and_single_request(self):
        calls = []
        logs = types.SimpleNamespace(log=lambda *_a, **_kw: None)
        xbmc = types.SimpleNamespace(LOGERROR=4, LOGINFO=1)
        config = types.SimpleNamespace(USER_AGENT='Kodi POV IL QA')
        fn = _load_function(
            ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
            / 'modular_updater.py', '_load_manifest',
            {'CONFIG': config, 'logging': logs, 'xbmc': xbmc, 'json': json},
            class_name='ModularUpdater')
        updater = types.SimpleNamespace(manifest_url='http://127.0.0.1/test')
        def respond(request, timeout):
            calls.append((request.full_url, timeout))
            return io.BytesIO(b'{"addons":{},"config":{}}')
        opener = types.SimpleNamespace(open=respond)
        with patch('urllib.request.build_opener', return_value=opener) as make_opener:
            self.assertEqual(fn(updater), {'addons': {}, 'config': {}})
        self.assertEqual(len(make_opener.call_args.args), 1)
        self.assertEqual(make_opener.call_args.args[0].proxies, {})
        self.assertEqual(calls, [('http://127.0.0.1/test', 8)])

    def test_phase_two_resolver_failure_still_reaches_native_fallback(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        attempted = []
        present = {'core.one': True, 'core.two': False}
        xbmc = types.SimpleNamespace(
            LOGINFO=1, LOGERROR=4, LOGWARNING=2,
            Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=lambda _n: False),
            getCondVisibility=lambda condition: present.get(
                condition.removeprefix('System.HasAddon(').removesuffix(')'), False))
        xbmcgui = types.SimpleNamespace(DialogProgressBG=lambda: types.SimpleNamespace(
            create=lambda *_a: None, close=lambda: None))
        logs = types.SimpleNamespace(log=lambda *_a, **_kw: None)
        config = types.SimpleNamespace(PACKAGES='unused', ADDONTITLE='test')
        tools = types.SimpleNamespace(ensure_folders=lambda _path: None)

        class Dialog:
            def append_to_queue(self, _jobs): pass
            def wait_for_queue_empty(self): pass
            def pause_for_resolution(self): pass
            def remove_resolution_pause(self): pass
            def mark_all_jobs_added(self): pass
            def get_installed(self): return []

        def run_install_manager(orchestrator_func):
            orchestrator_func(Dialog())
            return []

        modules = {name: types.ModuleType(name) for name in (
            'resources', 'resources.libs', 'resources.libs.gui',
            'resources.libs.gui.install_manager',
            'resources.libs.config_apply')}
        modules['resources.libs.gui.install_manager'].run_install_manager = run_install_manager
        modules['resources.libs.config_apply'].apply_config_pack = (
            lambda *_a, **_kw: {'skin_touched': False})
        modules['resources.libs'].config_apply = modules['resources.libs.config_apply']
        fn = _load_function(path, 'execute_updates',
                            {'CONFIG': config, 'tools': tools, 'logging': logs,
                             'xbmc': xbmc, 'xbmcgui': xbmcgui},
                            class_name='ModularUpdater')
        updater = types.SimpleNamespace(
            fresh=True, background=False, _finish_loaded_skin_swap=lambda done: None, PROVISION_IDS=('core.one', 'core.two'),
            _manifest={'addons': {}, 'config': {}},
            _config_pending=lambda _manifest: False,
            _resolve_phase_two_bounded=lambda: (_ for _ in ()).throw(
                RuntimeError('repository unavailable')),
            _native_install_fallback=lambda ids, per_addon_timeout, progress=None:
                attempted.append((ids, per_addon_timeout)),
            _fresh_install_complete=lambda _manifest: False,
            CORE_PROVISION_IDS=(), _enable_addon=lambda _aid: None)
        with patch.dict(sys.modules, modules):
            self.assertFalse(fn(updater, []))
        self.assertEqual(attempted, [(['core.two'], 60)])
        # Resolution can succeed while the actual core download fails. It
        # must still reach the native recovery path in the same install.
        attempted.clear()
        updater.CORE_PROVISION_IDS = ('core.one', 'core.two')
        updater._resolve_phase_two_bounded = lambda: ([], [])
        with patch.dict(sys.modules, modules):
            self.assertFalse(fn(updater, []))
        self.assertEqual(attempted, [(['core.two'], 60)])

    def test_whoever_has_pressed_cancel_does_not_get_kodis_own_installer(self):
        """It is the last resort for what did not come: with windows of its own, and nothing there hears our "cancel"."""
        path = ROOT / 'plugin.program.kodipovilwizard/resources/libs/modular_updater.py'
        on, off = (lambda done, of: True), (lambda done, of: False)
        for step, broken, asked in ((None, False, [['skin.x']]), (None, True, [['skin.x']]), (lambda done, of: None, False, [['skin.x']]), (on, False, [['skin.x']]),
                                    (off, False, []), (on, True, [])):         # (broken: its package did not come. Kodi has the same line)
            native, started = [], []
            xbmc = types.SimpleNamespace(LOGINFO=1, LOGERROR=4, LOGWARNING=2, executebuiltin=lambda _command: None, getCondVisibility=lambda _what: False,
                                         Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=lambda _n: False))
            headless = types.ModuleType('resources.libs.headless_installer')
            headless.HeadlessInstaller = lambda: types.SimpleNamespace(install=lambda ids: ([], list(ids)), broken=broken)
            headless.start_services = started.append
            fn = _load_function(path, 'post_install_provisioning', {'logging': types.SimpleNamespace(log=lambda *_a, **_kw: None)}, class_name='ModularUpdater')
            updater = types.SimpleNamespace(PROVISION_IDS=(), _native_install_fallback=lambda ids, _timeout, step: native.append(ids))
            with patch.dict(sys.modules, {'xbmc': xbmc, 'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                                          'resources.libs.headless_installer': headless}):
                self.assertFalse(fn(updater, ids=['skin.x'], step=step))
            self.assertEqual((native, started), (asked, [[]]))

    def test_kodis_own_installer_hears_cancel_too_and_is_not_waited_for_when_it_does_nothing(self):
        path = ROOT / 'plugin.program.kodipovilwizard/resources/libs/modular_updater.py'
        import time as real
        for step, moves, there, ends in ((lambda clock: clock < 9, 0, 0, (9, 12)), (lambda clock: True, 0, 0, (45, 55)), (lambda clock: True, 100, 0, (145, 155)),
                                         (lambda clock: True, 999, 0, (240, 245)), (lambda clock: True, 0, 30, (30, 35)), (None, 0, 0, (240, 245)), (None, 0, 30, (30, 35))):
            clock, asked = [0.], []

            def wait(seconds):
                if seconds < 1:                 # (the thread that answers Kodi's question)
                    real.sleep(.001)
                else:
                    clock[0] += seconds
                return False
            xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, executebuiltin=asked.append, getCondVisibility=lambda what: 'HasAddon' in what and 0 < there <= clock[0],
                                         Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=wait))
            fn = _load_function(path, '_native_install_fallback', {
                'logging': types.SimpleNamespace(log=lambda *_a, **_kw: None), 'youtube_platform': types.SimpleNamespace(eligible=list),
                'kodi_command': types.SimpleNamespace(finish=lambda command, seconds: asked.append((command, seconds)))}, class_name='ModularUpdater')
            updater = types.SimpleNamespace(_confirm_native_install=lambda: False, _traces=lambda: min(clock[0], moves))
            with patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': types.SimpleNamespace(), 'time': types.SimpleNamespace(time=lambda: clock[0])}):
                fn(updater, ['skin.x'], 240, step=step and (lambda done, of: step(clock[0])))
            self.assertTrue(ends[0] <= clock[0] <= ends[1], (clock, ends))
            self.assertEqual(asked, [('UpdateAddonRepos', 10 if step else 60), 'InstallAddon(skin.x)'])

    def test_phase_two_resolver_has_a_hard_deadline(self):
        path = (ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
                / 'modular_updater.py')
        fn = _load_function(path, '_resolve_phase_two_bounded', {},
                            class_name='ModularUpdater')
        module = types.ModuleType('resources.libs.headless_installer')

        class SlowResolver:
            def resolve_and_prepare(self, _ids):
                import time
                time.sleep(0.1)
                return [], []

        module.HeadlessInstaller = SlowResolver
        with patch.dict(sys.modules, {'resources': types.ModuleType('resources'),
                                      'resources.libs': types.ModuleType('resources.libs'),
                                      'resources.libs.headless_installer': module}):
            with self.assertRaises(TimeoutError):
                fn(types.SimpleNamespace(PROVISION_IDS=('core.one',)), timeout=0.01)


if __name__ == '__main__':
    unittest.main()
