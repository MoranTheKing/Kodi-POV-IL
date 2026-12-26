"""Wizard: a source's quality is known before the viewer's limit is applied (patches pov_source_name_cut, pov_source_quality_before_filter).

A viewer, 26 Dec 2026, a list for a limit of 1080p: row after row of 4K. POV takes the episode's name out of the release's
name before it reads the quality from it. Of a Hebrew name only the blanks and numbers are left there, so "." took every
dot out of the name and ".2" the first digits of 2160p: the source was called SD, passed the limit, and the list window
then showed its real 4K. The two functions below are POV's own lines (lib/pov/modules/source_utils.py, 6.12.14).
"""
import importlib.util
import re
import sys
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
CUT = '''
def info_from_name(release_title, title, year, hdlr=None, episode_title=None):
	release_title = re.sub(r'[^a-z0-9]+', '.', release_title.lower())
	name_info = release_title.replace(re.sub(r'[^a-z0-9]+', '.', title.lower()), '').replace(year, '')
	if hdlr: name_info = name_info.replace(hdlr.lower(), '')
	if episode_title:
		episode_title = episode_title.lower().replace('&', 'and').replace("'", "")
		episode_title = re.sub(r'[^a-z0-9]+', '.', episode_title)
		name_info = name_info.replace(episode_title, '')
	return '.%s.' % name_info.lstrip('.').rstrip('.')
'''
SIZES = {'720p': r'\b720p\b', '1080p': r'\b1080p\b', '4K': r'\b(?:4k|2160p)\b'}


def quality(info):
    return next((q for q, p in SIZES.items() if re.search(p, info)), 'SD')


def entry(id_):
    spec = importlib.util.spec_from_file_location('patches_config_quality', WIZARD / 'resources/libs/patches/patches_config.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    lists = [v for v in vars(module).values() if isinstance(v, list) and v and isinstance(v[0], dict) and 'id' in v[0]]
    return next(p for l in lists for p in l if p['id'] == id_)


def patched():
    patch = entry('pov_source_name_cut')
    line = next(l for l in CUT.splitlines() if l.strip() == patch['anchor'])
    indent = line[:len(line) - len(line.lstrip())]
    source = CUT.replace(line, textwrap.indent(patch['hook'], indent) + line)
    space = {'re': re}
    exec(source, space)
    return space['info_from_name']


class NameCut(unittest.TestCase):
    RELEASES = {'4K': 'Show.S01E10.2160p.ATVP.WEB-DL.DV.HDR10.DDP5.1.Atmos.H265-XX',
                '1080p': 'Show.S01E10.REPACK.1080p.BluRay.Remux.FLAC2.0.H.264-XX', '720p': 'Show.S01E10.720p.WEB-DL.AAC2.0-XX'}

    def test_a_hebrew_name_takes_nothing_out(self):
        cut = patched()
        # what POV's safe_string() leaves of "בין הזמנים", "פרק 2", "פרק 1", "פרק 10", "פרק 7", "פרק 21", "מה? לא!"
        for left in (' ', ' 2', ' 1', ' 10', ' 7', ' 21', '? !', ''):
            for real, release in self.RELEASES.items():
                info = cut(release, 'Show', '2025', 'S01E10', left)
                self.assertEqual(quality(info), real, (left, info))
                self.assertIn('.', info.strip('.'), 'the name keeps its dots: HDR, codec and sound are read by them')

    def test_an_english_name_is_still_taken_out(self):
        info = patched()('Show.S01E10.The.Night.Shift.1080p.WEB-DL-XX', 'Show', '2025', 'S01E10', 'The Night Shift')
        self.assertEqual(info, '.1080p.web.dl.xx.')


class BeforeTheFilter(unittest.TestCase):
    def run_on(self, items):
        utils = types.ModuleType('modules.source_utils')
        utils.get_release_quality = quality
        utils.get_file_info = lambda name_info=None: (quality(name_info), 'HDR' if '.hdr' in name_info else '')
        stubs = {'xbmc': types.SimpleNamespace(log=lambda *a: None, LOGWARNING=2), 'modules': types.ModuleType('modules'),
                 'modules.source_utils': utils}
        with mock.patch.dict(sys.modules, stubs):
            spec = importlib.util.spec_from_file_location('quality_v2', WIZARD / 'resources/libs/patches/pov_source_quality_v2.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.before_filter(items)
        return items

    def test_what_was_stored_with_a_wrong_label_is_put_right(self):
        items = self.run_on([
            {'scrape_provider': 'external', 'quality': 'SD', 'name': 'Show S01E10 2160p WEB-DL HDR10', 'extraInfo': 'ATMOS'},
            {'scrape_provider': 'external', 'quality': 'SD', 'name': 'Show.S01E10.DVDRip.x264', 'extraInfo': 'DVD'},
            {'scrape_provider': 'external', 'quality': '1080p', 'name': 'Show.S01E10.2160p', 'extraInfo': ''},
            {'scrape_provider': 'aiostreams', 'quality': 'SD', 'name': 'Show.S01E10.2160p', 'extraInfo': ''}, {}])
        self.assertEqual([i.get('quality') for i in items], ['4K', 'SD', '1080p', 'SD', None])
        self.assertEqual(items[0]['extraInfo'], 'HDR')
        self.assertEqual([i['name'] for i in items if i.get('quality') in ('SD', '720p', '1080p')][0], 'Show.S01E10.DVDRip.x264')

    def test_it_stands_before_the_limit(self):
        patch = entry('pov_source_quality_before_filter')
        self.assertEqual(patch['anchor'], "results = [i for i in results if i['quality'] in self.source.quality_filter]")
        self.assertEqual(patch['action'], 'prepend_before')
        self.assertIn('pov_source_quality_v2.before_filter(results)', patch['hook'])


if __name__ == '__main__':
    unittest.main()
