"""Wizard 0.5.56: Umbrella plays AllDebrid's links that carry no file extension.

A viewer, 4 Dec 2026: Umbrella with AllDebrid stopped working the day before. AllDebrid's link/unlock now answers with
a link that has no file name in it (the name comes beside it, "filename"). Umbrella plays a resolved link only if the
link holds a video extension (TorBox and Plex let through by name), so every AllDebrid source ended in "Playback not
supported". The link AllDebrid names a video file now passes Umbrella's own test, and no other link does.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
PATCHES = WIZARD / 'resources/libs/patches'

# Kodi's video list on a device, as Umbrella's supported_video_extensions() keeps it (no '', .zip, .iso)
KODI_VIDEO = ['.m4v', '.3g2', '.3gp', '.nsv', '.tp', '.ts', '.ty', '.strm', '.pls', '.rm', '.rmvb', '.mpd', '.m3u',
              '.m3u8', '.ifo', '.mov', '.qt', '.divx', '.xvid', '.bivx', '.vob', '.nrg', '.img', '.udf', '.pva',
              '.wmv', '.asf', '.asx', '.ogm', '.m2v', '.avi', '.bin', '.dat', '.mpg', '.mpeg', '.mp4', '.mkv',
              '.mk3d', '.avc', '.vp3', '.svq3', '.nuv', '.viv', '.dv', '.fli', '.flv', '.001', '.wpl', '.xspf',
              '.vdr', '.dvr-ms', '.xsp', '.mts', '.m2t', '.m2ts', '.evo', '.ogv', '.sdp', '.avs', '.rec', '.url',
              '.pxml', '.vc1', '.h264', '.rcv', '.rss', '.mpls', '.mpl', '.webm', '.bdmv', '.bdm', '.wtv', '.trp',
              '.f4v', '.pvr', '.disc', '.rar', '.001']

LINK = 'https://a1b2c3.debrid.it/dl/7xk2p9q4r8/'
OTHER = 'https://d4e5f6.debrid.it/dl/9zz8yy7xx6/'


def playable(url, video_extensions):
    """Umbrella 6.8.02's test, verbatim (sources.py: playItem, sourcesAutoPlay, the next episode's pre-resolve)."""
    return not (not any(x in url.lower() for x in video_extensions) and 'plex.direct:' not in url and 'torbox' not in url
                and 'tb-cdn' not in url and 'plugin://plugin.video.composite_for_plex' not in url)


def load_links():
    spec = importlib.util.spec_from_file_location('umbrella_ad_links_test', PATCHES / 'umbrella_ad_links.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AdmitTests(unittest.TestCase):
    def setUp(self):
        self.links = load_links()
        self.sources = types.SimpleNamespace(video_extensions=list(KODI_VIDEO))
        self.modules = {self.links.SOURCES_MODULE: self.sources}
        self.tmp = tempfile.TemporaryDirectory()
        self.store = os.path.join(self.tmp.name, 'umbrella_ad_links.json')

    def tearDown(self):
        self.tmp.cleanup()

    def admit(self, link, name='Movie.2024.1080p.WEB.mkv', **extra):
        answer = dict({'link': link, 'filename': name, 'host': 'rapidgator', 'filesize': 123}, **extra)
        return self.links.admit(answer, self.modules, self.store)

    def test_before_the_fix_umbrella_refused_an_extensionless_link(self):
        self.assertFalse(playable(LINK, KODI_VIDEO))
        # TorBox's own links were already let through by name
        self.assertTrue(playable('https://store-123.tb-cdn.st/dl/abc', KODI_VIDEO))

    def test_a_link_alldebrid_names_a_video_file_plays_and_no_other(self):
        self.assertTrue(self.admit(LINK))
        self.assertTrue(playable(LINK, self.sources.video_extensions))
        self.assertTrue(playable(LINK.upper().replace('HTTPS', 'https'), self.sources.video_extensions), 'case')
        self.assertFalse(playable(OTHER, self.sources.video_extensions), 'another link stays refused')
        self.assertFalse(playable('https://a1b2c3.debrid.it/dl/', self.sources.video_extensions), 'a shorter link too')

    def test_a_link_that_passes_already_is_left_alone(self):
        before = list(self.sources.video_extensions)
        self.assertTrue(self.admit('https://a1b2c3.debrid.it/dl/7xk2p9q4r8/Movie.2024.1080p.WEB.mkv'))
        self.assertEqual(self.sources.video_extensions, before)
        self.assertFalse(os.path.exists(self.store))

    def test_a_name_that_is_not_a_video_lets_nothing_through(self):
        before = list(self.sources.video_extensions)
        for name in ('Movie.2024.1080p.WEB.rar', 'Movie.iso', 'Movie.zip', 'Movie.nfo', 'Movie.mkv.rar', 'Movie', '',
                     None, 42, 'Movie.strm', 'Movie.m3u8'):
            self.assertFalse(self.admit(LINK, name), name)
        self.assertFalse(self.links.admit({'link': LINK}, self.modules, self.store), 'no name at all')
        self.assertEqual(self.sources.video_extensions, before)
        self.assertFalse(playable(LINK, self.sources.video_extensions))

    def test_a_link_that_is_not_a_plain_web_address_lets_nothing_through(self):
        before = list(self.sources.video_extensions)
        for link in ('ftp://a1b2c3.debrid.it/dl/x', 'https://user:pass@cdn.debrid.it/dl/x', 'https://cdn.debrid.it/dl/x y',
                     'https://cdn.debrid.it\n/dl/x', 'https://cdn.debrid.it\x00/dl/x', 'https://cdn.debrid.it:0/dl/x',
                     'https://cdn.debrid.it:65536/dl/x', 'https://cdn.debrid.it:port/dl/x', 'https:///dl/x',
                     'https://cdn.debrid.it\\@other.example/x', '', None, 7, b'https://cdn.debrid.it/dl/x'):
            self.assertFalse(self.admit(link), repr(link))
        self.assertEqual(self.sources.video_extensions, before)
        self.assertTrue(self.admit('https://cdn.debrid.it:443/dl/x'), 'a valid port is fine')

    def test_an_error_answer_or_umbrella_not_loaded_is_a_quiet_no(self):
        for answer in (None, 'error', [], 5):
            self.assertFalse(self.links.admit(answer, self.modules, self.store))
        self.assertFalse(self.links.admit({'link': LINK, 'filename': 'a.mkv'}, {}, self.store))
        self.assertFalse(self.links.admit({'link': LINK, 'filename': 'a.mkv'},
                                          {self.links.SOURCES_MODULE: types.SimpleNamespace()}, self.store))

    def test_only_the_last_links_stay_in_umbrellas_list(self):
        links = ['https://cdn.debrid.it/dl/%02d/' % i for i in range(self.links.KEEP + 3)]
        for link in links:
            self.assertTrue(self.admit(link))
        kept = [x for x in self.sources.video_extensions if x.startswith('https://')]
        self.assertEqual(kept, links[-self.links.KEEP:])
        self.assertFalse(playable(links[0], self.sources.video_extensions))
        self.assertTrue(playable(links[-1], self.sources.video_extensions))
        # the oldest kept link unlocked again is kept as the newest (not doubled): the next new link pushes out another
        oldest, second = links[-self.links.KEEP], links[-self.links.KEEP + 1]
        self.assertTrue(self.admit(oldest))
        self.assertEqual(len([x for x in self.sources.video_extensions if x.startswith('https://')]), self.links.KEEP)
        self.assertTrue(self.admit('https://cdn.debrid.it/dl/new/'))
        self.assertTrue(playable(oldest, self.sources.video_extensions))
        self.assertFalse(playable(second, self.sources.video_extensions))
        self.assertEqual(self.sources.video_extensions[:len(KODI_VIDEO)], KODI_VIDEO, "Umbrella's own entries stay")

    def test_the_cloud_link_umbrella_serves_from_its_cache_passes_again(self):
        self.assertTrue(self.admit(LINK))
        # a new Kodi session: a fresh module and a fresh Umbrella list, the cloud link comes from Umbrella's cache
        fresh = load_links()
        sources = types.SimpleNamespace(video_extensions=list(KODI_VIDEO))
        modules = {fresh.SOURCES_MODULE: sources}
        self.assertTrue(fresh.readmit(LINK, modules, self.store))
        self.assertTrue(playable(LINK, sources.video_extensions))
        self.assertFalse(fresh.readmit(OTHER, modules, self.store), 'a link AllDebrid never named stays refused')
        self.assertFalse(playable(OTHER, sources.video_extensions))

    def test_the_kept_file_holds_no_link_and_forgets_after_50_hours(self):
        self.assertTrue(self.admit(LINK))
        with open(self.store, encoding='utf-8') as handle:
            text = handle.read()
        self.assertNotIn('debrid', text)
        self.assertNotIn('7xk2p9q4r8', text)
        data = json.loads(text)
        self.assertEqual(len(data), 1)
        later = list(data.values())[0] + 1
        self.assertEqual(self.links._read(self.store, now=later), {})
        with mock.patch.object(self.links.time, 'time', return_value=later):
            fresh = load_links()
            with mock.patch.object(fresh.time, 'time', return_value=later):
                sources = types.SimpleNamespace(video_extensions=list(KODI_VIDEO))
                self.assertFalse(fresh.readmit(LINK, {fresh.SOURCES_MODULE: sources}, self.store))

    def test_the_kept_file_stays_small(self):
        for i in range(self.links.STORE_MAX + 25):
            self.links.remember('https://cdn.debrid.it/dl/%d/' % i, self.store, now=1000.0 + i)
        with open(self.store, encoding='utf-8') as handle:
            self.assertEqual(len(json.load(handle)), self.links.STORE_MAX)

    def test_a_broken_kept_file_is_never_a_failure(self):
        with open(self.store, 'w', encoding='utf-8') as handle:
            handle.write('{not json')
        self.assertFalse(self.links.readmit(LINK, self.modules, self.store))
        self.assertTrue(self.admit(LINK), 'and it is written anew')
        self.assertTrue(self.links.readmit(LINK, self.modules, self.store))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PatchTests(unittest.TestCase):
    """The hooks land in Umbrella's AllDebrid code and run there (the official 6.8.02 zip was audited the CI way:
    nine Umbrella patches applied, idempotent, every file parses)."""

    # Umbrella 6.8.02's own lines (resources/lib/debrid/alldebrid.py, resources/lib/cloud_scrapers/ad_cloud.py)
    HOSTS = {
        'umbrella_ad_extensionless': (
            "class AllDebrid:\n\tdef unrestrict_link(self, link, returnAll=False):\n\t\ttry:\n"
            "\t\t\turl = 'link/unlock'\n\t\t\turl_append = '&link=%s' % link\n"
            "\t\t\tresponse = self._get(url, url_append)\n\t\t\tif returnAll: return response\n\t\t\telse:\n"
            "\t\t\t\ttry: return response['link']\n\t\t\t\texcept: return None\n\t\texcept: log_utils.error()\n"),
        'umbrella_ad_cloud_extensionless': (
            "class source:\n\tdef resolve(self, url):\n\t\ttry:\n"
            "\t\t\turl = cache.get(AllDebrid().unrestrict_link, 48, url)\n\t\t\treturn url\n\t\texcept:\n"
            "\t\t\tfrom resources.lib.modules import log_utils\n\t\t\tlog_utils.error('AD_CLOUD: ')\n\t\t\treturn None\n"),
    }
    TARGETS = {'umbrella_ad_extensionless': 'resources/lib/debrid/alldebrid.py',
               'umbrella_ad_cloud_extensionless': 'resources/lib/cloud_scrapers/ad_cloud.py'}

    def apply(self, pid, scope):
        xbmc = types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3)
        logger = types.SimpleNamespace(log=mock.Mock())
        with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
                                           'resources.libs.common': types.SimpleNamespace(logging=logger)}):
            engine = load('engine_for_umbrella_ad', WIZARD / 'resources/libs/patch_engine.py')
            config = {p['id']: p for p in load('config_for_umbrella_ad', PATCHES / 'patches_config.py').PATCH_CONFIG}
        patch = config[pid]
        self.assertEqual((patch['addon_id'], patch['target_file'], patch['optional'], patch['enabled']),
                         ('plugin.video.umbrella', self.TARGETS[pid], True, True))
        done, changed, status = engine.PatchEngine._apply_single_patch(
            engine.PatchEngine.__new__(engine.PatchEngine), self.HOSTS[pid], dict(patch), '\n')
        self.assertEqual((changed, status), (True, 'applied'), pid)
        again, changed, status = engine.PatchEngine._apply_single_patch(
            engine.PatchEngine.__new__(engine.PatchEngine), done, dict(patch), '\n')
        self.assertEqual((again, changed, status), (done, False, 'skipped_current'), pid)
        exec(compile(done, pid, 'exec'), scope)
        return scope

    def run_with(self, links, call):
        vfs = types.SimpleNamespace(translatePath=lambda path: path)
        with mock.patch.dict(sys.modules, {'umbrella_ad_links': links, 'xbmcvfs': vfs}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            return call()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.links = load_links()
        self.sources = types.SimpleNamespace(video_extensions=list(KODI_VIDEO))
        store = os.path.join(self.tmp.name, 'umbrella_ad_links.json')
        real_admit, real_readmit = self.links.admit, self.links.readmit
        self.links.admit = lambda response: real_admit(response, {self.links.SOURCES_MODULE: self.sources}, store)
        self.links.readmit = lambda url: real_readmit(url, {self.links.SOURCES_MODULE: self.sources}, store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_unlocked_link_passes_umbrellas_test_and_is_returned_unchanged(self):
        AllDebrid = self.apply('umbrella_ad_extensionless', {'log_utils': mock.Mock()})['AllDebrid']
        debrid = AllDebrid()
        debrid._get = lambda url, url_append: {'link': LINK, 'filename': 'Show.S01E02.1080p.WEB.mkv', 'host': 'x'}
        self.assertEqual(self.run_with(self.links, lambda: debrid.unrestrict_link('https://host.example/f')), LINK)
        self.assertTrue(playable(LINK, self.sources.video_extensions))
        # returnAll answers the whole answer, as before
        self.assertEqual(self.run_with(self.links, lambda: debrid.unrestrict_link('x', True))['link'], LINK)
        # an error answer (Umbrella's _get gives None) changes nothing and still answers None
        debrid._get = lambda url, url_append: None
        self.assertIsNone(self.run_with(self.links, lambda: debrid.unrestrict_link('https://host.example/f')))
        # a hook that fails never stops the resolve
        broken = types.SimpleNamespace(admit=mock.Mock(side_effect=RuntimeError('boom')))
        debrid._get = lambda url, url_append: {'link': OTHER, 'filename': 'a.mkv'}
        self.assertEqual(self.run_with(broken, lambda: debrid.unrestrict_link('y')), OTHER)

    def test_the_cloud_link_from_umbrellas_cache_passes_too(self):
        self.links.admit({'link': LINK, 'filename': 'Film.2023.2160p.mkv'})
        self.sources.video_extensions[:] = list(KODI_VIDEO)  # a new session: Umbrella's list as it starts
        self.assertFalse(playable(LINK, self.sources.video_extensions))
        cache = types.SimpleNamespace(get=lambda function, hours, url: LINK)
        scope = self.apply('umbrella_ad_cloud_extensionless', {'cache': cache, 'AllDebrid': mock.Mock()})
        self.assertEqual(self.run_with(self.links, lambda: scope['source']().resolve('https://host.example/f')), LINK)
        self.assertTrue(playable(LINK, self.sources.video_extensions))


if __name__ == '__main__':
    unittest.main()
