"""Saved lists: a POV list is recorded once and replayed on the next visit,
but never once something it depends on has changed."""

import importlib.util
import json
import marshal
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import types
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs' / 'patches' / 'pov_list_snapshot.py'


def beside(name):
    """A module that lies in the same folder: POV's interpreter has that folder on its path."""
    spec = importlib.util.spec_from_file_location(name, MOD.with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rec_load(path):
    import zlib
    data = Path(path).read_bytes()
    return marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)


class FakeTag(object):
    def __init__(self, log):
        self.log = log

    def __getattr__(self, name):
        return lambda *a, **k: self.log.append(('tag', name, a, k))


class FakeListItem(object):
    def __init__(self, label='', offscreen=False, **kwargs):     # Kodi's default
        self.ctor = (label, dict(kwargs, offscreen=offscreen))
        self.log = []
        self.props = {}

    def getVideoInfoTag(self, *a, **k):
        self.log.append(('getVideoInfoTag', a, k))
        return FakeTag(self.log)

    def setLabel(self, v):
        self.log.append(('setLabel', v))

    def setArt(self, d):
        self.log.append(('setArt', d))

    def setProperty(self, k, v):
        self.props[k] = v
        self.log.append(('setProperty', k, v))

    def getProperty(self, k):
        return self.props.get(k, '')

    def setProperties(self, d):
        self.props.update(d)
        self.log.append(('setProperties', d))

    def getArt(self, k):
        return ''

    def addContextMenuItems(self, items):
        self.log.append(('addContextMenuItems', items))


class FakeActor(object):
    def __init__(self, name, role, order, thumb):
        self.args = (name, role, order, thumb)

    def getName(self): return self.args[0]
    def getRole(self): return self.args[1]
    def getOrder(self): return self.args[2]
    def getThumbnail(self): return self.args[3]


class Env(object):
    """Fake Kodi modules + a POV-like route."""

    def __init__(self, root):
        self.root = Path(root)
        self.profile = self.root / 'addon_data' / 'plugin.video.pov'
        self.profile.mkdir(parents=True)
        (self.profile / 'settings.xml').write_text('<settings/>')
        for db in ('watched.db', 'traktcache.db', 'mdblcache.db'):
            c = sqlite3.connect(str(self.profile / db))
            c.execute('create table watched_status (db_type, media_id, season, episode, last_played, title)')
            c.execute('create table progress (db_type, media_id, season, episode, resume_point, curr_time, last_played, resume_id)')
            c.execute('create table favorites (db_type, tmdb_id, title)')
            if db == 'traktcache.db':
                c.execute('create table trakt_data (id unique, data)')
            c.commit(); c.close()
        c = sqlite3.connect(str(self.profile / 'maincache.db'))
        c.execute('create table maincache (id unique, expires, data)')
        c.execute("insert into maincache values ('tmdb_movies_popular_1', ?, '[]')", (int(time.time()) + 3600,))
        c.commit(); c.close()
        self.sent = []
        self.built = 0
        env = self
        # The screen before a request (the parent menu); Kodi switches both
        # labels to the new list once it receives endOfDirectory.
        self.parent = {'Container.PluginName': 'plugin.video.pov',
                       'Container.FolderPath': 'plugin://plugin.video.pov/?mode=navigator'}
        self.labels_gui = dict(self.parent)
        self.query = ''
        self.child = False
        self.opens_window = True    # False: a home row (the home screen stays)
        self.builtins = []
        self.xbmc = types.SimpleNamespace(log=lambda *a: None, LOGINFO=1, LOGWARNING=2, Actor=FakeActor,
                                          getInfoLabel=lambda k: env.labels_gui.get(k, ''),
                                          executebuiltin=lambda c: env.builtins.append(c),
                                          getCondVisibility=lambda c: env.child and 'POVILChild' in c)
        self.window_id = 10000
        self.xbmcgui = types.SimpleNamespace(ListItem=FakeListItem, getCurrentWindowId=lambda: env.window_id)
        self.xbmcvfs = types.SimpleNamespace(translatePath=lambda p: str(
            self.root / p.replace('special://profile/', '').replace('special://home/', 'home/')).rstrip('/\\') + os.sep
            if p.endswith('/') else str(self.root / p.replace('special://profile/', '')))
        self.xbmcaddon = types.SimpleNamespace(Addon=lambda aid: types.SimpleNamespace(getAddonInfo=lambda k: '1.0'))

        def rec(name):
            def call(handle, *a, **k):
                env.sent.append((name, handle, a, k))
                if name == 'endOfDirectory' and env.opens_window:
                    env.labels_gui.update({'Container.PluginName': 'plugin.video.pov',
                                           'Container.FolderPath': 'plugin://plugin.video.pov/' + env.query})
                return True
            return call
        self.xbmcplugin = types.SimpleNamespace(**{n: rec(n) for n in (
            'addDirectoryItems', 'addDirectoryItem', 'setContent', 'setPluginCategory',
            'addSortMethod', 'endOfDirectory')})
        self.ku = types.SimpleNamespace(
            make_listitem=lambda: FakeListItem(offscreen=True),
            parsed_query=lambda q: dict(p.split('=') for p in q.lstrip('?').split('&') if p),
            set_view_mode=lambda *a, **k: env.sent.append(('view', a, k)),
            focus_index=lambda *a, **k: None,
            get_infolabel=lambda k: env.labels_gui.get(k, ''))
        self.label = 'Movie'
        self.extra_arg = None
        self.count = 3              # titles the list has
        self.age_guard = types.SimpleNamespace(active_policy=lambda: None)

    def modules(self):
        return {'xbmc': self.xbmc, 'xbmcgui': self.xbmcgui, 'xbmcplugin': self.xbmcplugin,
                'xbmcvfs': self.xbmcvfs, 'xbmcaddon': self.xbmcaddon,
                'profile_age_guard': self.age_guard, 'rows_again': beside('rows_again')}

    def route(self, sys_obj):
        """What a POV menu does."""
        self.built += 1
        handle = int(sys_obj.argv[1])
        # What POV bakes in from the screen: is_widget and the way back.
        exit_to = self.ku.get_infolabel('Container.FolderPath')
        widget = 'pov' not in self.ku.get_infolabel('Container.PluginName')
        items = []
        for n in range(self.count):
            li = self.ku.make_listitem()
            li.setLabel('%s %d' % (self.label, n))
            li.setArt({'poster': 'p%d.jpg' % n})
            tag = li.getVideoInfoTag()
            tag.setTitle('%s %d' % (self.label, n))
            tag.setCast([self.xbmc.Actor('A', 'B', 1, 't.jpg')])
            if self.extra_arg is not None:
                tag.setTags(self.extra_arg)
            li.addContextMenuItems([('Info', 'RunPlugin(x&is_widget=%s)' % widget), ('Exit', exit_to)])
            items.append(('plugin://x/?n=%d' % n, li, False))
        self.xbmcplugin.addDirectoryItems(handle, items)
        self.xbmcplugin.setContent(handle, 'movies')
        self.xbmcplugin.endOfDirectory(handle, cacheToDisc=None)
        self.ku.set_view_mode('view.movies', 'movies', False)


