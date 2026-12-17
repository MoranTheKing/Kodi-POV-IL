"""Offline charts, navigator lock and movie list recovery. No Kodi account required."""
from contextlib import closing
import datetime
import importlib.util
import json
import marshal
import sqlite3
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
LIB = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
SCRIPTS = SKIN / 'scripts'


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    ns = importlib.util.module_from_spec(spec)
    # Keep bytecode out of both Kodi packages even in a standard discovery run.
    with patch.object(sys, 'dont_write_bytecode', True):
        spec.loader.exec_module(ns)
    return ns


with patch.dict(sys.modules, studio_core21=module(SCRIPTS / 'studio_core21.py')):
    data = module(SCRIPTS / 'week_data31.py')
    with patch.dict(sys.modules, xbmc=Mock(), xbmcgui=types.SimpleNamespace(WindowXMLDialog=object), week_data31=data):
        ui = module(SCRIPTS / 'weekly31.py')
ct = module(LIB / 'community_top.py')
snap = module(LIB / 'patches/pov_list_snapshot.py')
NOW = int(datetime.datetime(2026, 12, 17, 14).timestamp())
IDS = list(range(1, 11))


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_daily_points_and_gaps(self):
        path = str(self.base / 'community_top.json')
        for i in range(10, -1, -1):
            if i == 2:
                continue
            ct.write_top(path, {'movie': IDS[::-1]}, NOW - i * data.DAY - 60)
            top = ct.write_top(path, {'movie': IDS[1:] + [1]}, NOW - i * data.DAY)
        self.assertEqual(len(top['movie_days']), 7)
        top = ct.write_top(path, {'tv': IDS}, NOW)
        chart = data.snapshot(top, 'movie', {}, NOW)
        self.assertEqual([v for _, v in data.series(chart, '1', NOW)], [10, 10, 10, 10, 0, 10, 10])
        self.assertEqual(len(top['tv_days']), 1)
        self.assertEqual(data.snapshot(dict(movie=IDS + IDS, at=NOW), 'movie', {}, NOW), {})
        self.assertEqual(data.snapshot(dict(movie=IDS, at=NOW+1), 'movie', {}, NOW), {})

    def test_upgrade_and_sessions(self):
        top = dict(movie=IDS, at=NOW)
        chart = data.snapshot(top, 'movie', {'movie': dict(ids=IDS[::-1], at=NOW-data.DAY)}, NOW)
        self.assertEqual([v for _, v in data.series(chart, '1', NOW)][-2:], [10, 1])
        one = data.visit({}, 's1', 'movie', chart, NOW)
        two = data.visit(one, 's2', 'movie', chart, NOW+100)
        again = data.visit(two, 's2', 'movie', chart, NOW+200)
        self.assertFalse(one['previous'])
        self.assertEqual(again['previous']['when'], NOW)

    def test_filter_keeps_ranks_and_risers(self):
        items = [dict(num=str(i), rank=i, played=i == 1, change={1:'up1', 3:'up4', 4:'new'}.get(i, '')) for i in IDS]
        dialog = ui.Weekly()
        dialog.setup(None, 'movie', 'movie', {}, items, dict(ids=IDS[:-1]+[11]), '4', NOW)
        self.assertEqual(dialog.index, 3)
        dialog.unseen = True
        self.assertEqual([v['rank'] for v in dialog.pool()], IDS[1:])
        self.assertEqual([v['rank'] for v in dialog.rising], [3, 1])
        self.assertEqual([v['rank'] for v in dialog.fresh], [10])
        self.assertFalse(data.entries(items, {}))

    def test_watched_progress_and_local_dates(self):
        with closing(sqlite3.connect(self.base / 'watched.db')) as db, db:
            for table in ('progress', 'watched_status'):
                db.execute('CREATE TABLE '+table+' (media_id TEXT, db_type TEXT, last_played INTEGER)')
            db.execute('CREATE TABLE favorites (tmdb_id TEXT, db_type TEXT)')
            db.execute("INSERT INTO favorites VALUES ('3','tvshow')")
            db.execute("INSERT INTO watched_status VALUES ('1','movie',1)")
            db.execute("INSERT INTO progress VALUES ('2','movie',2)")
        self.assertEqual(data.collection(self.base, 'movie', ['1','2']), ({'1'}, set()))
        with closing(sqlite3.connect(self.base / 'metacache.db')) as db, db:
            db.execute('CREATE TABLE metadata (tmdb_id TEXT, db_type TEXT, meta TEXT)')
            for i in IDS:
                info = dict(tmdb_id=i, title='Test', poster='https://image.tmdb.org/t/p/w500/test.jpg',
                            premiered='2026-12-16' if i==1 else '2027-01-01',
                            season_data=[dict(air_date='2026-12-16', season_number=2)])
                db.execute('INSERT INTO metadata VALUES (?,?,?)', (i, 'movie' if i<3 else 'tvshow', json.dumps(info)))
        for kind, expected in [('movie','1'),('tvshow','3')]:
            previous = dict(when=NOW-2*data.DAY)
            results = data.releases(self.base, kind, previous, NOW, [])
            self.assertEqual([v['num'] for v in results], [expected])
            self.assertFalse(data.releases(self.base, kind, previous, NOW, [expected]))
            self.assertFalse(data.releases(self.base, kind, {}, NOW, []))

    def test_dialog_controls(self):
        home = ET.parse(SKIN / 'xml/Home.xml')
        for k in (9588, 9589):
            button = home.find(".//control[@id='%d']" % k)
            self.assertIn('POVILChild', button.findtext('visible'))
            self.assertNotIn('povil.community.', button.findtext('visible'))
        tree = ET.parse(SKIN / 'resources/skins/Default/1080i/OnyxWeekly31.xml')
        ids = {int(c.get('id')) for c in tree.findall('.//control[@id]')}
        for first, count in ((4800,7),(4810,7),(4500,4),(4600,5),(4411,1),(4701,1)):
            self.assertTrue(set(range(first,first+count)) <= ids)
        self.assertIn('weekly', (SKIN / 'scripts/onyx21.py').read_text('utf-8-sig'))

    def test_old_next_page_alone_never_replays(self):
        path = self.base / 'old.snap'
        url = 'plugin://plugin.video.pov/?new_page=2&mode=build_movie_list&action=tmdb_movies_popular'
        calls = [['addDirectoryItems', [[]], {}], ['addDirectoryItem', [url,0,True], {}]]
        path.write_bytes(marshal.dumps(dict(format=snap.FORMAT, key='old', calls=calls)))
        self.assertIsNone(snap.read(path, 'old'))
        calls[0][1][0].append(['plugin://plugin.video.pov/?mode=play_media', 1, False])
        self.assertFalse(snap._pagination_only(calls))

    def test_locked_menu_returns_then_yields_to_saved_settings(self):
        path = self.base / 'navigator.db'
        cache = Mock(db_file=str(path))
        cache.get_memory_cache.return_value = None
        nav, ku = Mock(list_name='MovieList'), Mock()
        menus = {'MovieList':[dict(name='test',mode='build_movie_list')]}
        with patch.dict(sys.modules, xbmc=Mock(), xbmcvfs=types.SimpleNamespace(translatePath=str),
                        modules=types.SimpleNamespace(menu_lists=types.SimpleNamespace(main_menus=menus))):
            fix = module(LIB / 'patches/pov_nav_read_fix.py')
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            db.execute('CREATE TABLE navigator (name TEXT)')
            db.execute('BEGIN EXCLUSIVE')
            self.assertTrue(fix.temporary_menu(nav, cache, ku))
            self.assertTrue(fix.temporary)
            self.assertEqual(ku.end_directory.call_args[0][1], False)
            self.assertNotIn('exclude_external', menus['MovieList'][0])
            db.rollback()
            self.assertFalse(fix.temporary_menu(nav, cache, ku))
            self.assertFalse(fix.temporary)
