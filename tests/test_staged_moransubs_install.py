"""A failed or interrupted MoranSubs OTA must leave a working old add-on."""

import importlib.util
import hashlib
import json
import tempfile
import sys
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import kodi_command_for_tests


SOURCE = (Path(__file__).resolve().parents[1] /
          'plugin.program.kodipovilwizard/resources/libs/staged_addon_install.py')
spec = importlib.util.spec_from_file_location('staged_addon_install', SOURCE)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
ADDON = 'service.subtitles.kodipovilai'


class StagedInstallTests(unittest.TestCase):
    def test_non_windows_uses_verified_reader_without_native_extract(self):
        fake = types.SimpleNamespace(
            getCondVisibility=lambda condition: False,
            executebuiltin=mock.Mock(side_effect=AssertionError('native Extract on Android')))
        self.bundle_with()
        with mock.patch.dict(sys.modules, xbmc=fake):
            self.assertEqual(self.install(), 2)
        fake.executebuiltin.assert_not_called()
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addons = Path(self.tmp.name) / 'addons'
        self.addons.mkdir()
        self.old = self.addons / ADDON
        self.old.mkdir()
        (self.old / 'addon.xml').write_text(
            '<addon id="%s" version="0.2.566" />' % ADDON, encoding='utf-8')
        (self.old / 'old.py').write_text('old code', encoding='utf-8')
        packages = Path(self.tmp.name) / 'userdata/ota-packages'
        packages.mkdir(parents=True)
        self.bundle = packages / (ADDON + '_update.zip')

    def tearDown(self):
        self.tmp.cleanup()

    def bundle_with(self, payload=None, addon_id=ADDON):
        if payload is None:
            payload = {'addon.xml': '<addon id="%s" version="0.3.15" />' % addon_id,
                       'service.py': 'new code'}
        with zipfile.ZipFile(self.bundle, 'w', zipfile.ZIP_STORED) as archive:
            for rel, data in payload.items():
                archive.writestr(addon_id + '/' + rel, data)

    def install(self):
        digest = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        return installer.install(self.bundle, self.addons, ADDON, '0.3.15', digest)

    def test_full_swap_and_recovery_are_idempotent(self):
        self.bundle_with()
        self.assertEqual(self.install(), 2)
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')
        self.assertFalse((self.old / 'old.py').exists())
        installer.recover(self.addons, self.bundle, ADDON)
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def test_bad_package_does_not_change_old_addon(self):
        self.bundle_with(addon_id='wrong.addon')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual((self.old / 'old.py').read_text(), 'old code')

    def test_wrong_digest_or_unsupported_compression_keeps_old_addon(self):
        self.bundle_with()
        with self.assertRaises(ValueError):
            installer.install(self.bundle, self.addons, ADDON, '0.3.15', '0' * 64)
        with zipfile.ZipFile(self.bundle, 'w', zipfile.ZIP_BZIP2) as archive:
            archive.writestr(ADDON + '/addon.xml',
                             '<addon id="%s" version="0.3.15" />' % ADDON)
            archive.writestr(ADDON + '/service.py', 'new code')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual((self.old / 'old.py').read_text(), 'old code')

    def test_deflated_package_swaps_atomically(self):
        with zipfile.ZipFile(self.bundle, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(ADDON + '/addon.xml',
                             '<addon id="%s" version="0.3.15" />' % ADDON)
            archive.writestr(ADDON + '/service.py', 'new code')
        self.assertEqual(self.install(), 2)
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def test_prepared_package_survives_reboot_without_touching_old_service(self):
        self.bundle_with()
        digest = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        self.assertEqual(installer.install(self.bundle, self.addons, ADDON,
                                           '0.3.15', digest, defer_swap=True), 2)
        self.assertEqual((self.old / 'old.py').read_text(), 'old code')
        installer.recover(self.addons, self.bundle, ADDON)
        self.assertEqual(installer.activate_prepared(self.addons, ADDON,
                                                     '0.3.15', digest), 2)
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def test_handoff_requires_matching_fresh_ack(self):
        userdata = Path(self.tmp.name) / 'userdata'
        plan = installer.request_handoff(userdata, '0.3.15', 'a' * 64)
        self.assertEqual(installer.read_handoff(userdata), (plan, None))
        ack_path = userdata / installer.ACK_NAME
        ack_path.write_text(json.dumps({'schema': 1, 'token': 'b' * 32,
                                        'acked': plan['created']}), encoding='utf-8')
        self.assertEqual(installer.read_handoff(userdata), (plan, None))
        ack_path.write_text(json.dumps({'schema': 1, 'token': plan['token'],
                                        'acked': plan['created']}), encoding='utf-8')
        self.assertIsNotNone(installer.read_handoff(userdata)[1])
        installer.clear_handoff(userdata)
        self.assertEqual(installer.read_handoff(userdata), (None, None))

    def test_notice_survives_request_clear_and_is_per_prepared_package(self):
        self.bundle_with()
        digest = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        installer.install(self.bundle, self.addons, ADDON, '0.3.15', digest, defer_swap=True)
        self.assertTrue(installer.claim_restart_notice(self.addons, ADDON, '0.3.15', digest))
        installer.clear_handoff(self.addons.parent / 'userdata')
        installer.recover(self.addons, self.bundle, ADDON)
        self.assertFalse(installer.claim_restart_notice(self.addons, ADDON, '0.3.15', digest))
        self.assertFalse(installer.claim_restart_notice(self.addons, ADDON, '0.3.16', digest))
        self.assertTrue(installer.prepared_matches(self.addons, ADDON, '0.3.15', digest))

    def test_python_fallback_when_kodi_extractor_is_unavailable(self):
        self.bundle_with()
        with mock.patch.object(installer, '_extract_kodi', return_value=False):
            self.assertEqual(self.install(), 2)
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def test_windows_extract_that_never_finishes_falls_back_to_reader(self):
        # field (Oct 2026): Windows fresh installs failed "extraction not
        # verified" when Kodi's Extract missed its 20 s deadline
        clock = iter(range(0, 1000, 5))
        fake = types.SimpleNamespace(
            getCondVisibility=lambda condition: True,
            executebuiltin=mock.Mock(), log=mock.Mock(), LOGWARNING=2)
        self.bundle_with()
        with mock.patch.dict(sys.modules, dict(kodi_command_for_tests.modules(fake), xbmc=fake)),                 mock.patch.object(installer.time, 'monotonic', lambda: next(clock)),                 mock.patch.object(installer.time, 'sleep', lambda s: None):
            self.assertEqual(self.install(), 2)
        fake.executebuiltin.assert_called_once()
        fake.log.assert_called_once()
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')
        # the next attempt clears the abandoned private root and works again
        self.bundle_with()
        with mock.patch.dict(sys.modules, dict(kodi_command_for_tests.modules(fake), xbmc=fake)),                 mock.patch.object(installer.time, 'monotonic', lambda: next(clock)),                 mock.patch.object(installer.time, 'sleep', lambda s: None):
            self.assertEqual(self.install(), 2)

    def test_kodi_that_closes_while_it_unpacks_leaves_the_old_one_at_once(self):
        fake = types.SimpleNamespace(
            getCondVisibility=lambda condition: True, executebuiltin=mock.Mock(),
            Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: True))
        modules = kodi_command_for_tests.modules(fake)
        modules['resources.libs'].kodi_command.finish = lambda command, seconds=60: False
        self.bundle_with()
        with mock.patch.dict(sys.modules, dict(modules, xbmc=fake)), mock.patch.object(installer.time, 'sleep', side_effect=AssertionError('it waits')):
            with self.assertRaisesRegex(RuntimeError, 'closing'):
                self.install()
        self.assertEqual((self.old / 'old.py').read_text(), 'old code')

    def test_locked_abandoned_root_uses_reader(self):
        fake = types.SimpleNamespace(
            getCondVisibility=lambda condition: True,
            executebuiltin=mock.Mock(side_effect=AssertionError('Extract while locked')))
        (self.addons.parent / '.kodipovil-ms-extract').mkdir()
        self.bundle_with()
        with mock.patch.dict(sys.modules, xbmc=fake):
            real = installer.shutil.rmtree
            def rmtree(path, *a, **k):
                if path.endswith('.kodipovil-ms-extract'):
                    raise PermissionError('busy')
                return real(path, *a, **k)
            with mock.patch.object(installer.shutil, 'rmtree', rmtree):
                self.assertEqual(self.install(), 2)
        fake.executebuiltin.assert_not_called()
        self.assertEqual((self.old / 'service.py').read_text(), 'new code')

    def test_traversal_or_case_duplicate_never_reaches_live_addon(self):
        for bad_member in (ADDON + '/../escape.py', ADDON + '/SERVICE.py',
                           ADDON + '/NUL.py', ADDON + '/data:stream'):
            with self.subTest(bad_member=bad_member):
                with zipfile.ZipFile(self.bundle, 'w') as archive:
                    archive.writestr(ADDON + '/addon.xml',
                                     '<addon id="%s" version="0.3.15" />' % ADDON)
                    archive.writestr(ADDON + '/service.py', 'new code')
                    archive.writestr(bad_member, 'bad')
                with self.assertRaises(ValueError):
                    self.install()
                self.assertEqual((self.old / 'old.py').read_text(), 'old code')

    def test_failed_swap_restores_old_addon(self):
        self.bundle_with()
        real_replace = installer.os.replace

        def fail_new_stage(source, destination):
            if str(source).endswith('.kodipovil-ms-new'):
                raise PermissionError('simulated file lock')
            return real_replace(source, destination)

        with mock.patch.object(installer.os, 'replace', side_effect=fail_new_stage):
            with self.assertRaises(PermissionError):
                self.install()
        self.assertEqual((self.old / 'old.py').read_text(), 'old code')

    def test_next_boot_restores_backup_after_interrupted_swap(self):
        self.bundle_with()
        target, stage, backup = installer._paths(self.addons, self.bundle, ADDON)
        backup.parent.mkdir(parents=True, exist_ok=True)
        target.rename(backup)
        stage.mkdir()
        (stage / 'partial.py').write_text('partial', encoding='utf-8')
        installer.recover(self.addons, self.bundle, ADDON)
        self.assertEqual((target / 'old.py').read_text(), 'old code')
        self.assertFalse(backup.exists())
        self.assertFalse(stage.exists())


if __name__ == '__main__':
    unittest.main()