class SnapshotTests(unittest.TestCase):
    QUERY = '?mode=build_movie_list&action=tmdb_movies_popular'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = Env(tmp.name)
        self.patch = mock.patch.dict(sys.modules, self.env.modules())
        self.patch.start()
        self.addCleanup(self.patch.stop)
        spec = importlib.util.spec_from_file_location('snap_test', MOD)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.routing = self.m.wrap(self.env.route, {'kodi_utils': self.env.ku})

    def open(self, query=None, handle=7):
        self.env.sent = []
        self.env.query = query or self.QUERY
        self.env.labels_gui = dict(self.env.parent)
        self.routing(types.SimpleNamespace(argv=['plugin://plugin.video.pov/', str(handle), query or self.QUERY]))
        return self.env.sent

    def labels(self, sent):
        rows = [s for s in sent if s[0] == 'addDirectoryItems'][0][2][0]
        return [next(e[1] for e in li.log if e[0] == 'setLabel') for _u, li, _f in rows]

    def test_second_visit_is_replayed_identically(self):
        first = self.open()
        second = self.open()
        self.assertEqual(self.env.built, 1)
        self.assertEqual(self.labels(first), self.labels(second))
        li1 = [s for s in first if s[0] == 'addDirectoryItems'][0][2][0][0][1]
        li2 = [s for s in second if s[0] == 'addDirectoryItems'][0][2][0][0][1]
        strip = lambda log: [e for e in log if e[0] != 'tag' or e[1] != 'setCast']
        self.assertEqual(strip(li1.log), strip(li2.log))
        cast = [e for e in li2.log if e[0] == 'tag' and e[1] == 'setCast'][0][2][0][0]
        self.assertEqual(cast.args, ('A', 'B', 1, 't.jpg'))           # actors rebuilt
        self.assertEqual([s[0] for s in second], [s[0] for s in first])  # same calls, same order

    def test_a_watch_change_shows_the_list_then_rebuilds_it(self):
        self.env.parent['Container.FolderPath'] = 'plugin://plugin.video.pov/' + self.QUERY  # back from the player
        self.env.opens_window = False
        self.open()
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        self.env.label = 'Updated'
        self.assertEqual(self.labels(self.open())[0], 'Movie 0')          # at once
        self.assertEqual(self.env.built, 2)                                # rebuilt right after
        self.assertEqual(self.labels(self.open())[0], 'Updated 0')         # and served from now on
        self.assertEqual(self.env.built, 2)

    def test_other_changes_still_rebuild_before_showing(self):
        self.open()
        (self.env.profile / 'settings.xml').write_text('<settings><x/></settings>')
        self.env.label = 'Updated'
        self.assertEqual(self.labels(self.open())[0], 'Updated 0')
        self.assertEqual(self.env.built, 2)

    def test_a_refetched_or_cleared_pov_list_rebuilds(self):
        self.open()
        c = sqlite3.connect(str(self.env.profile / 'maincache.db'))
        c.execute('delete from maincache'); c.commit(); c.close()        # "clear cache"
        self.open()
        self.assertEqual(self.env.built, 2)

    def test_rewritten_files_with_the_same_content_keep_the_list(self):
        self.open()
        (self.env.profile / 'settings.xml').write_text('<settings/>')      # Kodi rewrites on exit
        self.open()
        self.assertEqual(self.env.built, 1)
        (self.env.profile / 'settings.xml').write_text('<settings><x/></settings>')
        self.open()
        self.assertEqual(self.env.built, 2)

    def test_an_old_list_is_shown_then_rebuilt_for_the_next_visit(self):
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['created'] -= 5 * 3600
        path.write_bytes(marshal.dumps(data))
        self.env.label = 'Today'
        sent = self.open()
        self.assertEqual(self.labels(sent)[0], 'Movie 0')                 # shown at once
        self.assertEqual(len([s for s in sent if s[0] == 'endOfDirectory']), 1)   # shadow build sent nothing
        self.assertEqual(self.env.built, 2)
        self.assertEqual(self.labels(self.open())[0], 'Today 0')         # next visit: today's list

    def test_too_old_lists_are_built_normally(self):
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['created'] -= 8 * 24 * 3600
        path.write_bytes(marshal.dumps(data))
        self.open()
        self.assertEqual(self.env.built, 2)

    def test_unrecordable_lists_are_never_saved(self):
        self.env.extra_arg = object()
        self.open(); self.open()
        self.assertEqual(self.env.built, 2)
        self.assertFalse(list((self.env.profile / 'povil_snapshots').glob('*.snap')) if
                         (self.env.profile / 'povil_snapshots').exists() else [])

    def test_search_child_profiles_and_the_kill_switch_bypass_it(self):
        self.open('?mode=build_movie_list&action=tmdb_movies_search&query=x'); self.open('?mode=build_movie_list&action=tmdb_movies_search&query=x')
        self.assertEqual(self.env.built, 2)
        self.env.age_guard.active_policy = lambda: {'max_age': 7}
        self.open(); self.open()
        self.assertEqual(self.env.built, 4)
        self.env.age_guard.active_policy = lambda: None
        kill = self.env.root / 'addon_data' / 'plugin.program.kodipovilwizard' / 'povil_snapshots_off'
        kill.parent.mkdir(parents=True); kill.write_text('')
        self.open(); self.open()
        self.assertEqual(self.env.built, 6)

    def test_serve_early_shows_old_lists_and_pov_only_rebuilds_them(self):
        self.env.parent['Container.PluginName'] = ''                       # a home row
        self.env.opens_window = False
        self.open()
        argv = ['plugin://plugin.video.pov/', '9', self.QUERY]
        loaded = []
        fake_pov = types.SimpleNamespace(kodi_utils=self.env.ku)
        with mock.patch.dict(sys.modules, {'modules': fake_pov, 'modules.kodi_utils': self.env.ku}):
            self.env.sent = []
            self.env.labels_gui = dict(self.env.parent)
            self.assertTrue(self.m.serve_early(argv))
            self.assertIn('endOfDirectory', [s[0] for s in self.env.sent])
            self.assertIn('view', [s[0] for s in self.env.sent])          # view mode after the list
            path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
            data = rec_load(path); data['created'] -= 5 * 3600
            path.write_bytes(marshal.dumps(data))
            self.env.sent = []
            self.env.labels_gui = dict(self.env.parent)
            self.assertFalse(self.m.serve_early(argv))                     # old: shown, then POV rebuilds it
            self.assertIn('endOfDirectory', [s[0] for s in self.env.sent])
            self.assertIn(9, self.m.EARLY)
        self.env.label = 'Today'
        self.env.sent = []
        self.routing(types.SimpleNamespace(argv=argv))                     # POV's route, same handle
        self.assertEqual(self.env.sent, [])                                # nothing shown twice
        self.assertEqual(self.env.built, 2)
        self.assertNotIn(9, self.m.EARLY)
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'])  # it changed

    def _age_day(self, day):
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['day'] = day
        path.write_bytes(marshal.dumps(data))

    def test_a_list_from_yesterday_is_shown_then_refreshed_in_place(self):
        q = '?mode=build_next_episode'
        self.open(q)
        self._age_day('2000-01-01')
        self.env.label = 'Today'
        self.assertEqual(self.labels(self.open(q))[0], 'Movie 0')          # instant
        self.assertEqual(self.env.builtins, ['Container.Refresh'])         # changed -> open list refreshed
        self.assertEqual(self.labels(self.open(q))[0], 'Today 0')
        self.assertEqual(self.env.built, 2)
        self._age_day('2000-01-01')
        self.open(q)                                                       # same content: no refresh
        self.assertEqual(self.env.builtins, ['Container.Refresh'])

    def test_home_rows_and_the_full_list_are_saved_apart(self):
        self.open()
        self.env.parent['Container.PluginName'] = ''                       # a home row
        self.open(); self.open()
        self.assertEqual(self.env.built, 2)

    def test_a_list_opened_from_a_home_tile_is_rebuilt_as_it_was_opened(self):
        q = '?mode=build_next_episode'
        self.env.parent = {'Container.PluginName': '', 'Container.FolderPath': ''}   # home screen
        first = self.open(q)
        self.assertEqual(self.env.labels_gui['Container.FolderPath'], 'plugin://plugin.video.pov/' + q)
        self._age_day('2000-01-01')
        self.env.label = 'Today'
        self.assertEqual(self.labels(self.open(q))[0], 'Movie 0')          # yesterday's, at once
        self.assertEqual(self.env.builtins, ['Container.Refresh'])         # the open window refreshes
        again = self.open(q)                                               # served, not rebuilt
        self.assertEqual(self.labels(again)[0], 'Today 0')
        self.assertEqual(self.env.built, 2)
        menu = lambda sent: [e for e in [x for x in sent if x[0] == 'addDirectoryItems'][0][2][0][0][1].log
                             if e[0] == 'addContextMenuItems'][0][1]
        self.assertEqual(menu(again), menu(first))                         # built as from the home tile

    def test_an_early_old_copy_is_rebuilt_under_its_own_key(self):
        self.open()
        argv = ['plugin://plugin.video.pov/', '9', self.QUERY]
        self._age_day('2000-01-01')
        self.env.label = 'Today'
        fake_pov = types.SimpleNamespace(kodi_utils=self.env.ku)
        with mock.patch.dict(sys.modules, {'modules': fake_pov, 'modules.kodi_utils': self.env.ku}):
            self.env.labels_gui = dict(self.env.parent)
            self.env.query = self.QUERY
            self.assertFalse(self.m.serve_early(argv))                     # shown; labels now the list
            self.routing(types.SimpleNamespace(argv=argv))                 # POV rebuilds it
        self.assertEqual(self.env.builtins, ['Container.Refresh'])
        self.assertEqual(self.labels(self.open())[0], 'Today 0')           # replaced, from the parent
        self.assertEqual(self.env.built, 2)
        self.assertEqual(len(list((self.env.profile / 'povil_snapshots').glob('*.snap'))), 1)

    def test_external_browse_is_pinned_when_pov_reads_the_screen_itself(self):
        # POV 6.12: external_browse() reads Container.PluginName through xbmc, so
        # pinning get_infolabel alone no longer reached is_widget / set_view_mode.
        env = self.env
        real = lambda: 'pov' not in env.xbmc.getInfoLabel('Container.PluginName')
        env.ku.external_browse = real
        seen, route = [], env.route

        def reading(sys_obj):
            seen.append(env.ku.external_browse())
            env.labels_gui['Container.PluginName'] = ''               # the screen moves mid-build
            seen.append(env.ku.external_browse())
            route(sys_obj)
            seen.append(env.ku.external_browse())                     # after endOfDirectory: the real screen
        env.route = reading
        self.routing = self.m.wrap(lambda so: env.route(so), {'kodi_utils': env.ku})
        self.open()
        self.assertEqual(seen, [False, False, False])
        self.assertIs(env.ku.external_browse, real)                    # restored
        # a prebuild for a full-screen list, while Kodi shows the home screen
        env.parent = {'Container.PluginName': '', 'Container.FolderPath': ''}
        seen.clear()
        self.open('?mode=build_movie_list&action=tmdb_movies_trending')
        self.assertEqual(seen[:2], [True, True])

    def test_labels_are_pinned_in_menus_kept_from_an_earlier_request(self):
        menu = types.SimpleNamespace(get_infolabel=self.env.ku.get_infolabel)   # reused interpreter
        seen = []
        route = self.env.route

        def reading(sys_obj):
            seen.append(menu.get_infolabel('Container.FolderPath'))
            self.env.labels_gui['Container.FolderPath'] = 'elsewhere'
            seen.append(menu.get_infolabel('Container.FolderPath'))
            route(sys_obj)
        self.env.route = reading
        with mock.patch.dict(sys.modules, {'menus.movies': menu}):
            self.routing = self.m.wrap(lambda so: self.env.route(so), {'kodi_utils': self.env.ku})
            self.open()
        self.assertEqual(seen, [self.env.parent['Container.FolderPath']] * 2)
        self.assertIs(menu.get_infolabel, self.env.ku.get_infolabel)       # restored

    def _age_files(self):
        old = time.time() - 600
        for f in self.env.profile.iterdir():
            if f.is_file():
                os.utime(f, (old, old))

    def _early(self, query=None):
        argv = ['plugin://plugin.video.pov/', '9', query or self.QUERY]
        fake_pov = types.SimpleNamespace(kodi_utils=self.env.ku)
        with mock.patch.dict(sys.modules, {'modules': fake_pov, 'modules.kodi_utils': self.env.ku}):
            self.env.sent = []
            self.env.labels_gui = dict(self.env.parent)
            self.env.query = query or self.QUERY
            return self.m.serve_early(argv)

    def test_unchanged_files_serve_without_reading_any_database(self):
        self._age_files()
        self.open()
        imported = []
        real_import = __import__

        def spy(name, *a, **k):
            imported.append(name)
            return real_import(name, *a, **k)
        with mock.patch.object(self.m, '_deps', side_effect=AssertionError('deps read')),                 mock.patch('builtins.__import__', spy):
            self.assertTrue(self._early())
        self.assertIn('endOfDirectory', [x[0] for x in self.env.sent])
        heavy = {'json', 'hashlib', 'sqlite3', 're', 'urllib.parse', 'tempfile', 'profile_age_guard'}
        self.assertFalse(heavy & set(imported), imported)

    def test_a_written_file_is_checked_by_content(self):
        self._age_files()
        self.open()
        older = time.time() - 300
        os.utime(self.env.profile / 'settings.xml', (older, older))        # rewritten, same content
        self.assertTrue(self._early())                                     # content proves it
        with mock.patch.object(self.m, '_deps', side_effect=AssertionError('deps read')):
            self.assertTrue(self._early())                                 # new times recorded
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        self.assertFalse(self._early())                                    # a real change: rebuilt
        self.assertEqual(self.env.built, 1)

    def test_the_content_check_avoids_heavy_imports_too(self):
        self.open()
        os.utime(self.env.profile / 'settings.xml', (time.time() - 300,) * 2)
        imported = []
        real_import = __import__

        def spy(name, *a, **k):
            imported.append(name)
            return real_import(name, *a, **k)
        with mock.patch('builtins.__import__', spy):
            self.assertTrue(self._early())
        heavy = {'json', 'hashlib', 'sqlite3', 're', 'urllib.parse', 'tempfile', 'profile_age_guard'}
        self.assertFalse(heavy & set(imported), imported)
        self.assertIn('_sqlite3', imported)

    def test_dropped_show_stamps_do_not_count_but_shows_do(self):
        f = self.env.profile / 'povil_dropped_trakt.json'
        f.write_text('{"version":1,"items":[],"complete":false,"checked":1,"retry_at":5}')
        self.open()
        f.write_text('{"version":1,"items":[],"complete":false,"checked":2,"retry_at":9}')
        self.open()
        self.assertEqual(self.env.built, 1)
        f.write_text('{"version":1,"items":[["tv","1"]],"complete":false,"checked":2,"retry_at":9}')
        self.open()
        self.assertEqual(self.env.built, 2)

    def test_an_expired_list_row_is_noticed_without_any_file_write(self):
        self._age_files()
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path)
        self.assertIsNotNone(data['sig'])
        data['expires'] = time.time() - 1                                  # POV's row ran out
        path.write_bytes(marshal.dumps(data))
        with mock.patch.object(self.m, '_deps', wraps=self.m._deps) as deps:
            self._early()
        self.assertTrue(deps.called)

    def test_child_profiles_and_encoded_requests_are_left_to_pov(self):
        self._age_files()
        self.open()
        self.env.child = True
        self.assertFalse(self._early())
        self.env.child = False
        self.assertFalse(self._early('?mode=build_movie_list&action=tmdb%5Fmovies_popular'))
        self.assertTrue(self._early())

    def test_home_rows_skip_povs_no_op_view_mode(self):
        loaded = []
        calls = [['ku.set_view_mode', ['view.movies', 'movies', True], {}]]     # is_widget=True
        self.m.replay({'items': [], 'calls': calls}, 9, lambda: loaded.append(1) or self.env.ku,
                      self.env.xbmc, self.env.xbmcgui, self.env.xbmcplugin)
        self.assertEqual(loaded, [])                                       # POV never imported
        calls[0][1][2] = False
        self.m.replay({'items': [], 'calls': calls}, 9, lambda: loaded.append(1) or self.env.ku,
                      self.env.xbmc, self.env.xbmcgui, self.env.xbmcplugin)
        self.assertEqual(loaded, [1])

    def test_trakt_charts_are_public_and_account_lists_personal(self):
        for action in ('trakt_tv_trending', 'trakt_movies_most_watched', 'trakt_tvanime_trending'):
            self.assertFalse(self.m._personal({'mode': 'build_tvshow_list', 'action': action}), action)
            self.assertFalse(self.m._account_list({'mode': 'build_tvshow_list', 'action': action}), action)
        for action in ('trakt_watchlist', 'trakt_collection_lists', 'trakt_recommendations', 'mdblist_watchlist'):
            self.assertTrue(self.m._account_list({'mode': 'build_movie_list', 'action': action}), action)

    def test_pov_menus_are_saved_and_follow_menu_and_account_changes(self):
        c = sqlite3.connect(str(self.env.profile / 'navigator.db'))
        c.execute('create table navigator (list_name, list_type, list_contents)')
        c.execute("insert into navigator values ('MovieList', 'default', '[]')")
        c.commit(); c.close()
        q = '?mode=navigator.genres&menu_type=movie'
        self.open(q); self.open(q)
        self.assertEqual(self.env.built, 1)
        c = sqlite3.connect(str(self.env.profile / 'navigator.db'))
        c.execute("update navigator set list_contents = '[1]'"); c.commit(); c.close()
        self.open(q)
        self.assertEqual(self.env.built, 2)                                # menu edited
        acct = self.env.profile.parent / 'script.module.acctmgr'
        acct.mkdir()
        (acct / 'settings.xml').write_text('<settings><setting id="trakt.token">x</setting></settings>')
        self.open(q)
        self.assertEqual(self.env.built, 3)                                # an account connected
        self.open(q)
        self.assertEqual(self.env.built, 3)
        self.assertFalse(self.m.eligible({'mode': 'navigator.search'}))
        self.assertFalse(self.m.eligible({'mode': 'navigator.downloads'}))

    def test_rows_changed_together_refresh_the_home_once(self):
        props = {}
        win = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''),
                                    setProperty=lambda k, v: props.__setitem__(k, v))
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda s: False)
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda wid: win)}):
            saved = time.time()
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, saved), 'widgets')
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, saved), 'joined')
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, time.time() + 5), 'widgets')
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'] * 2)

    def test_a_refresh_that_waits_for_nobody(self):
        waits = []
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=waits.append)
        win = types.SimpleNamespace(getProperty=lambda k: '', setProperty=lambda k, v: None)
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda wid: win)}):
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, time.time(), wait=None), 'widgets')
        self.assertEqual(waits, [])

    def test_a_row_that_stands_empty_is_asked_under_another_address(self):
        """Kodi tells a list with nothing in it no news of its library: on a new device the row was asked for before the first
        history had come, and stayed empty until the next start (29 Dec 2026, Kodi 22; the same in 21)."""
        said = {}
        window = types.SimpleNamespace(getProperty=lambda k: said.get(k, ''), setProperty=said.__setitem__,
                                       clearProperty=lambda k: said.pop(k, None))
        self.env.xbmcgui.Window = lambda number: window
        self.env.xbmc.Monitor = lambda: None
        self.env.parent.update({'Container.PluginName': '', 'Container.FolderPath': ''})
        self.env.opens_window = False
        empty, token = self.m.EMPTY_PROPERTY, self.m.PLAY_ENDED
        self.assertIn('(%s)' % token, self.m.PLAY_TOKEN, 'the one in the rows\' address')
        row = '?mode=build_in_progress_episode&widget_limit=4'

        def refreshed():
            before = dict(said)
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, time.time() + 1, wait=None), 'widgets')
            self.assertNotIn(empty, said)
            return said.get(token) != before.get(token)
        self.open(row)
        self.assertNotIn(empty, said)
        self.assertFalse(refreshed(), 'a row with titles hears the news of the library')
        self.env.count = 0
        con = sqlite3.connect(str(self.env.profile / 'watched.db'))
        con.execute("insert into watched_status values ('episode','4',1,2,'2026-12-29 20:00:00','x')")
        con.commit(); con.close()
        self.open(row)
        self.assertEqual(said.get(empty), '1')
        self.assertEqual((refreshed(), refreshed()), (True, False), 'once')
        for query in ('?mode=build_movie_list&action=tmdb_movies_popular', '?mode=build_movie_list&action=favorites_movies'):
            self.open(query)
            self.assertNotIn(empty, said, query)
        self.env.route = None                                    # POV fails: Kodi shows nothing either
        routing = self.m.wrap(lambda sys_obj: 1 / 0, {'kodi_utils': self.env.ku})
        with self.assertRaises(ZeroDivisionError):
            routing(types.SimpleNamespace(argv=['plugin://plugin.video.pov/', '7', row]))
        self.assertTrue(refreshed())
        self.env.labels_gui = dict(self.env.parent)
        self.assertTrue(self.m.serve_early(['plugin://plugin.video.pov/', '7', '?mode=build_in_progress_episode&name=x']))
        self.assertTrue(refreshed())
        self.env.parent.update({'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': 'plugin://plugin.video.pov/?mode=x'})
        self.env.count = 0
        self.routing = self.m.wrap(types.MethodType(Env.route, self.env), {'kodi_utils': self.env.ku})
        self.open(row)
        self.assertNotIn(empty, said, 'opened from the menu it is no row of the home')

    def test_a_row_of_what_was_begun_when_nothing_was(self):
        self.env.parent.update({'Container.PluginName': '', 'Container.FolderPath': ''})
        films, episodes = '?mode=build_movie_list&action=in_progress_movies&name=x', '?mode=build_in_progress_episode&name=x'

        def early(query, handle='7'):
            self.env.sent = []
            self.env.labels_gui = dict(self.env.parent)
            done = self.m.serve_early(['plugin://plugin.video.pov/', handle, query])
            return done, [(call[0], call[2]) for call in self.env.sent]
        self.assertEqual(early(films), (True, [('setContent', ('movies',)), ('endOfDirectory', ())]))
        self.assertEqual(early(episodes), (True, [('setContent', ('episodes',)), ('endOfDirectory', ())]))
        self.assertFalse(early('?mode=build_movie_list&action=tmdb_movies_popular')[0])
        self.assertFalse(early('?mode=build_next_episode')[0])
        self.env.sent = []
        self.assertFalse(self.m.serve_early(['plugin://plugin.video.pov/', '7', films], ahead=True), 'the first row of a start is POV\'s to say')
        self.assertEqual(self.env.sent, [])
        self.env.parent.update({'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': 'plugin://plugin.video.pov/?mode=x'})
        self.assertFalse(early(films)[0], 'opened from the menu it is a list of its own')
        self.env.parent.update({'Container.PluginName': '', 'Container.FolderPath': ''})
        for number, name in enumerate(self.m.WATCH_DBS):
            con = sqlite3.connect(str(self.env.profile / name))
            con.execute("insert into progress (db_type, media_id, season, episode) values ('episode','4',1,2)")
            con.commit()
            for user, chosen, counts in (('trakt_user', number, True), ('mdblist_user', number, True), ('mdblist_user', (number + 1) % 3, False),
                                         ('other', 0, number == 0), ('other', 2, number == 0)):
                (self.env.profile / 'settings.xml').write_text(
                    '<settings version="2">\n<setting id="%s">me</setting>\n<setting id="x_user" default="true" />\n'
                    '<setting id="watched_indicators" default="true">%d</setting>\n</settings>' % (user, chosen))
                self.assertEqual((early(films)[0], early(episodes)[0]), (True, not counts), (name, user, chosen))
            con.execute("delete from progress")
            con.commit(); con.close()
        for text in ('<settings><setting id="mdblist_user">me</setting><setting id="watched_indicators">7</setting></settings>',
                     '<settings><setting id="mdblist_user">me</setting><setting id="watched_indicators">x</setting></settings>'):
            (self.env.profile / 'settings.xml').write_text(text)
            self.assertFalse(early(films)[0], text)
        (self.env.profile / 'settings.xml').write_text('<settings/>')
        self.assertTrue(early(films)[0])
        (self.env.profile / 'watched.db').unlink()
        self.assertTrue(early(films)[0], 'a new device: POV has not made its files yet')
        sqlite3.connect(str(self.env.profile / 'watched.db')).close()
        self.assertTrue(early(films)[0], 'nor its tables')
        (self.env.profile / 'watched.db').write_bytes(b'not a database, but something of its length')
        self.assertFalse(early(films)[0])
        (self.env.profile / 'settings.xml').unlink()
        self.assertFalse(early(films)[0])

    def _old_row(self):
        """A home row whose copy is five hours old, and the two of them that ask for it."""
        self.env.parent['Container.PluginName'] = ''
        self.env.opens_window = False
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['created'] -= 5 * 3600
        path.write_bytes(marshal.dumps(data))
        self.env.sent, self.env.built = [], 0
        self.env.labels_gui = dict(self.env.parent)
        pov = mock.patch.dict(sys.modules, {'modules': types.SimpleNamespace(kodi_utils=self.env.ku), 'modules.kodi_utils': self.env.ku})
        pov.start()
        self.addCleanup(pov.stop)
        spec = importlib.util.spec_from_file_location('snap_test_2', MOD)      # (every request has its own Python)
        other = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(other)
        return path, other, lambda handle: ['plugin://plugin.video.pov/', str(handle), self.QUERY]

    def test_one_script_builds_an_old_row_anew_and_the_others_leave(self):
        path, other, argv = self._old_row()
        self.assertFalse(self.m.serve_early(argv(9)), 'the first one goes on to POV')
        busy = path.parent / (path.name + self.m.BUSY)
        self.assertTrue(busy.exists())
        self.assertTrue(other.serve_early(argv(10)), 'the second one has shown the copy, and that is all')
        self.assertEqual([call[1] for call in self.env.sent if call[0] == 'endOfDirectory'], [9, 10])
        self.assertEqual((other.EARLY, other.HELD), ({}, []))
        self.env.label = 'Today'
        self.routing(types.SimpleNamespace(argv=argv(9)))
        self.assertEqual(self.env.built, 1)
        self.assertFalse(busy.exists())
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'])
        self.env.sent = []
        self.assertTrue(other.serve_early(argv(11)))
        self.assertEqual(self.labels(self.env.sent)[0], 'Today 0', 'asked again, it is the new one')

    def test_a_build_that_fails_or_never_ends_does_not_stand_in_the_way(self):
        path, other, argv = self._old_row()
        busy = path.parent / (path.name + self.m.BUSY)

        def fails(sys_obj):
            raise RuntimeError('TMDb')
        self.assertFalse(self.m.serve_early(argv(9)))
        self.m.wrap(fails, {'kodi_utils': self.env.ku})(types.SimpleNamespace(argv=argv(9)))
        self.assertFalse(busy.exists())
        busy.write_bytes(b'1' if os.getpid() != 1 else b'2')                    # of a Kodi that was switched off
        self.assertFalse(self.m.serve_early(argv(9)))
        self.m._let_go()
        busy.write_bytes(str(os.getpid()).encode())
        self.assertTrue(self.m.serve_early(argv(9)))
        long_ago = time.time() - self.m.BUSY_S - 5
        os.utime(busy, (long_ago, long_ago))                                    # of a script that was cut off
        self.assertFalse(self.m.serve_early(argv(9)))
        self.assertTrue(busy.exists())

    def test_a_row_whose_marks_changed_is_built_anew_even_so(self):
        """who is building it already may have read the marks of before"""
        path, other, argv = self._old_row()
        self.assertFalse(self.m.serve_early(argv(9)))
        con = sqlite3.connect(str(self.env.profile / 'watched.db'))
        con.execute("insert into watched_status values ('movie', '1', '', '', '2026-12-28', 'x')")
        con.commit(); con.close()
        self.assertFalse(other.serve_early(argv(10)))
        self.assertTrue(other.EARLY[10][2])

    def test_nothing_is_claimed_while_a_film_plays(self):
        path, other, argv = self._old_row()
        self.m._wait_rows_quiet = lambda *args, **more: False
        self.assertTrue(self.m.serve_early(argv(9)))
        self.assertFalse((path.parent / (path.name + self.m.BUSY)).exists())
        self.assertEqual(self.m.EARLY, {})

    def test_the_refresh_waits_a_moment_for_the_other_rows(self):
        props, waits = {}, []
        store = self.env.profile / 'povil_snapshots'
        store.mkdir()
        other = store / ('b.snap' + self.m.BUSY)
        other.write_bytes(b'')

        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                other.unlink()
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=wait)
        win = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''), setProperty=lambda k, v: props.__setitem__(k, v))
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda wid: win)}):
            self.assertEqual(self.m._refresh_widgets(self.env.xbmc, time.time(), str(store)), 'widgets')
            self.assertEqual(waits, [1.0, .25, .25])
            other.write_bytes(b'')                          # (one that never ends: four seconds, not more)
            waits.clear()
            clock = [time.time()]
            self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda s: clock.__setitem__(0, clock[0] + s) or waits.append(s))
            with mock.patch.object(self.m.time, 'time', lambda: clock[0]):
                self.assertEqual(self.m._refresh_widgets(self.env.xbmc, clock[0] + 3, str(store)), 'widgets')
            self.assertAlmostEqual(sum(waits), self.m.TOGETHER_S + .25, delta=.3)

    def _brought(self):
        """The app's own folder with one list and the chart, as tools/kodi22/first_lists.py lays them."""
        self.env.parent.update({'Container.PluginName': '', 'Container.FolderPath': ''})
        self.env.opens_window = False
        self.open()
        store = self.env.profile / 'povil_snapshots'
        record = rec_load(next(store.glob('*.snap')))
        shutil.rmtree(str(store))
        real = self.env.xbmcvfs.translatePath
        self.env.xbmcvfs.translatePath = lambda path: real(path.replace('special://xbmc/', 'special://home/'))
        folder = Path(self.env.xbmcvfs.translatePath(self.m.BROUGHT))
        folder.mkdir(parents=True)
        data = zlib.compress(marshal.dumps({'calls': record['calls'], 'items': record['items'], 'deps': {}}))
        index = marshal.dumps({'format': self.m.FORMAT, 'made': time.time() - 9 * 24 * 3600, 'first': self.QUERY,
                               'lists': {self.QUERY: (0, len(data))}})
        (folder / self.m.BROUGHT_LISTS).write_bytes(self.m.BROUGHT_MAGIC + len(index).to_bytes(4, 'little') + index + data)
        (folder / self.m.BROUGHT_CHART).write_text('{"at": 0}')
        self.env.sent, self.env.built = [], 0
        self.env.labels_gui = dict(self.env.parent)
        pov = mock.patch.dict(sys.modules, {'modules': types.SimpleNamespace(kodi_utils=self.env.ku), 'modules.kodi_utils': self.env.ku})
        pov.start()
        self.addCleanup(pov.stop)
        return store, ['plugin://plugin.video.pov/', '9', self.QUERY]

    def test_somebody_new_sees_the_lists_of_the_app_and_they_are_built_anew(self):
        store, argv = self._brought()
        self.assertFalse(self.m.serve_early(argv), 'shown, and POV goes on')
        self.assertEqual(self.labels(self.env.sent)[0], 'Movie 0')
        self.env.sent, self.env.label = [], 'Today'
        self.routing(types.SimpleNamespace(argv=argv))
        self.assertEqual((self.env.sent, self.env.built), ([], 1))
        self.assertTrue(self.m.serve_early(argv))
        self.assertEqual(self.labels(self.env.sent)[0], 'Today 0')
        self.assertEqual((self.env.profile / self.m.COMMUNITY_FILE).read_text(), '{"at": 0}')

    def test_at_the_second_start_of_somebody_new_the_copies_still_count(self):
        """What the Wizard does once on a device with an older build has nothing to do here"""
        store, argv = self._brought()
        self.m.serve_early(argv)
        self.routing(types.SimpleNamespace(argv=argv))
        patches = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'
        names = []
        for name, flag in (('pov_rating', 'LISTS_FLAG'), ('pov_trailer_pick', 'PURGE_FLAG'), ('pov_air_time', 'PURGE_FLAG'), ('pov_hebrew_later', 'PURGE_FLAG')):
            spec = importlib.util.spec_from_file_location(name + '_once', patches / (name + '.py'))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            names.append(getattr(module, flag))
            once = getattr(module, 'lists_once', None) or module.purge_once
            self.assertFalse(once(str(self.env.profile)), name)
        self.assertEqual(sorted(names), sorted(self.m.NOTHING_OLD))
        self.env.sent = []
        self.assertTrue(self.m.serve_early(argv), 'nothing has changed since')

    def test_who_has_saved_lists_or_came_long_ago_is_not_new(self):
        store, argv = self._brought()
        store.mkdir()
        self.assertFalse(self.m.serve_early(argv))
        self.assertEqual(self.env.sent, [])
        self.assertFalse((self.env.profile / 'povil_rating_v1').exists())
        mark = store / self.m.NEWCOMER
        mark.write_bytes(b'')
        self.assertFalse(self.m.serve_early(argv))
        self.assertTrue(self.env.sent)
        self.m._let_go()
        self.env.sent = []
        os.utime(mark, (time.time() - 3 * 24 * 3600,) * 2)
        self.assertFalse(self.m.serve_early(argv))
        self.assertEqual(self.env.sent, [])

    def test_a_row_that_is_asked_once_more_is_the_same_list(self):
        path, other, argv = self._old_row()
        self.assertFalse(self.m.serve_early(argv(9)))
        self.routing(types.SimpleNamespace(argv=argv(9)))
        self.env.sent, self.env.built = [], 0
        again = argv(10)
        again[2] += self.m.RETRY + '1'
        self.assertTrue(self.m.serve_early(again))
        self.assertEqual((len(self.labels(self.env.sent)), self.env.built), (3, 0))

    def test_the_lists_of_the_app_are_for_the_home_alone(self):
        store, argv = self._brought()
        self.env.labels_gui = {'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': 'plugin://plugin.video.pov/?mode=navigator'}
        self.assertFalse(self.m.serve_early(argv))
        self.assertEqual(self.env.sent, [])

    def test_a_damaged_record_is_dropped_and_the_list_built_as_usual(self):
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['items'] = data['items'][:1]
        path.write_bytes(marshal.dumps(data))
        sent = self.open()
        self.assertEqual(len(self.labels(sent)), 3)                        # full list, once
        self.assertEqual(len([x for x in sent if x[0] == 'endOfDirectory']), 1)
        self.assertEqual(self.env.built, 2)
        path.write_bytes(marshal.dumps(dict(data, items=[])))
        self.assertFalse(self._early())                                    # early path: POV builds it
        self.assertEqual(self.env.sent, [])

    def test_lists_one_click_from_a_saved_menu_are_built_ahead_for_that_menu(self):
        route = self.env.route
        menu_q = '?mode=navigator.genres&menu_type=movie'
        child_q = '?mode=build_movie_list&action=tmdb_movies_genres&genre_id=%d'

        def routes(sys_obj):
            if 'navigator' in sys_obj.argv[2]:
                self.env.built += 1
                for n in (28, 35):
                    li = self.env.ku.make_listitem(); li.setLabel('genre %d' % n)
                    self.env.xbmcplugin.addDirectoryItem(int(sys_obj.argv[1]),
                                                         'plugin://plugin.video.pov/' + child_q % n, li, True)
                self.env.xbmcplugin.endOfDirectory(int(sys_obj.argv[1]))
            else:
                route(sys_obj)
        self.env.route = routes
        self.routing = self.m.wrap(lambda so: self.env.route(so), {'kodi_utils': self.env.ku})
        self.open(menu_q)                                                  # the menu, saved
        targets, _count = self.m.prebuild_targets(str(self.env.profile) + os.sep, ['1.0', '1.0'])
        self.assertEqual([t[1] for t in targets], [child_q % 28, child_q % 35])
        parent = 'plugin://plugin.video.pov/' + menu_q
        self.assertEqual(targets[0][2], {'Container.PluginName': 'plugin.video.pov',
                                         'Container.FolderPath': parent})
        # The Wizard's prebuild of the first one, while Kodi shows the home screen.
        self.env.parent = {'Container.PluginName': '', 'Container.FolderPath': ''}
        self.env.labels_gui = dict(self.env.parent)
        mark = ''.join((repr(time.time() + 30), child_q % 28, 'plugin.video.pov', parent))
        props = {'Window(10000).Property(povil.prebuild)': mark}
        real, real_builtin = self.env.xbmc.getInfoLabel, self.env.xbmc.executebuiltin
        self.env.xbmc.getInfoLabel = lambda k: props.get(k) or real(k)

        def builtin(cmd):                       # like Kodi: the property really goes away
            real_builtin(cmd)
            if cmd == 'ClearProperty(povil.prebuild,home)':
                props.clear()
        self.env.xbmc.executebuiltin = builtin
        self.env.query = child_q % 28
        argv = ['plugin://plugin.video.pov/', '5', child_q % 28]
        fake_pov = types.SimpleNamespace(kodi_utils=self.env.ku)
        with mock.patch.dict(sys.modules, {'modules': fake_pov, 'modules.kodi_utils': self.env.ku}):
            self.assertFalse(self.m.serve_early(argv))                     # router.py first: no record
        self.assertTrue(props)                                             # ...and the screen is still named
        self.routing(types.SimpleNamespace(argv=argv))                     # then POV builds it
        self.assertFalse(props)
        self.env.xbmc.getInfoLabel, self.env.xbmc.executebuiltin = real, real_builtin
        self.assertIn('ClearProperty(povil.prebuild,home)', self.env.builtins)   # one request only
        index = (self.env.profile / 'povil_snapshots' / '_menus.idx').read_text().split()
        self.assertEqual(len(index), 1)                                    # the menu, not its lists
        built = self.env.built
        targets, _count = self.m.prebuild_targets(str(self.env.profile) + os.sep, ['1.0', '1.0'])
        self.assertEqual([t[1] for t in targets], [child_q % 35])
        # The real first click, from inside the menu: no build.
        self.env.parent = {'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': parent}
        self.open(child_q % 28)
        self.assertEqual(self.env.built, built)

    def test_one_genre_list_is_not_thrown_away_by_another(self):
        q = '?mode=build_movie_list&action=tmdb_movies_genres&genre_id=%d'
        c = sqlite3.connect(str(self.env.profile / 'maincache.db'))
        c.execute("insert into maincache values ('tmdb_movies_genres_28_1', ?, '[]')", (int(time.time()) + 3600,))
        c.commit(); c.close()
        self.open(q % 28)
        c = sqlite3.connect(str(self.env.profile / 'maincache.db'))
        c.execute("insert into maincache values ('tmdb_movies_genres_35_1', ?, '[]')", (int(time.time()) + 3600,))
        c.commit(); c.close()                                              # another genre fetched
        self.open(q % 28)
        self.assertEqual(self.env.built, 1)
        c = sqlite3.connect(str(self.env.profile / 'maincache.db'))
        c.execute("delete from maincache where id like 'tmdb_movies_genres_28%'"); c.commit(); c.close()
        self.open(q % 28)                                                  # its own rows cleared
        self.assertEqual(self.env.built, 2)

    def test_idle_resign_lets_the_next_start_skip_the_content_check(self):
        self._age_files()
        self.open()
        older = time.time() - 300
        os.utime(self.env.profile / 'traktcache.db', (older, older))       # a sync, same content
        self.assertEqual(self.m.resign(str(self.env.profile) + os.sep), 1)
        with mock.patch.object(self.m, '_deps', side_effect=AssertionError('deps read')):
            self.assertTrue(self._early())                                 # by file times alone
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        os.utime(self.env.profile / 'watched.db', (older + 10, older + 10))
        self.assertEqual(self.m.resign(str(self.env.profile) + os.sep), 0)  # a real change stays a change
        self.assertFalse(self._early())

    def test_the_skins_home_rows_and_tiles_are_targets_from_home(self):
        skin = self.env.root / 'skin'
        (skin / 'xml').mkdir(parents=True)
        (skin / 'addon.xml').write_text('<addon/>')
        (skin / 'xml' / 'Home.xml').write_text(
            '<content>plugin://plugin.video.pov/?mode=build_movie_list&amp;action=tmdb_my_movies</content>'
            '<onclick>ActivateWindow(videos,"plugin://plugin.video.pov/?mode=navigator.genres&amp;menu_type=movie",return)</onclick>'
            '<content>plugin://plugin.video.pov/?mode=build_next_episode</content>'
            '<content>plugin://plugin.video.pov/?mode=build_movie_list&amp;query=$INFO[x]</content>')
        targets, _n = self.m.prebuild_targets(str(self.env.profile) + os.sep, ['1.0', '1.0'], skin_dir=str(skin))
        self.assertEqual([t[1] for t in targets], ['?mode=build_movie_list&action=tmdb_my_movies',
                                                   '?mode=navigator.genres&menu_type=movie'])
        self.assertEqual(targets[0][2], {'Container.PluginName': '', 'Container.FolderPath': ''})

    def test_the_builds_top_10_follows_the_wizards_list(self):
        q = '?mode=build_movie_list&action=povil_community_movies&povil_top=10'
        wiz = self.env.root / 'addon_data' / 'plugin.program.kodipovilwizard'
        wiz.mkdir(parents=True)
        top = wiz / 'community_top.json'

        def write(movie, tv, at, age=600):
            top.write_text(json.dumps({'movie': movie, 'tv': tv, 'at': at}))
            os.utime(top, (time.time() - age,) * 2)
        write([1, 2, 3, 4, 5, 6, 7, 8], [9, 10, 11, 12, 13], 1)
        self._age_files()
        self.open(q)
        self.assertTrue(self._early(q))                                    # its files prove it
        write([1, 2, 3, 4, 5, 6, 7, 8], [9, 10, 11, 12, 13, 14], 2, age=500)   # the series' list only
        self.assertTrue(self._early(q))
        self.assertEqual(self.env.built, 1)
        write([1, 2, 3, 4, 5, 6, 7, 8, 15, 16], [9, 10, 11, 12, 13, 14], 3, age=400)
        self.assertFalse(self._early(q))                                   # the films' list changed: POV builds it
        self.env.label = 'Updated'
        self.assertEqual(self.labels(self.open(q))[0], 'Updated 0')
        self.assertEqual(self.env.built, 2)
        write([1, 2, 3, 4, 5, 6, 7, 8, 15, 16], [9, 10, 11, 12, 13, 14], 4, age=1)    # written a moment ago
        self.assertTrue(self._early(q))                                    # the same ids, read by content
        self.assertEqual(self.env.built, 2)

    def test_other_lists_do_not_follow_the_wizards_top_10(self):
        wiz = self.env.root / 'addon_data' / 'plugin.program.kodipovilwizard'
        wiz.mkdir(parents=True)
        top = wiz / 'community_top.json'
        top.write_text(json.dumps({'movie': [1, 2, 3, 4, 5], 'at': 1}))
        self._age_files()
        os.utime(top, (time.time() - 600,) * 2)
        self.open()
        top.write_text(json.dumps({'movie': [5, 4, 3, 2, 1], 'at': 2}))
        os.utime(top, (time.time() - 300,) * 2)
        with mock.patch.object(self.m, '_db_marks', side_effect=AssertionError('watch database read')):
            self.assertTrue(self._early())                                 # no database opened for it
        self.assertNotIn(self.m.COMMUNITY, self.m._deps(str(self.env.profile), {'mode': 'build_movie_list',
                                                                                 'action': 'tmdb_movies_popular'}))

    def test_community_ids_are_read_as_the_wizard_writes_them(self):
        f = self.env.root / 'top.json'
        f.write_text(json.dumps({'at': 5, 'movie': [12, 3], 'tv': []}))
        self.assertEqual(self.m._community_ids(str(f), 'movie'), '12,3')
        self.assertEqual(self.m._community_ids(str(f), 'tv'), '')
        f.write_text(json.dumps({'at': 5, 'movie': [12, 3]}))
        self.assertIsNone(self.m._community_ids(str(f), 'tv'))
        self.assertIsNone(self.m._community_ids(str(self.env.root / 'none.json'), 'tv'))
        spec = importlib.util.spec_from_file_location('pml', str(Path(MOD).parent / 'pov_my_lists.py'))
        wiz = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wiz)
        self.assertEqual(self.m.COMMUNITY_ACTIONS, wiz.COMMUNITY_ACTIONS)
        self.assertTrue(wiz.COMMUNITY_FILE.endswith('/'.join(Path(self.m.COMMUNITY_FILE).parts[1:])))

    def test_only_dependencies_of_changed_files_are_read_again(self):
        self._age_files()
        self.open()
        older = time.time() - 300
        os.utime(self.env.profile / 'maincache.db', (older, older))        # POV's list cache written
        read = []
        real = self.m._db_marks
        with mock.patch.object(self.m, '_db_marks', side_effect=lambda *a, **k: read.append(a[0]) or real(*a, **k)):
            self.assertTrue(self._early())
        self.assertEqual(read, [])                                         # no watch database opened
        os.utime(self.env.profile / 'watched.db', (older + 1, older + 1))
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        os.utime(self.env.profile / 'watched.db', (older + 2, older + 2))
        self.assertFalse(self._early())                                    # a real change is still seen

    def test_a_list_that_saves_nothing_does_not_hold_up_the_others(self):
        props, asked, stops = {}, [], []
        win = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''),
                                    setProperty=lambda k, v: props.__setitem__(k, v),
                                    clearProperty=lambda k: props.pop(k, None))
        xbmc = types.SimpleNamespace(
            Player=lambda: types.SimpleNamespace(isPlayingVideo=lambda: False),
            getGlobalIdleTime=lambda: 100, log=lambda *a: None, LOGINFO=1, LOGWARNING=2, Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: bool(stops)),
            executeJSONRPC=lambda req: asked.append(json.loads(req)['params']['directory']))
        targets = [('plugin://plugin.video.pov/?a=%d' % n, '?a=%d' % n, dict(self.m.HOME_LABELS)) for n in (1, 2)]
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda wid: win)}),                 mock.patch.object(self.m, 'prebuild_targets', return_value=(targets, 5)),                 mock.patch.object(self.m, 'resign', return_value=0),                 mock.patch.object(self.m, '_adult_profile', return_value=True):
            self.m.prebuild_tick(xbmc); self.m.prebuild_tick(xbmc); self.m.prebuild_tick(xbmc)
            self.assertEqual(asked, ['plugin://plugin.video.pov/?a=1', 'plugin://plugin.video.pov/?a=2'])
            # while an update goes in (live_swap.py: GOING), and when the Wizard has to stop: nothing new is begun
            for why in ('update', 'stop'):
                asked.clear(); self.m._TRIED.clear(); props.clear()
                with mock.patch.object(self.m, 'resign', side_effect=lambda profile, stop: (stops.append(1) if why == 'stop' else props.update({'povil.live.on': 'going'}))):
                    self.m.prebuild_tick(xbmc)
                    self.assertEqual((asked, self.m.prebuild_tick(xbmc)), ([], 0), why)
                stops.clear()
            props.clear()
            self.assertEqual((self.m.prebuild_tick(xbmc), len(asked)), (1, 1))

    def test_a_rebuild_gives_way_to_an_episode_that_is_starting(self):
        props = {}
        win = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''))
        xbmc = types.SimpleNamespace(
            Player=lambda: types.SimpleNamespace(isPlayingVideo=lambda: False),
            Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda s: False))
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda wid: win)}):
            self.assertTrue(self.m._wait_rows_quiet(xbmc))
            props[self.m.PLAY_PROPERTY] = repr(time.time() - 5)
            self.assertFalse(self.m._wait_rows_quiet(xbmc))
            props[self.m.PLAY_PROPERTY] = repr(time.time() - 120)          # an old mark
            self.assertTrue(self.m._wait_rows_quiet(xbmc))

    TRAILER = 'http://hoRHBV0m1hw@127.0.0.1:50152/youtube/manifest/dash?file=x.mpd'
    FILM = 'http://box.example/film.mkv'

    def _player(self):
        """The home's window and Kodi's player: (their properties, what is on the player)."""
        props, on = {}, {'file': None, 'video': True}

        def file():
            if on['file'] is None:
                raise RuntimeError('Kodi is not playing any media file')
            return on['file']
        window = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''), setProperty=props.__setitem__)
        self.env.xbmcgui.Window = lambda _id: window
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda s: False)
        self.env.xbmc.Player = lambda: types.SimpleNamespace(
            isPlaying=lambda: on['file'] is not None,
            isPlayingVideo=lambda: on['file'] is not None and on['video'], getPlayingFile=file)
        guard = mock.patch.object(sys, 'path', [str(MOD.parent)] + sys.path)       # (as POV's interpreter has it)
        guard.start(); self.addCleanup(guard.stop)
        return props, on

    def test_a_rebuild_gives_way_to_a_film_not_to_the_trailer_behind_the_posters(self):
        props, on = self._player()
        quiet = lambda: self.m._wait_rows_quiet(self.env.xbmc)
        self.assertTrue(quiet())                                           # nothing plays
        on['file'] = props['povil.tr.file'] = self.TRAILER
        self.assertTrue(quiet())                                           # the trailer: it is there most of the time
        props['povil.tr.file'] = ''                                        # let go of a moment before the player stopped
        self.assertTrue(quiet())
        on['file'] = self.FILM
        self.assertFalse(quiet())                                          # a film
        props['povil.tr.file'] = self.TRAILER                              # ... whatever its trailer left behind
        self.assertFalse(quiet())
        on['video'] = False
        self.assertTrue(quiet())                                           # music never held it up
        on['video'] = True
        with mock.patch.dict(sys.modules, {'pov_play_guard': None}):       # nobody to ask: a film, as it was
            self.assertFalse(quiet())
            on['file'] = None
            self.assertTrue(quiet())

    def test_what_was_just_watched_reaches_the_rows_under_the_next_trailer(self):
        """Until 0.5.103 a trailer passed for a film here: the copy from before was shown and left at that."""
        props, on = self._player()
        self._age_files()
        self.open()
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into progress values ('movie','1','','','44.9','1203','2026-12-23 22:21:05',0)")
        c.commit(); c.close()
        for file, trailer, built_again in ((None, '', True), (self.TRAILER, self.TRAILER, True), (self.FILM, self.TRAILER, False), (self.FILM, '', False)):
            on['file'], props['povil.tr.file'] = file, trailer
            self.m.EARLY.clear()
            self.assertEqual(self._early(), not built_again, (file, trailer))
            self.assertIn('endOfDirectory', [x[0] for x in self.env.sent])          # the copy is on the screen in any case
            self.assertEqual(bool(self.m.EARLY), built_again)
        self.m.EARLY.clear()

    def test_play_property_matches_the_play_guard(self):
        spec = importlib.util.spec_from_file_location('ppg_test', MOD.parent / 'pov_play_guard.py')
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        self.assertEqual(self.m.PLAY_PROPERTY, guard.PROPERTY)
        self.assertEqual(self.m.PLAY_WINDOW_S, guard.WINDOW_S)

    def test_show_lists_follow_the_show_metadata(self):
        self.assertTrue(self.m.eligible({'mode': 'build_season_list', 'tmdb_id': '1396'}))
        self.assertTrue(self.m.eligible({'mode': 'build_episode_list', 'tmdb_id': '1396', 'season': '2'}))
        self.assertFalse(self.m.eligible({'mode': 'build_season_list'}))
        path = str(self.env.profile / 'metacache.db')
        c = sqlite3.connect(path)
        c.execute('CREATE TABLE metadata (db_type TEXT, tmdb_id TEXT, imdb_id TEXT, tvdb_id TEXT, expires INTEGER, meta TEXT)')
        c.execute('CREATE TABLE season_metadata (tmdb_id TEXT, expires INTEGER, meta TEXT)')
        c.execute("INSERT INTO metadata VALUES ('tvshow', '1396', '', '', 1, 'show')")
        c.execute("INSERT INTO season_metadata VALUES ('1396_1', 1, 's1')")
        c.execute("INSERT INTO season_metadata VALUES ('1396_2', 1, 's2')")
        c.execute("INSERT INTO season_metadata VALUES ('13960_1', 1, 'other show')")
        c.commit()
        ep2 = {'mode': 'build_episode_list', 'tmdb_id': '1396', 'season': '2'}
        every = {'mode': 'build_episode_list', 'tmdb_id': '1396', 'season': 'all'}
        seasons = {'mode': 'build_season_list', 'tmdb_id': '1396'}
        before = [self.m._show_meta(path, p) for p in (ep2, every, seasons)]
        c.execute("UPDATE season_metadata SET meta = 'other show 2' WHERE tmdb_id = '13960_1'")
        c.commit()
        self.assertEqual([self.m._show_meta(path, p) for p in (ep2, every, seasons)], before)
        c.execute("UPDATE season_metadata SET meta = 's1 new episode' WHERE tmdb_id = '1396_1'")
        c.commit()
        after = [self.m._show_meta(path, p) for p in (ep2, every, seasons)]
        self.assertEqual(after[0], before[0])           # season 2 list: unchanged
        self.assertNotEqual(after[1], before[1])        # all episodes: changed
        self.assertEqual(after[2], before[2])           # seasons list: show row only
        c.execute("UPDATE metadata SET meta = 'show, new season' WHERE tmdb_id = '1396'")
        c.commit(); c.close()
        self.assertNotEqual(self.m._show_meta(path, seasons), before[2])
        self.assertIn(self.m.META_DB, self.m._deps(str(self.env.profile), seasons))

    def test_guard_file_names_match_profile_age_guard(self):
        spec = importlib.util.spec_from_file_location('pag_test', MOD.parent / 'profile_age_guard.py')
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        self.assertEqual(self.m.GUARD_POLICY_FILE, guard.POLICY_FILE)
        self.assertEqual(self.m.GUARD_CHILD_MARKER, guard.CHILD_MARKER)

    def test_a_menu_imported_during_the_build_gets_the_real_labels_back(self):
        menu = types.SimpleNamespace()
        route = self.env.route

        def importing(sys_obj):
            menu.get_infolabel = self.env.ku.get_infolabel                 # first import, pinned alias
            sys.modules['menus.tvshows'] = menu
            route(sys_obj)
        self.env.route = importing
        try:
            self.routing = self.m.wrap(lambda so: self.env.route(so), {'kodi_utils': self.env.ku})
            self.open()
        finally:
            sys.modules.pop('menus.tvshows', None)
        self.assertIs(menu.get_infolabel, self.env.ku.get_infolabel)
        self.env.labels_gui['Container.FolderPath'] = 'now'
        self.assertEqual(menu.get_infolabel('Container.FolderPath'), 'now')

    def test_full_screen_lists_are_saved_per_parent_folder(self):
        self.env.parent['Container.FolderPath'] = 'plugin://plugin.video.pov/?mode=a'
        self.open(); self.open()
        self.env.parent['Container.FolderPath'] = 'plugin://plugin.video.pov/?mode=b'
        self.open()
        self.assertEqual(self.env.built, 2)

    def test_continuation_replaces_stale_membership_on_first_visit(self):
        shows = '?mode=build_tvshow_list&action=in_progress_tvshows'
        episodes = '?mode=build_in_progress_episode'
        self.open(shows)
        self.open(episodes)
        self.env.label = 'Fresh'
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        try:
            c.execute("insert into favorites values ('tvshow','1','x')")
            c.execute("insert into progress values ('episode','1',1,2,15,120,'2026-12-14',1)")
            c.commit()
            for q in (shows, episodes):
                self.assertEqual(self.labels(self.open(q))[0], 'Fresh 0')
            self.env.label = 'Replaced'
            c.execute("update progress set media_id='8'")
            c.execute("update favorites set tmdb_id='8'")
            c.commit()
            for q in (shows, episodes):
                self.assertEqual(self.labels(self.open(q))[0], 'Replaced 0')
                self.open(q)
            self.assertEqual(self.env.built, 6)
        finally:
            c.close()

    def test_favourites_and_mdblist_dropped_shows_are_dependencies(self):
        self.open()
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into favorites values ('movie','1','x')"); c.commit(); c.close()
        self.open()
        self.assertEqual(self.env.built, 2)
        (self.env.profile / 'povil_dropped_mdblist.json').write_text('{"items": [1]}')
        self.open()
        self.assertEqual(self.env.built, 3)

    def test_unreadable_dependencies_are_never_trusted(self):
        with mock.patch.object(self.m, '_list_marks', return_value='error'):
            self.open(); self.open()
        self.assertEqual(self.env.built, 2)
        self.assertFalse((self.env.profile / 'povil_snapshots').exists() and
                         list((self.env.profile / 'povil_snapshots').glob('*.snap')))

    def test_a_recording_failure_still_sends_real_items(self):
        orig = self.m.Recorder._index
        with mock.patch.object(self.m.Recorder, '_index', side_effect=RuntimeError('x')):
            sent = self.open()
        rows = [x for x in sent if x[0] == 'addDirectoryItems'][0][2][0]
        self.assertTrue(all(isinstance(li, FakeListItem) for _u, li, _f in rows))
        self.open()
        self.assertEqual(self.env.built, 2)                                # not saved

    # ---- a favourite that was removed stayed in the list (field report, Nov 2026)
    FAVOURITES = '?mode=build_movie_list&action=favorites_movies'

    def favourites(self, *statements):
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        for statement in statements:
            c.execute(statement)
        c.commit(); c.close()

    def test_povs_own_saved_list_is_rebuilt_before_it_is_shown(self):
        """To every other list the favourites table is watch state (shown, then rebuilt); here it is the list."""
        self.favourites("insert into favorites values ('movie','1','A')")
        self.open(self.FAVOURITES)
        self.favourites("insert into favorites values ('movie','2','B')")
        self.env.label = 'Updated'
        self.assertEqual(self.labels(self.open(self.FAVOURITES))[0], 'Updated 0', 'never the copy from before')
        self.assertEqual(self.env.built, 2)
        self.assertEqual(self.labels(self.open(self.FAVOURITES))[0], 'Updated 0')
        self.assertEqual(self.env.built, 2, 'and saved again for the next visit')

    def test_the_same_count_and_last_row_is_still_another_list(self):
        """Remove the only favourite and add another: SQLite gives the new row the old row's number."""
        self.favourites("insert into favorites values ('movie','1','A')")
        self.open(self.FAVOURITES)
        self.favourites("delete from favorites", "insert into favorites values ('movie','2','B')")
        deps = self.m._deps(str(self.env.profile), {'mode': 'build_movie_list', 'action': 'favorites_movies'})
        self.assertEqual(deps['watched.db']['favorites'][:2], [1, 1], 'the marks cannot tell them apart')
        self.env.label = 'Other'
        self.assertEqual(self.labels(self.open(self.FAVOURITES))[0], 'Other 0')
        self.assertEqual(self.env.built, 2)
        self.assertEqual(self.m._dep_file(self.m.OWN_FAVOURITES), 'watched.db')
        self.assertNotIn(self.m.OWN_FAVOURITES, self.m._deps(
            str(self.env.profile), {'mode': 'build_movie_list', 'action': 'tmdb_movies_popular'}))

    def test_removing_the_last_favourite_leaves_no_saved_copy(self):
        self.favourites("insert into favorites values ('movie','1','A')")
        self.open(self.FAVOURITES)
        store = self.env.profile / 'povil_snapshots'
        self.assertEqual(len(list(store.glob('*.snap'))), 1)
        self.favourites("delete from favorites")
        self.env.count = 0
        sent = self.open(self.FAVOURITES)
        self.assertEqual([s for s in sent if s[0] == 'addDirectoryItems'][0][2][0], [], 'the empty list, at once')
        self.assertEqual(list(store.glob('*.snap')), [], 'and the copy with the removed title is gone')
        # the same title saved again: the marks are what they were, and nothing old can answer
        self.favourites("insert into favorites values ('movie','1','A')")
        self.env.count, self.env.label = 3, 'Again'
        self.assertEqual(self.labels(self.open(self.FAVOURITES))[0], 'Again 0')

    def test_a_list_emptied_by_a_watch_change_is_cleared_and_the_screen_refreshed(self):
        """Shown from its copy, rebuilt behind, and the rebuild is empty (the last in-progress title was finished)."""
        self.env.parent['Container.FolderPath'] = 'plugin://plugin.video.pov/' + self.QUERY  # back from the player
        self.env.opens_window = False
        self.open()
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        self.env.count = 0
        self.assertEqual(self.labels(self.open())[0], 'Movie 0')          # the copy, at once
        self.assertEqual(self.env.built, 2)                                # rebuilt behind: empty
        self.assertEqual(list((self.env.profile / 'povil_snapshots').glob('*.snap')), [])
        self.assertEqual(self.env.builtins, ['Container.Refresh'], 'the open list is asked again')
        sent = self.open()                                                 # that refresh
        self.assertEqual(self.env.built, 3)
        self.assertEqual([s for s in sent if s[0] == 'addDirectoryItems'][0][2][0], [])
        self.assertEqual(self.env.builtins, ['Container.Refresh'], 'once: an empty list refreshes nothing more')

    def test_an_old_copy_whose_rebuild_is_empty_keeps_its_file(self):
        """Rebuilt only because it is old: an empty answer may be a service that did not answer."""
        self.open()
        path = next((self.env.profile / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['created'] -= 5 * 3600
        path.write_bytes(marshal.dumps(data))
        self.env.count = 0
        self.assertEqual(self.labels(self.open())[0], 'Movie 0')
        self.assertEqual(self.env.built, 2)
        self.assertTrue(path.is_file())
        self.assertEqual(self.env.builtins, [])

    def test_the_early_path_tells_the_route_why_the_copy_is_being_rebuilt(self):
        self.env.parent['Container.PluginName'] = ''                       # a home row
        self.env.opens_window = False
        self.open()
        argv = ['plugin://plugin.video.pov/', '9', self.QUERY]
        c = sqlite3.connect(str(self.env.profile / 'watched.db'))
        c.execute("insert into watched_status values ('movie','1',0,0,'2026-10-17 10:00:00','x')")
        c.commit(); c.close()
        fake_pov = types.SimpleNamespace(kodi_utils=self.env.ku)
        with mock.patch.dict(sys.modules, {'modules': fake_pov, 'modules.kodi_utils': self.env.ku}):
            self.env.sent = []
            self.env.labels_gui = dict(self.env.parent)
            self.assertFalse(self.m.serve_early(argv))                     # shown; POV rebuilds it
            self.assertIs(self.m.EARLY[9][2], True, 'a change of the viewer\'s own state, not age')
        self.env.count = 0
        self.env.sent = []
        self.routing(types.SimpleNamespace(argv=argv))
        self.assertEqual(list((self.env.profile / 'povil_snapshots').glob('*.snap')), [])
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'], 'the home rows are asked again')


class NextRowTests(unittest.TestCase):
    """The home's row of the next episodes: made of itself where it can be, by one script, and before it is asked for."""
    QUERY = '?mode=build_next_episode&widget_limit=4&name=x&povil_rtl=1'
    NEVER = '1970-01-01T00:00:00Z'

    def setUp(self):
        SnapshotTests.setUp(self)
        self.env.parent = {'Container.PluginName': '', 'Container.FolderPath': ''}
        self.env.opens_window = False
        for name in ('pov_next_known', 'pov_next_history', 'pov_widget_budget'):
            spec = importlib.util.spec_from_file_location(name, MOD.with_name(name + '.py'))
            sys.modules[name] = importlib.util.module_from_spec(spec)       # (setUp's patch takes them away again)
            spec.loader.exec_module(sys.modules[name])
        spec = importlib.util.spec_from_file_location('pov_list_snapshot', MOD)
        self.m = sys.modules['pov_list_snapshot'] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.routing = self.m.wrap(self.menu, {'kodi_utils': self.env.ku})
        sys.modules['caches'] = types.ModuleType('caches')
        sys.modules['caches.watched_cache'] = types.SimpleNamespace(get_resumetime=self.place)
        self.places, self.made, self.text, self.favourites = {}, [], 'a', []
        for show in range(6):
            self.watch(show, 1, 5 + show)
        self.watch(9, 1, 15)                                    # there is nothing after it, and that is known
        known = sys.modules['pov_next_known'].Known(str(self.env.profile))
        known.learn('9', 1, 1, 'n')
        known.save()
        self.open()
        self.assertEqual(self.made, ['5', '4', '3', '2'])
        self.made.clear()

    open = SnapshotTests.open

    def write(self, *statement, name='mdblcache.db'):
        con = sqlite3.connect(str(self.env.profile / name))
        con.execute(*statement)
        con.commit(); con.close()

    def watch(self, show, episode, days):
        """so many days after the first of December"""
        self.write('insert into watched_status values (?,?,1,?,?,?)', ('episode', str(show), episode, '2026-12-%02dT20:00:00Z' % days, 'x'))

    def place(self, bookmarks, show, season, episode):
        return bookmarks.get((show, season, episode), ('0', '0'))

    def menu(self, sys_obj):
        """What POV does (menus/episodes.py), with our row in it."""
        con = sqlite3.connect(str(self.env.profile / 'mdblcache.db'))
        rows = [dict(id=show, season=1, episode=episode, last_played=at) for show, episode, at in con.execute(
            "select media_id, max(episode), max(last_played) from watched_status where db_type='episode' group by media_id")]
        con.close()
        rows += [dict(id=show, season=1, episode=0, unwatched=True) for show in self.favourites]
        menu = types.SimpleNamespace(is_widget=True, list_type='next_episode_pov', params={'widget_limit': '4'}, resinsert=self.NEVER,
                                     list=rows, items=[], bookmarks=dict(self.places),
                                     nextep_settings=dict(sort_key='pov_last_played', sort_direction=True))

        def worker():
            for row in menu.list:
                self.made.append(row['id'])
                if row['id'] == '9':
                    continue
                second, percent = self.place(menu.bookmarks, row['id'], 1, row['episode'] + 1)
                tile = self.env.ku.make_listitem()
                tile.addContextMenuItems([('mark', 'x')] + [('clear', 'x')] * (percent != '0'))
                tile.setProperties(dict(pov_last_played=row.get('last_played', self.NEVER), pov_unaired='false',
                                        pov_first_aired='2026-01-01', watchedprogress=percent))
                tile.setLabel('%s:%d %s' % (row['id'], row['episode'] + 1, self.text))
                if float(second) or float(percent):
                    tile.getVideoInfoTag().setResumePoint(float(second) or float(percent) * 1200 / 100, 1200.0)
                menu.append(('plugin://plugin.video.pov/?mode=play_media&mediatype=episode&tmdb_id=%s&season=1&episode=%d' % (
                    row['id'], row['episode'] + 1), tile, False))
            menu.items.sort(key=lambda row: row[1].getProperty('pov_last_played'), reverse=True)
            return menu.items
        self.env.built += 1
        handle = int(sys_obj.argv[1])
        rows = sys.modules['pov_widget_budget'].wrap_next_episode_worker(menu, worker)()
        self.home = 'pov' not in self.env.ku.get_infolabel('Container.PluginName')
        self.env.xbmcplugin.addDirectoryItems(handle, rows)
        self.env.xbmcplugin.setContent(handle, 'episodes')
        self.env.xbmcplugin.endOfDirectory(handle, cacheToDisc=None)

    def shown(self, sent=None):
        rows = [call for call in (self.env.sent if sent is None else sent) if call[0] == 'addDirectoryItems'][-1][2][0]
        return [next(entry[1] for entry in reversed(tile.log) if entry[0] == 'setLabel') for _, tile, _ in rows]

    def saved(self):
        path, = (self.env.profile / 'povil_snapshots').glob('*.snap')
        return path, rec_load(path)

    def test_after_an_episode_only_its_own_title_is_built(self):
        self.text = 'b'
        self.watch(3, 2, 20)
        self.open()
        self.assertEqual(self.made, ['3'])
        self.assertEqual(self.shown(), ['3:3 b', '5:2 a', '4:2 a', '2:2 a'])
        self.assertEqual([tile.getProperty('pov_last_played')[:10] for _, tile, _ in self.env.sent[0][2][0]],
                         ['2026-12-20', '2026-12-10', '2026-12-09', '2026-12-07'])
        self.assertEqual([entry[:2] for _, tile, _ in self.env.sent[0][2][0] for entry in tile.log if entry[0] == 'addContextMenuItems'],
                         [('addContextMenuItems', [('mark', 'x')])] * 4)
        self.made.clear()
        self.open()                                             # and the new row is shown from its copy
        self.assertEqual((self.made, self.shown()), ([], ['3:3 b', '5:2 a', '4:2 a', '2:2 a']))
        self.watch(2, 1, 25)                                    # an old one seen again: the same title, in another place
        self.open()
        self.assertEqual((self.made, self.shown()), ([], ['2:2 a', '3:3 b', '5:2 a', '4:2 a']))

    def test_a_show_that_comes_into_the_row_is_built_and_the_copy_does_not_grow(self):
        for number, show in enumerate((0, 1, 2, 3, 4, 5, 0, 1)):
            self.watch(show, 2 + number // 6, 20 + number)
            self.made.clear()
            self.open()
            self.assertEqual(self.made, [str(show)])
            _, data = self.saved()
            self.assertEqual({len(ops) for ops in data['items']}, {3})
            self.assertEqual(len(data['items']), 4)
        self.assertEqual([label[0] for label in self.shown()], ['1', '0', '5', '4'])

    def test_a_title_that_pov_would_build_otherwise_now_is_built(self):
        self.places['4', 1, 2] = ('300', '25')                  # stopped in its middle, on this device
        self.write("insert into progress values ('episode','4',1,2,25,300,'2026-12-20',7)")
        self.open()
        self.assertEqual(self.made, ['4'])
        said = self.saved()[1]['items']
        self.assertEqual(sum(op[1] == 'setResumePoint' for ops in said for op in ops), 1)
        for places, second in ((('300', '25'), []), (('360', '30'), ['4']), (('0', '30'), []), (('0', '40'), ['4']), (('0', '0'), ['4']), (('0', '0'), []),
                               (('20', '0'), ['4']), (('300', '25'), ['4']), (('310', '25'), ['4']), (('310', '25'), [])):
            with self.subTest(places):
                self.made.clear()
                self.places['4', 1, 2] = places
                self.write('update progress set last_played = ?', (repr(time.time()),))
                self.open()
                self.assertEqual(self.made, second)

    def test_a_favourite_nobody_began_is_another_title_than_a_show_in_its_middle(self):
        self.favourites = ['7']
        self.write("insert into favorites values ('tvshow','7','x')", name='watched.db')
        for show in range(1, 6):
            self.write('delete from watched_status where media_id = ?', (str(show),))
        self.open()
        self.assertEqual(self.shown(), ['0:2 a', '7:1 a'])
        self.made.clear()
        self.favourites = []
        self.write("delete from favorites", name='watched.db')
        self.watch(7, 0, 28)                                    # (a special: what comes next is the same episode)
        self.open()
        self.assertEqual(self.made, ['7'])

    def test_nothing_is_taken_over_when_the_texts_may_be_others(self):
        path, data = self.saved()
        for change in (lambda: (self.env.profile / 'settings.xml').write_text('<settings><x/></settings>'),
                       lambda: path.write_bytes(marshal.dumps(dict(data, day='2026-01-01')))):
            change()
            self.watch(3, len(self.made) + 2, 20)
            self.made.clear()
            self.open()
            self.assertEqual(sorted(self.made), ['2', '3', '4', '5'])
        path, data = self.saved()
        data['items'][1] = [op for op in data['items'][1] if op[1] != 'setProperties']       # a title of which nobody can say when it was watched
        path.write_bytes(marshal.dumps(data))
        self.watch(0, 5, 28)
        self.made.clear()
        self.open()
        self.assertEqual(len(self.made), 2)

    def test_a_copy_is_as_old_as_its_oldest_title_and_grows_old_like_any_list(self):
        path, data = self.saved()
        path.write_bytes(marshal.dumps(dict(data, created=data['created'] - 2 * 3600)))
        self.open()
        self.assertEqual((self.made, self.env.built), ([], 1))  # nothing it is made of has changed
        path.write_bytes(marshal.dumps(dict(data, created=data['created'] - 3000)))
        self.watch(3, 2, 20)
        self.open()
        self.assertEqual(self.made, ['3'])
        self.assertAlmostEqual(self.saved()[1]['created'], data['created'] - 3000, delta=5)
        path.write_bytes(marshal.dumps(dict(self.saved()[1], created=data['created'] - 3 * 3600 - 60)))
        self.made.clear()
        self.text = 'c'
        self.env.xbmcgui.Window = lambda number: types.SimpleNamespace(getProperty=lambda name: '', setProperty=lambda *args: None)
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda seconds: False)
        self.env.xbmc.Player = lambda: types.SimpleNamespace(isPlayingVideo=lambda: False)
        sent = self.open()
        self.assertEqual(self.shown(sent)[0], '3:3 a')          # at once, and behind it anew
        self.assertEqual(sorted(self.made), ['2', '3', '4', '5'])
        self.assertEqual(self.shown(self.open())[0], '3:3 c')

    def test_the_time_of_the_last_film_does_not_make_it_another_row(self):
        for more in ('&povil_t=&povil_p=', '&povil_t=123.4&povil_p=99', '&povil_p=5&povil_retry=1'):
            self.open(self.QUERY + more)
            self.assertEqual((self.made, self.shown()), ([], ['5:2 a', '4:2 a', '3:2 a', '2:2 a']))
        self.assertEqual(len(list((self.env.profile / 'povil_snapshots').glob('*.snap'))), 1)
        self.open(self.QUERY.replace('=4', '=5'))
        self.assertEqual(len(list((self.env.profile / 'povil_snapshots').glob('*.snap'))), 2)

    def test_only_what_the_row_shows_has_it_built_anew(self):
        self.write("insert into watched_status values ('movie','1',0,0,'2026-12-28T10:00:00Z','x')")
        self.write("insert into progress values ('movie','1',0,0,50,3000,'2026-12-28T10:00:00Z',3)")
        self.write("insert into favorites values ('movie','1','x')", name='watched.db')
        self.open()
        self.assertEqual(self.env.built, 1)
        self.write("insert into progress values ('episode','4',1,2,25,300,'2026-12-20',0)")
        self.open()
        self.assertEqual(self.env.built, 2)
        self.write("update progress set resume_id = 77")        # the number the service gives a place that was kept here
        self.open()
        self.assertEqual(self.env.built, 2)
        self.write("update progress set curr_time = 301 where db_type = 'episode'")
        self.open()
        self.assertEqual(self.env.built, 3)

    # --- before it is asked for

    def ahead(self, query=None, handle=-1):
        self.env.sent = []
        self.env.labels_gui = {'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': 'plugin://plugin.video.pov/?mode=x'}
        argv = ['plugin://plugin.video.pov/', str(handle), (query or self.QUERY) + '&povil_ahead=1']
        self.assertFalse(self.m.serve_early(argv))
        self.routing(types.SimpleNamespace(argv=argv))
        return self.env.sent

    def outdated(self):
        return list(self.m.outdated(str(self.env.profile), self.m._versions(self.env.xbmcaddon)))

    def test_a_row_whose_history_has_changed_is_built_before_somebody_asks(self):
        said = []
        self.env.xbmcgui.Window = lambda number: types.SimpleNamespace(getProperty=lambda name: '', setProperty=lambda name, value: said.append(name))
        self.assertEqual(self.outdated(), [])
        self.watch(3, 2, 20)
        self.assertEqual(self.outdated(), [self.QUERY])
        self.assertEqual(self.ahead(), [])                      # nothing is sent, whatever stands on the screen
        self.assertEqual((self.made, self.env.built, self.home), (['3'], 2, True))
        self.assertEqual(self.outdated(), [])
        self.assertEqual(self.env.builtins, [])                 # (the rows on the screen have been told already)
        self.assertEqual(said, [])                              # and no trailer is kept away, as for something the viewer does
        self.open()
        self.assertEqual((self.env.built, self.shown()[0]), (2, '3:3 a'))

    def test_what_nobody_has_told_the_screen_is_told(self):
        path, data = self.saved()
        for change in (dict(data, day='2026-01-01'), dict(data, deps=dict(data['deps'], povil_next_front='another'))):
            self.env.builtins.clear()
            path.write_bytes(marshal.dumps(change))
            self.assertEqual(self.outdated(), [self.QUERY])
            self.ahead()
            self.assertEqual(self.env.builtins, [])             # (the same titles)
            path.write_bytes(marshal.dumps(change))
            self.text += 'b'
            if 'povil_next_front' in str(change['deps'].get('povil_next_front')) or change['day'] == data['day']:
                self.watch(3, len(self.text), 20)
            self.ahead()
            self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'])
            path, data = self.saved()

    def test_an_episode_that_came_out_meanwhile(self):
        """Nothing was watched and no setting changed: only what stands in front says that there is something new."""
        later = time.time() + 600                               # (a file of this very moment has no signature yet)
        before = self.m._stat_sig(str(self.env.profile), later)
        known = sys.modules['pov_next_known'].Known(str(self.env.profile))
        known.learn('9', 1, 1, 'a', time.strftime('%Y-%m-%d'), following=(1, 2))
        self.assertTrue(known.save())
        self.assertNotIn(self.m._stat_sig(str(self.env.profile), later), (None, before))
        for number, show in enumerate(('9', '0')):              # ...and then of another show
            if number:
                known.learn(show, 1, 5, 'a', time.strftime('%Y-%m-%d'), following=(1, 6))
                self.assertTrue(known.save())
            self.assertEqual(self.outdated(), [self.QUERY])
            self.open()
            self.assertEqual((self.env.built, self.outdated()), (2 + number, []))

    def test_a_row_that_came_out_empty_ahead_keeps_its_copy_until_somebody_looks(self):
        """Nobody sees it, and an empty answer may be a service that did not answer."""
        path, _ = self.saved()
        self.write("delete from watched_status")
        self.ahead()
        self.assertEqual((self.env.built, path.exists(), self.env.builtins), (2, True, []))
        self.open()
        self.assertFalse(path.exists())

    def test_it_is_not_built_twice_nor_for_a_child(self):
        path, _ = self.saved()
        self.watch(3, 2, 20)
        busy = path.with_name(path.name + self.m.BUSY)
        busy.write_bytes(str(os.getpid()).encode() + self.m.AT_ONCE)
        self.assertEqual((self.ahead(), self.env.built), ([], 1))
        busy.unlink()
        self.env.age_guard.active_policy = lambda: {'age': 7}
        self.assertEqual((self.ahead(), self.env.built), ([], 1))
        self.env.age_guard.active_policy = lambda: None
        self.assertEqual((self.ahead(), self.env.built), ([], 2))
        self.assertFalse(busy.exists())

    def test_the_rows_somebody_uses(self):
        store = self.env.profile / 'povil_snapshots'
        going_on = store / self.m.GOING_ON
        self.assertEqual(going_on.read_text('utf-8'), '%s %s' % (self.m._today(), self.QUERY))
        self.open('?mode=build_movie_list&action=tmdb_movies_popular')
        self.env.parent = {'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': 'plugin://plugin.video.pov/?mode=x'}
        self.open('?mode=build_next_episode')                   # (the whole list, from POV's menu)
        self.assertEqual(list(self.m._going_on(str(store))), [self.QUERY])
        self.watch(3, 2, 20)
        going_on.write_text('2026-01-01 ' + self.QUERY, 'utf-8')
        self.assertEqual(self.outdated(), [])                   # nobody has looked at it for a long time
        going_on.write_text('\n'.join('%s ?mode=build_next_episode&name=%d' % (time.strftime('%Y-%m-%d', time.localtime(time.time() - 86400 * (1 + n))), n)
                                      for n in range(self.m.GOING_ON_ROWS)), 'utf-8')
        self.m._note_row(str(store), self.QUERY)                # the one not used for longest goes
        self.assertEqual(list(self.m._going_on(str(store))), [self.QUERY] + ['?mode=build_next_episode&name=%d' % n for n in range(self.m.GOING_ON_ROWS - 1)])
        going_on.write_bytes(b'\xff\xfe\n\n2026')
        self.assertEqual(self.outdated(), [])
        self.env.parent = {'Container.PluginName': '', 'Container.FolderPath': ''}
        for number in range(12):
            self.open(self.QUERY + str(number))
        self.assertEqual(len(self.m._going_on(str(store))), self.m.GOING_ON_ROWS)
        self.open()                                             # shown from its copy: used today too
        self.assertIn(self.QUERY, self.m._going_on(str(store)))
        early = types.SimpleNamespace(**vars(self.env.ku))
        with mock.patch.dict(sys.modules, {'modules': types.SimpleNamespace(kodi_utils=early)}):
            going_on.unlink()
            self.assertTrue(self.m.serve_early(['plugin://plugin.video.pov/', '8', self.QUERY]))
            self.assertEqual(list(self.m._going_on(str(store))), [self.QUERY])

    # --- one script

    def two(self, wait):
        """Kodi asks a second time while the first script builds."""
        spec = importlib.util.spec_from_file_location('snap_test_3', MOD)
        other = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(other)
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=wait)
        argv = ['plugin://plugin.video.pov/', '8', self.QUERY]
        with mock.patch.dict(sys.modules, {'modules': types.SimpleNamespace(kodi_utils=self.env.ku)}):
            return other, other.serve_early(argv)

    def test_the_second_request_waits_for_the_first_and_shows_its_row(self):
        self.watch(3, 2, 20)
        waits = []

        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                self.routing(types.SimpleNamespace(argv=['plugin://plugin.video.pov/', '7', self.QUERY]))
                self.assertEqual(self.shown()[0], '3:3 a')
                self.env.sent.clear()
            return False
        self.assertFalse(self.m.serve_early(['plugin://plugin.video.pov/', '7', self.QUERY]))       # goes on to POV
        other, answered = self.two(wait)
        self.assertTrue(answered)
        self.assertEqual((waits, self.made, other.HELD), ([.1] * 3, ['3'], []))
        self.assertEqual((self.shown()[0], self.env.sent[-1][1]), ('3:3 a', 8))

    def test_it_does_not_wait_for_ever_nor_for_one_that_will_build_later(self):
        self.watch(3, 2, 20)
        path, _ = self.saved()
        busy = path.with_name(path.name + self.m.BUSY)
        clock, waits = [time.time()], []

        def wait(seconds):
            waits.append(seconds)
            clock[0] += seconds
            return False
        with mock.patch.object(time, 'time', lambda: clock[0]):
            for said, longest in ((str(os.getpid()).encode() + self.m.AT_ONCE, self.m.WAIT_S), (str(os.getpid()).encode(), 0)):
                busy.write_bytes(said)
                os.utime(busy, (clock[0], clock[0]))
                waits.clear()
                other, answered = self.two(wait)
                self.assertFalse(answered)
                self.assertAlmostEqual(sum(waits), longest, delta=.2)
        busy.write_bytes(str(os.getpid()).encode() + self.m.AT_ONCE)
        waits.clear()
        self.assertFalse(self.two(lambda seconds: waits.append(seconds) or True)[1])        # Kodi closes
        self.assertEqual(waits, [.1])
        busy.unlink()

    def test_povs_own_route_waits_too(self):
        path, _ = self.saved()
        path.unlink()
        busy = path.with_name(path.name + self.m.BUSY)
        busy.write_bytes(str(os.getpid()).encode() + self.m.AT_ONCE)
        waits = []

        def wait(seconds):
            waits.append(seconds)
            busy.unlink()
            self.env.xbmc.Monitor = None
            self.ahead()
            return False
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=wait)
        self.open()
        self.assertEqual((waits, self.env.built, self.shown()), ([.1], 2, ['5:2 a', '4:2 a', '3:2 a', '2:2 a']))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        SnapshotTests.setUp(self)

    def crc(self, **settings):
        lines = ['<settings version="2">'] + ['    <setting id="%s">%s</setting>' % row if row[1] else '    <setting id="%s" default="true" />' % row[0]
                                              for row in (dict({'trakt.token': 'a', 'mdblist.token': '', 'rd.token': 'b', 'rd.expires': '20'}, **settings)).items()]
        return self.m._settings_crc('\r\n'.join(lines + ['</settings>']).encode())

    def test_a_key_that_was_renewed_is_the_same_account(self):
        same = self.crc()
        for more in ({'trakt.token': 'c'}, {'rd.token': 'longer than before'}, {'trakt.refresh': ''}):
            now = self.crc(**more)
            (self.assertNotEqual if 'trakt.refresh' in more else self.assertEqual)(now, same, more)
        for more in ({'trakt.token': ''}, {'mdblist.token': 'x'}, {'rd.expires': '19'}, {'other': '1'}):
            self.assertNotEqual(self.crc(**more), same, more)

    def test_saved_lists_survive_it(self):
        path = self.env.profile / 'settings.xml'
        path.write_text('<settings>\n<setting id="mdblist.token">one</setting>\n<setting id="x">1</setting>\n</settings>')
        SnapshotTests.open(self, SnapshotTests.QUERY)
        path.write_text('<settings>\n<setting id="mdblist.token">two!</setting>\n<setting id="x">1</setting>\n</settings>')
        SnapshotTests.open(self, SnapshotTests.QUERY)
        self.assertEqual(self.env.built, 1)
        path.write_text('<settings>\n<setting id="mdblist.token"></setting>\n<setting id="x">1</setting>\n</settings>')
        SnapshotTests.open(self, SnapshotTests.QUERY)
        self.assertEqual(self.env.built, 2)


