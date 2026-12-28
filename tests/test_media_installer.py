"""Keep unchanged artwork cheap and leave old artwork intact on copy errors."""

import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'plugin.program.orderfavourites-hebrew/resources/lib/media_installer.py'
spec = importlib.util.spec_from_file_location('media_installer', MODULE)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class _VFS:
    def __init__(self, media):
        self.media = media
        self.calls = 0
        self.fail = False

    def translatePath(self, _path):
        return str(self.media)

    def copy(self, src, dst):
        self.calls += 1
        if self.fail:
            return False
        shutil.copyfile(src, dst)
        return True


class MediaInstallerTests(unittest.TestCase):
    def test_repeat_run_changed_same_size_and_failed_copy(self):
        addon = MODULE.parents[2]
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            vfs = _VFS(media)
            asset_count = sum(1 for path in (addon / 'resources/media').rglob('*')
                              if path.is_file())
            original = installer.xbmcvfs
            installer.xbmcvfs = vfs
            try:
                self.assertEqual(installer._install_assets(str(addon)), asset_count)
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(vfs.calls, asset_count)

                target = media / 'povil_icons/My_Movies_MDBList.png'
                expected = target.read_bytes()
                target.write_bytes(b'X' * len(expected))
                self.assertEqual(installer._install_assets(str(addon)), 1)
                self.assertEqual(target.read_bytes(), expected)

                target.write_bytes(b'Y' * len(expected))
                vfs.fail = True
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(target.read_bytes(), b'Y' * len(expected))
                self.assertEqual(list(media.rglob('.povil-media-*')), [])
            finally:
                installer.xbmcvfs = original

    def test_an_unchanged_asset_is_not_read_again(self):
        """Every Kodi start runs this: what did not change costs two stats, not two reads."""
        addon = MODULE.parents[2]
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            original, compare = installer.xbmcvfs, installer._same_file
            installer.xbmcvfs = _VFS(media)
            reads = []
            installer._same_file = lambda src, dst: reads.append(dst) or compare(src, dst)
            try:
                count = installer._install_assets(str(addon))
                self.assertTrue((media / 'povil_media.stamp').is_file())
                del reads[:]
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(reads, [], 'nothing changed: no file is opened')

                # a copy that was touched since is compared again, and only that one
                target = media / 'povil_icons/My_Movies_MDBList.png'
                stat = target.stat()
                os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2000000000))
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(reads, [str(target)])
                del reads[:]
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(reads, [], 'and it is trusted again once its bytes were compared')

                # a copy that is gone is put back
                target.unlink()
                self.assertEqual(installer._install_assets(str(addon)), 1)
                self.assertTrue(target.is_file())

                # no stamp (an older version's install, a wiped folder): one full comparison
                (media / 'povil_media.stamp').unlink()
                del reads[:]
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(len(reads), count)
                self.assertTrue((media / 'povil_media.stamp').is_file())

                # a damaged stamp is no stamp
                (media / 'povil_media.stamp').write_text('{not json')
                del reads[:]
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual(len(reads), count)
            finally:
                installer.xbmcvfs, installer._same_file = original, compare

    def test_the_picture_the_skin_has_hung_is_left_alone(self):
        """Kodi shows media/splash.jpg first of all. The skin may hang the home as it was there; ours comes back when it is gone."""
        addon = MODULE.parents[2]
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            original, addon_, refresh, kodi = installer.xbmcvfs, installer._ADDON, installer._refresh_favourites, installer.xbmc
            told = []
            installer.xbmcvfs, installer._refresh_favourites = _VFS(media), lambda path, skin=None: told.append(skin) or True
            installer.xbmcvfs.translatePath = lambda path: str(media) if path.startswith('special://') else path
            there, skin = {'special://xbmc/system/povil-inside.json'}, ['skin.povil.onyx']
            installer.xbmcvfs.exists = there.__contains__
            installer.xbmc = type('Kodi', (), {'LOGINFO': 1, 'log': staticmethod(lambda *a: None), 'getSkinDir': staticmethod(lambda: skin[0])})
            installer._ADDON = type('Addon', (), {'getAddonInfo': lambda self, what: str(addon)})()
            try:
                ours, place = (addon / 'resources/media/splash.jpg').read_bytes(), media / 'splash.jpg'
                installer._install_assets(str(addon))
                self.assertEqual(place.read_bytes(), ours)
                hung = b'\xff\xd8\xff\xfe\x00\x16povil:home 0123abcd\x00' + b'a picture of the home' * 400 + b'\xff\xd9'
                place.write_bytes(hung)
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertTrue(installer.install_and_verify_global_media_assets(), 'the strict gate takes it as well')
                self.assertEqual(place.read_bytes(), hung)
                for alone, back in ((lambda: skin.__setitem__(0, 'skin.estuary'), lambda: skin.__setitem__(0, 'skin.povil.onyx')),
                                    (lambda: there.add('special://profile/povil.child-profile'), lambda: there.discard('special://profile/povil.child-profile')),
                                    (there.clear, lambda: there.add('special://xbmc/system/povil-inside.json'))):
                    alone()                                 # nobody looks after it: another skin, a child's profile, a Kodi that is not the app
                    self.assertEqual(installer._install_assets(str(addon)), 1)
                    self.assertEqual(place.read_bytes(), ours)
                    back()
                    place.write_bytes(hung)
                    self.assertEqual(installer._install_assets(str(addon)), 0)
                # another skin is about to come (the Wizard's menu, 0.5.115), and Onyx still stands: it gives way already
                self.assertTrue(installer.for_a_skin('skin.fentastic'))
                self.assertEqual((place.read_bytes(), told), (ours, [None, 'skin.fentastic']))
                skin[0] = 'skin.fentastic'
                place.write_bytes(hung)
                self.assertTrue(installer.for_a_skin('skin.povil.onyx'))
                self.assertEqual((place.read_bytes(), told[-1]), (hung, 'skin.povil.onyx'))
                skin[0] = 'skin.povil.onyx'
                place.unlink()                              # the skin has taken it away
                self.assertEqual(installer._install_assets(str(addon)), 1)
                self.assertEqual(place.read_bytes(), ours)
                place.write_bytes(b'somebody else has written this')
                self.assertEqual(installer._install_assets(str(addon)), 1)
                self.assertEqual(place.read_bytes(), ours)
                other = media / 'povil_icons/My_Movies_MDBList.png'
                other.write_bytes(hung)                     # only the first picture has such a place
                self.assertFalse(installer._hung_by_the_skin('povil_icons/My_Movies_MDBList.png', str(other)))
                self.assertEqual(installer._install_assets(str(addon)), 1)
            finally:
                installer.xbmcvfs, installer._ADDON, installer._refresh_favourites, installer.xbmc = original, addon_, refresh, kodi

    def test_the_drawing_that_came_with_the_pictures_goes(self):
        addon = MODULE.parents[2]
        self.assertEqual([p.name for p in (addon / 'resources/media').rglob('*') if p.suffix in ('.psd', '.ai', '.xcf', '.svg')], [])
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            original, installer.xbmcvfs = installer.xbmcvfs, _VFS(media)
            try:
                installer._install_assets(str(addon))
                own = media / 'povil_icons/mine.psd'
                drawing = media / 'povil_icons/genres.psd'
                own.write_bytes(b'mine')
                drawing.write_bytes(b'psd')
                stamp = installer._read_stamp(raw)
                installer._write_stamp(raw, dict(stamp, **{'povil_icons/genres.psd': [1, 2, 3, 4]}))
                self.assertEqual(installer._install_assets(str(addon)), 0)
                self.assertEqual((drawing.exists(), own.exists(), installer._read_stamp(raw)), (False, True, stamp))
            finally:
                installer.xbmcvfs = original

    def test_each_shortcut_has_a_picture_that_exists(self):
        import json
        addon = MODULE.parents[2]
        config = json.loads((addon / 'resources/favourites_config.json').read_text('utf-8'))
        icons = [tile.get('icon', '') for tile in config['tiles'].values()]
        icons += [tile.get('icon', '') for skin in config['skins'].values() for tile in skin.get('overrides', {}).values()]
        self.assertGreater(len(icons), 40)
        for icon in icons:
            if icon and '/' not in icon:
                self.assertTrue((addon / 'resources/media/povil_icons' / icon).is_file(), icon)

    def test_a_failed_copy_is_not_stamped_as_done(self):
        addon = MODULE.parents[2]
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            vfs = _VFS(media)
            original = installer.xbmcvfs
            installer.xbmcvfs = vfs
            try:
                installer._install_assets(str(addon))
                target = media / 'povil_icons/My_Movies_MDBList.png'
                expected = target.read_bytes()
                target.write_bytes(b'Z' * len(expected))
                stat = target.stat()
                os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2000000000))
                vfs.fail = True
                self.assertEqual(installer._install_assets(str(addon)), 0)
                vfs.fail = False
                self.assertEqual(installer._install_assets(str(addon)), 1, 'the next start tries again')
                self.assertEqual(target.read_bytes(), expected)
            finally:
                installer.xbmcvfs = original

    def test_the_strict_gate_heals_a_copy_the_stamp_calls_unchanged(self):
        """Bytes gone bad under the same size and time: the per-start pass cannot see it, the gate must."""
        addon = MODULE.parents[2]
        with tempfile.TemporaryDirectory() as raw:
            media = Path(raw)
            original = installer.xbmcvfs
            installer.xbmcvfs = _VFS(media)
            try:
                installer._install_assets(str(addon))
                target = media / 'povil_icons/My_Movies_MDBList.png'
                expected = target.read_bytes()
                stat = target.stat()
                target.write_bytes(b'\0' * len(expected))
                os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertEqual(installer._install_assets(str(addon)), 0, 'the figures say unchanged')
                self.assertEqual(installer._install_assets(str(addon), trust_stamp=False), 1)
                self.assertEqual(target.read_bytes(), expected)
            finally:
                installer.xbmcvfs = original
        source = MODULE.read_text('utf-8')
        gate = source[source.index('def install_and_verify_global_media_assets'):]
        self.assertIn('_install_assets(addon_path, trust_stamp=False)', gate[:gate.index('def install_global_media_assets')])

    def test_the_ratings_service_starts_without_its_web_stack(self):
        """It starts under every skin and serves one: requests and sqlite wait for the first rating."""
        source = (ROOT / 'script.fentastic.helper/resources/lib/service.py').read_text('utf-8')
        head = source[:source.index('class RatingsService')]
        self.assertNotIn('MDbList', head)
        self.assertIn('from modules.MDbList import MDbListAPI', source[source.index('def set_ratings'):])


if __name__ == '__main__':
    unittest.main()