class IdanPlusTests(unittest.TestCase):
    URL = '?mode=1&url=&module=&moredata='

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = Env(tmp.name)
        (self.env.root / 'addon_data' / 'plugin.video.idanplus').mkdir(parents=True)
        (self.env.root / 'addon_data' / 'plugin.video.idanplus' / 'settings.xml').write_text('<settings/>')
        self.env.labels_gui['Container.PluginName'] = ''                   # home row
        self.built = 0
        self.title = 'Channel'
        env = self.env

        def route(query):
            self.built += 1
            for n in range(3):
                li = sys.modules['xbmcgui'].ListItem('%s %d' % (self.title, n))
                li.setArt({'thumb': 't%d.png' % n})
                env.xbmcplugin.addDirectoryItem(handle=7, url='plugin://x/?c=%d' % n, listitem=li, isFolder=False)
            env.xbmcplugin.endOfDirectory(7)
        main = types.SimpleNamespace(route=route)
        common = types.SimpleNamespace(PlayStream=lambda *a, **k: None)
        lib = types.SimpleNamespace(common=common)
        mods = dict(self.env.modules(), **{'resources': types.SimpleNamespace(main=main, lib=lib),
                                           'resources.main': main, 'resources.lib': lib,
                                           'resources.lib.common': common})
        self.patch = mock.patch.dict(sys.modules, mods)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        spec = importlib.util.spec_from_file_location('snap_idan', MOD)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def call(self, query=None):
        self.env.sent = []
        return self.m.idanplus(['plugin://plugin.video.idanplus/', '7', query or self.URL])

    def rows(self):
        out = []
        for x in self.env.sent:
            if x[0] == 'addDirectoryItem':
                out.append((x[2][0], x[2][1].ctor[0], x[2][2]))
            elif x[0] == 'addDirectoryItems':           # a replay sends them in one call
                out.extend((u, li.ctor[0], f) for u, li, f in x[2][0])
        return out

    def test_a_home_row_is_saved_then_served_without_idan_plus(self):
        self.assertTrue(self.call())
        first = self.rows()
        self.assertTrue(self.call())
        self.assertEqual(self.built, 1)
        self.assertEqual(self.rows(), first)
        self.assertEqual(first[0], ('plugin://x/?c=0', 'Channel 0', False))

    VOD = '?mode=2&url=x&module=keshet&moredata='

    def age(self, seconds):
        """Every saved row is that much older (the order a folder lists its
        files in is the file system's business)."""
        for path in (self.env.root / 'addon_data' / 'plugin.video.idanplus' / 'povil_snapshots').glob('*.snap'):
            data = rec_load(path); data['created'] -= seconds
            path.write_bytes(marshal.dumps(data))

    def kodi(self, playing=False, play_started=0.0):
        """A home window and a player to ask, as Kodi has."""
        props = self.props = {'povil.play.started': repr(play_started) if play_started else ''}
        self.env.xbmcgui.Window = lambda _id: types.SimpleNamespace(
            getProperty=lambda k: props.get(k, ''), setProperty=lambda k, v: props.__setitem__(k, v))
        self.env.xbmc.Player = lambda: types.SimpleNamespace(isPlayingVideo=lambda: playing)
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda s: False)
        self.logged = []
        self.env.xbmc.log = lambda msg, *a: self.logged.append(msg)

    def test_an_old_copy_is_shown_rebuilt_and_the_rows_refreshed(self):
        self.call(self.VOD)
        self.age(7 * 3600)
        self.title = 'New'
        self.assertTrue(self.call(self.VOD))
        self.assertEqual(self.rows()[0][1], 'Channel 0')                   # shown at once
        self.assertEqual(self.built, 2)
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'])
        self.call(self.VOD)
        self.assertEqual(self.rows()[0][1], 'New 0')
        self.assertEqual(self.built, 2)

    def test_a_programme_list_is_fresh_for_hours(self):
        for query in (self.VOD, '?mode=1&url=x&module=kan&moredata='):    # a module makes it a programme list
            self.built = 0
            self.title = 'Channel'
            self.call(query)
            self.age(3600)
            self.title = 'New'
            self.assertTrue(self.call(query))
            self.assertEqual(self.rows()[0][1], 'Channel 0')
            self.assertEqual(self.built, 1)
            self.assertEqual(self.env.builtins, [])

    def test_an_old_live_row_is_built_anew_and_no_other_row_reloads(self):
        # Field (FENtastic): ten seconds into every start, and after every
        # return from a video, the visible movie rows loaded again, because
        # the live-TV row's 'now playing' text had changed and a changed row
        # refreshes every home row.
        self.kodi()
        for query in (self.URL, '?mode=3&url=&module=&moredata=', '?mode=1&url&module&moredata'):
            self.built = 0
            self.title = 'Channel'
            self.env.builtins[:] = []
            self.call(query)
            self.age(600)
            self.title = 'Now playing'
            self.logged[:] = []
            self.assertTrue(self.call(query))
            self.assertEqual([r[1] for r in self.rows()], ['Now playing %d' % n for n in range(3)])   # never the old programme
            self.assertEqual([x[0] for x in self.env.sent].count('endOfDirectory'), 1)
            self.assertEqual(self.built, 2)
            self.assertEqual(self.env.builtins, [])                        # no home-wide refresh
            self.assertTrue(any('built idanplus live items=3' in m and 'sent=new' in m for m in self.logged), self.logged)
            self.assertTrue(self.call(query))                              # fresh again: served
            self.assertEqual(self.rows()[0][1], 'Now playing 0')
            self.assertEqual(self.built, 2)

    def test_a_fresh_live_row_is_still_served_from_its_copy(self):
        self.call()
        self.age(60)
        self.title = 'Later'
        self.assertTrue(self.call())
        self.assertEqual(self.rows()[0][1], 'Channel 0')
        self.assertEqual(self.built, 1)
        self.assertEqual(self.env.builtins, [])

    def test_a_live_row_changed_in_idan_plus_is_built_anew_too(self):
        self.kodi()
        self.call()
        (self.env.root / 'addon_data' / 'plugin.video.idanplus' / 'favorites.json').write_text('[{"name": "x"}]')
        self.title = 'Edited'
        self.assertTrue(self.call())
        self.assertEqual(self.rows()[0][1], 'Edited 0')
        self.assertEqual(self.env.builtins, [])

    def test_an_old_live_row_is_served_as_it_is_while_a_video_plays(self):
        for query, state in ((self.URL, {'playing': True}),
                             ('?mode=3&url=&module=&moredata=', {'play_started': time.time() - 5})):
            self.kodi(**state)
            self.built = 0
            self.title = 'Channel'
            self.call(query)
            self.age(600)
            self.title = 'Now playing'
            self.assertTrue(self.call(query))
            self.assertEqual(self.rows()[0][1], 'Channel 0')               # the copy, no build
            self.assertEqual(self.built, 1)
            self.assertEqual(self.env.builtins, [])
            self.kodi()                                                    # the video is over
            self.assertTrue(self.call(query))
            self.assertEqual(self.rows()[0][1], 'Now playing 0')
            self.assertEqual(self.built, 2)

    def test_an_old_live_row_asked_under_a_trailer_is_built(self):
        """What is on now: the trailer behind the posters is no film (0.5.103)."""
        trailer, on = 'http://hoRHBV0m1hw@127.0.0.1:50152/youtube/manifest/dash?file=x.mpd', {}
        self.kodi()
        self.env.xbmc.Player = lambda: types.SimpleNamespace(
            isPlaying=lambda: True, isPlayingVideo=lambda: True, getPlayingFile=lambda: on['file'])
        self.props['povil.tr.file'] = on['file'] = trailer
        with mock.patch.object(sys, 'path', [str(MOD.parent)] + sys.path):
            self.call()
            self.age(600)
            self.title = 'On now'
            self.assertTrue(self.call())
            self.assertEqual(self.rows()[0][1], 'On now 0')
            self.age(600)
            self.title = 'Later'
            on['file'] = 'http://box.example/film.mkv'
            self.assertTrue(self.call())
            self.assertEqual(self.rows()[0][1], 'On now 0')                # over a film: the copy, no build

    def forget_failure(self):
        """As when the two minutes after a failed build have passed."""
        self.props.clear()

    def test_a_live_build_that_fails_or_is_empty_leaves_the_last_copy(self):
        self.kodi()
        self.call()
        good = sys.modules['resources.main'].route

        def crash(query):
            raise KeyError('epg')

        def empty(query):
            self.env.xbmcplugin.endOfDirectory(7)
        for broken, note in ((crash, 'new list: KeyError'), (empty, 'new list: empty')):
            self.age(600)
            self.forget_failure()
            sys.modules['resources.main'].route = broken
            self.logged[:] = []
            self.assertTrue(self.call())                                   # never an error, never an empty row
            self.assertEqual([r[1] for r in self.rows()], ['Channel %d' % n for n in range(3)])
            self.assertEqual([x[0] for x in self.env.sent].count('endOfDirectory'), 1)
            self.assertEqual(self.env.builtins, [])
            self.assertTrue(any('sent=last copy' in m and note in m for m in self.logged), self.logged)
        sys.modules['resources.main'].route = good
        self.title = 'Back'
        self.age(600)
        self.forget_failure()
        self.assertTrue(self.call())                                       # and the next good build is shown
        self.assertEqual(self.rows()[0][1], 'Back 0')

    def test_a_failed_live_build_is_not_repeated_on_every_request(self):
        self.kodi()
        self.call()
        self.age(600)
        tries = []

        def crash(query):
            tries.append(1)
            raise KeyError('epg')
        sys.modules['resources.main'].route = crash
        for _ in range(3):                                                 # three home loads in a row
            self.assertTrue(self.call())
            self.assertEqual(self.rows()[0][1], 'Channel 0')
        self.assertEqual(len(tries), 1)
        self.forget_failure()                                              # two minutes later it is tried again
        self.assertTrue(self.call())
        self.assertEqual(len(tries), 2)

    def test_a_live_row_that_cannot_be_sent_at_all_still_ends_the_request(self):
        self.kodi()
        self.call()
        self.age(600)
        path = next((self.env.root / 'addon_data' / 'plugin.video.idanplus' / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['items'] = []                          # the last copy is damaged
        path.write_bytes(marshal.dumps(data))

        def crash(query):
            raise KeyError('epg')
        sys.modules['resources.main'].route = crash                        # and the build fails
        self.assertTrue(self.call())
        ends = [x for x in self.env.sent if x[0] == 'endOfDirectory']
        self.assertEqual(len(ends), 1)
        self.assertEqual(ends[0][2], (False,))
        self.assertEqual(self.rows(), [])
        self.assertTrue(any('sent=nothing' in m and 'new list: KeyError' in m for m in self.logged), self.logged)

    def test_a_new_live_list_that_fails_while_being_sent_is_not_kept(self):
        self.kodi()
        self.call()
        self.age(600)
        self.title = 'Now playing'
        real = self.env.xbmcplugin.addDirectoryItems
        state = {'fail': True}

        def flaky(handle, items, *a, **k):
            if state['fail']:
                raise RuntimeError('kodi')
            return real(handle, items, *a, **k)
        self.env.xbmcplugin.addDirectoryItems = flaky
        self.assertTrue(self.call())
        ends = [x for x in self.env.sent if x[0] == 'endOfDirectory']
        self.assertEqual([e[2] for e in ends], [(False,)])                 # ended once, as failed
        self.assertTrue(any('send failed, new: RuntimeError' in m for m in self.logged), self.logged)
        state['fail'] = False
        self.assertTrue(self.call())                                       # what is on disk is still the last good copy
        self.assertEqual(self.rows()[0][1], 'Channel 0')
        self.forget_failure()
        self.assertTrue(self.call())                                       # and the next build is sent and kept
        self.assertEqual(self.rows()[0][1], 'Now playing 0')

    def test_playing_from_a_home_row_gets_a_real_listitem_and_saves_nothing(self):
        resolved = []
        env = self.env
        env.xbmcplugin.setResolvedUrl = lambda handle, *a, **k: resolved.append((a, k)) or True
        common = types.SimpleNamespace()

        def play_stream(url, quality='best', name='', iconimage='', adaptive=False):
            li = sys.modules['xbmcgui'].ListItem(name, path=url)
            env.xbmcplugin.setResolvedUrl(handle=7, succeeded=True, listitem=li)
        common.PlayStream = play_stream

        def route(query):
            sys.modules['resources.lib.common'].PlayStream('http://x/live.m3u8', name='ch')
            env.xbmcplugin.endOfDirectory(7)
        main = types.SimpleNamespace(route=route)
        lib = types.SimpleNamespace(common=common)
        with mock.patch.dict(sys.modules, {'resources.main': main, 'resources.lib': lib,
                                           'resources.lib.common': common,
                                           'resources': types.SimpleNamespace(main=main, lib=lib)}):
            self.assertTrue(self.call('?mode=3&module=keshet&url=x'))
        self.assertIsInstance(resolved[0][1]['listitem'], FakeListItem)    # not a recording proxy
        self.assertIs(common.PlayStream, play_stream)
        self.assertFalse(list((self.env.root / 'addon_data' / 'plugin.video.idanplus').rglob('*.snap')))

    def test_favourites_and_channel_edits_rebuild_the_row(self):
        self.call(); self.call()
        self.assertEqual(self.built, 1)
        data = self.env.root / 'addon_data' / 'plugin.video.idanplus'
        (data / 'favorites.json').write_text('[{"name": "x"}]')
        self.call()
        self.assertEqual(self.built, 2)
        (data / 'displayChannels.json').write_text('[1, 2]')
        self.call()
        self.assertEqual(self.built, 3)
        self.call()
        self.assertEqual(self.built, 3)

    def test_a_damaged_idan_plus_record_is_rebuilt_at_once(self):
        self.call()
        path = next((self.env.root / 'addon_data' / 'plugin.video.idanplus' / 'povil_snapshots').glob('*.snap'))
        data = rec_load(path); data['items'] = []
        path.write_bytes(marshal.dumps(data))
        self.assertTrue(self.call())
        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(self.built, 2)

    def test_items_dropped_after_adding_keep_their_own_content(self):
        env = self.env

        def route(query):
            self.built += 1
            for n in range(50):          # each ListItem is dropped right after it is added
                env.xbmcplugin.addDirectoryItem(handle=7, url='plugin://x/?c=%d' % n,
                                                listitem=sys.modules['xbmcgui'].ListItem('Show %d' % n), isFolder=True)
            env.xbmcplugin.endOfDirectory(7)
        sys.modules['resources.main'].route = route
        shown = []
        # Like Kodi: the item is copied, the Python object is not kept.
        env.xbmcplugin.addDirectoryItem = lambda handle, url, listitem, isFolder=False, *a: shown.append(
            listitem.ctor[0]) or True
        env.xbmcplugin.addDirectoryItems = lambda handle, items, total=0: shown.extend(
            li.ctor[0] for _u, li, _f in items) or True
        self.call()
        shown[:] = []
        self.call()
        self.assertEqual(self.built, 1)
        self.assertEqual(shown, ['Show %d' % n for n in range(50)])

    def test_replayed_items_are_offscreen_and_sent_in_one_call(self):
        self.call(); self.call()
        batches = [x for x in self.env.sent if x[0] == 'addDirectoryItems']
        self.assertEqual(len(batches), 1)
        self.assertEqual([x[0] for x in self.env.sent].count('addDirectoryItem'), 0)
        self.assertTrue(all(li.ctor[1].get('offscreen') is True for _u, li, _f in batches[0][2][0]))

    def test_browsing_idan_plus_searches_and_playback_are_untouched(self):
        self.env.labels_gui['Container.PluginName'] = 'plugin.video.idanplus'
        self.assertFalse(self.call())
        self.env.labels_gui['Container.PluginName'] = ''
        self.assertFalse(self.call('?mode=5&url=x&module='))               # play live
        self.assertFalse(self.call('?mode=4&url=search'))
        self.assertEqual(self.built, 0)
        self.assertIs(sys.modules['xbmcgui'].ListItem, FakeListItem)       # class restored


if __name__ == '__main__':
    unittest.main()
