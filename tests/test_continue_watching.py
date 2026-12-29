"""Removal survives providers, failed reads, restarts and native SQL updates."""
from contextlib import closing
import http.server
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches/pov_continue_watching.py'
spec = importlib.util.spec_from_file_location('continue_tests', SOURCE)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / 'watched.db'
        with closing(sqlite3.connect(self.db)) as c:
            c.executescript('CREATE TABLE dropped(db_type TEXT,tmdb_id TEXT,title TEXT,UNIQUE(db_type,tmdb_id));'
                            'CREATE TABLE watched_status(id TEXT); INSERT INTO watched_status VALUES("KEEP HISTORY");'
                            'CREATE TABLE progress(id TEXT); INSERT INTO progress VALUES("KEEP RESUME");')
            c.commit()
        self.settings = {'trakt.token': 'token-one', 'trakt_user': 'account-one',
                         'mdblist.token': 'token-two', 'mdblist_user': 'account-two'}
        self.utils = types.SimpleNamespace(get_setting=lambda key, fallback=None: self.settings.get(key, fallback),
            translate_path=lambda p:p, databases_path=str(self.root) + '/',
            notification=Mock(), logger=Mock(), notify_error=Mock(return_value=False),
            notify_success=Mock(), widget_refresh=Mock(), container_refresh=Mock(), external_browse=lambda:False)
        self.local = types.SimpleNamespace(local_droplist=self.local_rows,
            call_local=self.sql, add_to_sync=self.add, remove_from_sync=self.remove)
        self.trakt = types.SimpleNamespace(READ_TOKEN='client-id', base_url='', trakt_refresh=Mock())
        self.mdbl = types.SimpleNamespace(base_url='', mdbl_refresh=Mock())
        self.native_indexers = types.SimpleNamespace(trakt_api=self.trakt, mdblist_api=self.mdbl)
        mdbl_spec = importlib.util.spec_from_file_location('pov_mdblist_patch_logic',
            SOURCE.with_name('pov_mdblist_patch_logic.py'))
        mdbl_helper = importlib.util.module_from_spec(mdbl_spec);mdbl_spec.loader.exec_module(mdbl_helper)
        modules = {'modules': types.SimpleNamespace(kodi_utils=self.utils,
                       settings=types.SimpleNamespace(watched_indicators=lambda:2)),
                   'indexers':self.native_indexers, 'indexers.local_api':self.local,
                   'pov_mdblist_patch_logic':mdbl_helper,
                   'caches':types.SimpleNamespace(
                       trakt_cache=types.SimpleNamespace(clear_trakt_hidden_data=Mock()),
                       mdbl_cache=types.SimpleNamespace(clear_mdbl_hidden_data=Mock()))}
        self.modules = patch.dict(sys.modules, modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_favorites_fill_only_missing_series_in_next_episode(self):
        self.local.local_favorites = Mock(return_value=[{'tmdb_id': val} for val in
                                                        ('9', '9', '11', '10', '12', '13', 'invalid')])
        history = dict(id=10, season=3, episode=9, last_played='2026-12-12')
        cloud = dict(id=11, unwatched=True, season=1, episode=0)
        menu = types.SimpleNamespace(list_type='next_episode_pov', watched_indicators=0,
            list=[history, cloud, dict(id=10, unwatched=True)], bookmarks={
                'older': ('episode', '13', 1, 2, '11', '110', '2026-11-10'),
                'latest': ('episode', '13', 2, 4, '43', '310', '2026-12-10')})
        with patch.object(helper, 'dropped_info', return_value={12}):
            helper.filter_episode_sources(menu)
        self.local.local_favorites.assert_called_once_with(None, 'tvshow', 'all')
        self.assertEqual([x['id'] for x in menu.list], [10, 11, 9, 13])
        self.assertIs(menu.list[0], history)
        self.assertTrue(menu.list[2]['unwatched'])
        self.assertEqual((menu.list[3]['season'], menu.list[3]['episode']), (2, 3))
        self.check_history()

    def test_missing_favorites_table_preserves_next_episode(self):
        self.local.local_favorites = Mock(side_effect=sqlite3.OperationalError('locked'))
        menu = types.SimpleNamespace(list=[{'id': 10}], list_type='next_episode_pov', watched_indicators=0)
        with patch.object(helper, 'dropped_info', return_value=set()):
            helper.filter_episode_sources(menu)
        self.assertEqual(menu.list, [{'id': 10}])

    def sql(self, command, values=()):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            rows = c.execute(command, values)
            result = [dict(row) for row in rows] if command.startswith('SELECT') else None
            c.commit()
            return result

    def local_rows(self, _watched, mediatype, _page):
        return self.sql('SELECT tmdb_id,title FROM dropped WHERE db_type=?', (mediatype,))

    def add(self, _list, mediatype, tmdb_id, title):
        self.sql('INSERT OR IGNORE INTO dropped VALUES(?,?,?)', (mediatype,str(tmdb_id),title))
        return True

    def remove(self, _list, mediatype, tmdb_id, _title):
        self.sql('DELETE FROM dropped WHERE db_type=? AND tmdb_id=?', (mediatype,str(tmdb_id)))
        return True

    def check_history(self):
        self.assertEqual(self.sql('SELECT * FROM watched_status'), [{'id':'KEEP HISTORY'}])
        self.assertEqual(self.sql('SELECT * FROM progress'), [{'id':'KEEP RESUME'}])

    def test_local_removal_is_applied_with_all_three_providers_and_survives_reload(self):
        self.add('dropped','tvshow',1396,'Show')
        self.add('dropped','movie',456,'Other ID namespace')
        with patch.object(helper,'remote_hidden',return_value={82728}):
            for indicator, expected in ((0,{1396}),(1,{1396,82728}),(2,{1396,82728})):
                self.assertEqual(helper.dropped_info({},indicator),expected)
                # Re-read persistent SQL, not an interpreter's previous set.
                self.assertEqual(helper.dropped_info({},indicator),expected)
        self.check_history()

    def test_local_remove_restore_confirmation_and_widget_refresh(self):
        params=dict(mediatype='tvshow',tmdb_id='1396',title='Show')
        with patch.object(helper,'remote_hidden',return_value=set()):
            self.assertIsNone(helper.dropped_choice(params, {'confirm_dialog':lambda **kw:False}))
            self.assertNotIn(1396,helper.dropped_info({},2))
            self.assertTrue(helper.dropped_choice(params, {'confirm_dialog':lambda **kw:True}))
            self.assertIn(1396,helper.dropped_info({},2))
            self.assertTrue(helper.dropped_choice(params, {'confirm_dialog':lambda **kw:True}))
            self.assertNotIn(1396,helper.dropped_info({},2))
        self.assertEqual(self.utils.widget_refresh.call_count,2)
        self.check_history()

    def test_first_failed_cloud_read_does_not_restore_unknown_hidden_shows(self):
        self.add('dropped','tvshow',1396,'Show')
        with patch.object(helper,'remote_hidden',side_effect=helper.HiddenUnavailable(429)):
            hidden=helper.dropped_info({},1)
        self.assertIn(1396,hidden)
        self.assertIn(82728,hidden)
        self.check_history()

    def test_optional_watchlist_and_bookmark_sources_honor_same_removals(self):
        self.add('dropped','tvshow',1396,'Show')
        rows=[{'media_ids':{'tmdb':i}} for i in ('1396','456','82728')]
        with patch.object(helper,'remote_hidden',return_value={82728}):
            for list_type in ('next_episode_pov','in_progress'):
                menu=types.SimpleNamespace(list_type=list_type,watched_indicators=2,list=rows[:])
                helper.filter_episode_sources(menu)
                self.assertEqual(menu.list,[rows[1]])
            menu=types.SimpleNamespace(list_type='trakt_calendar',watched_indicators=2,list=rows[:])
            helper.filter_episode_sources(menu)
            self.assertEqual(menu.list,rows)

    def test_valid_empty_hidden_list_is_cached_without_repeated_http(self):
        path=str(self.root/'snapshot.json'); reader=Mock(return_value=set())
        for stamp in (1000,1001,1100):
            self.assertEqual(helper.snapshot(path,'A',reader,False,stamp),set())
        self.assertEqual(reader.call_count,1)
        state=helper._load(path,'A')
        self.assertTrue(state['complete'])
        self.assertNotIn('token',Path(path).read_text())

    def test_service_prefetch_primes_verified_empty_snapshot_before_first_directory(self):
        with patch.object(helper,'_read_remote',return_value=set()) as read:
            self.assertTrue(helper.prefetch_once())
            self.assertEqual(helper.remote_hidden('mdblist'),set())
            self.assertFalse(helper.prefetch_once())
            self.assertEqual(read.call_count,1)
        self.check_history()

    def test_first_directory_waits_for_active_prefetch_without_a_second_read(self):
        started=threading.Event();finish=threading.Event();result=[]
        def read(*args):
            started.set()
            if not finish.wait(2):raise RuntimeError('Test prefetch timed out')
            return {1396}
        with patch.object(helper,'_read_remote',side_effect=read) as reader:
            worker=threading.Thread(target=lambda:helper.prefetch_once(2))
            worker.start()
            self.assertTrue(started.wait(1))
            foreground=threading.Thread(target=lambda:result.append(helper.remote_hidden('mdblist')))
            foreground.start()
            time.sleep(.15);finish.set()
            worker.join(2);foreground.join(2)
            self.assertFalse(worker.is_alive())
            self.assertFalse(foreground.is_alive())
            self.assertEqual(result,[{1396}])
            self.assertEqual(reader.call_count,1)

    def test_the_local_provider_has_nothing_to_prepare(self):
        with patch.object(helper,'_read_remote') as read:
            self.assertFalse(helper.prefetch_once(0))
            read.assert_not_called()

    def test_a_list_that_did_not_change_is_not_read_again(self):
        """The keeper of POV's service hears from the service's times whether a show was hidden or brought back."""
        with patch.object(helper,'_read_remote',return_value={1396}) as read, patch.object(helper.time,'time') as clock:
            clock.return_value=1000
            self.assertTrue(helper.prefetch_once())
            for clock.return_value in range(1300,5000,300):
                helper.still_true('mdblist')
                self.assertEqual(helper.remote_hidden('mdblist'),{1396})
            self.assertEqual(read.call_count,1)
            helper.invalidate('mdblist')
            self.assertFalse(helper.prefetch_once())
            self.assertEqual(read.call_count,2)
        with patch.object(helper,'_read_remote',side_effect=helper.HiddenUnavailable()):
            helper.still_true('trakt')                       # never read: nothing that could be true
            self.assertEqual(helper._load(helper._path('trakt'),helper._identity('trakt')),{})

    def test_a_list_that_could_not_be_read_is_said_to_be_none(self):
        """The keeper called the old list good for an hour after a reading that had failed (reviewer, 29 Dec 2026)."""
        with patch.object(helper,'_read_remote',side_effect=helper.HiddenUnavailable()) as read, patch.object(helper.time,'time') as clock:
            clock.return_value=1000
            self.assertIsNone(helper.prefetch_once())        # there never was one
            read.side_effect=None; read.return_value={1396}; clock.return_value=1100
            self.assertIs(helper.prefetch_once(),True)
            helper.invalidate('mdblist')
            read.side_effect=helper.HiddenUnavailable(retry_after=60); clock.return_value=1200
            self.assertIsNone(helper.prefetch_once())
            self.assertIsNone(helper.prefetch_once())        # (it keeps away for a while)
            self.assertEqual((helper.remote_hidden('mdblist'),read.call_count),({1396},3))
            read.side_effect=None; read.return_value={1396,82728}; clock.return_value=1300
            self.assertIs(helper.prefetch_once(),True)
            self.assertIs(helper.prefetch_once(),False)

    def test_the_hidden_list_is_read_with_the_token_that_has_just_been_renewed(self):
        shown = dict(self.settings)
        self.utils.get_setting = lambda key, fallback=None: shown.get(key, fallback)
        self.utils.make_settings_dict = lambda: shown.update(self.settings)
        self.trakt.trakt_refresh = lambda: self.settings.update({'trakt.token': 'renewed'})
        self.mdbl.mdbl_refresh = lambda: self.settings.update({'mdblist.token': 'renewed'})
        self.settings['mdblist.refresh'] = shown['mdblist.refresh'] = 'refresh-present'
        found = [{'show': {'ids': {'tmdb': 1396}}}]
        for provider, old, body in (('trakt', 'token-one', found),
                                    ('mdblist', 'token-two', {'shows': found, 'pagination': {'next_cursor': None}})):
            with self.subTest(provider=provider):
                refused = [(401, {}, {})] * (2 if provider == 'mdblist' else 1)     # MDBList: the token is no API key either
                requests = self.server(refused + [(200, {'X-Pagination-Page-Count': 1}, body)])
                self.assertEqual(helper._read_remote(provider, helper._identity(provider)), {1396})
                self.assertEqual([requests[0]['auth'], requests[-1]['auth']], ['Bearer ' + old, 'Bearer renewed'])

    def test_povs_service_runs_whatever_it_imports_and_whatever_happens_to_the_prefetch(self):
        """6.12.14 starts Threads, 6.12.16 Timers; the hook took POV's own Thread, and with it went the whole service."""
        import runpy
        config = runpy.run_path(str(SOURCE.with_name('patches_config.py')))['PATCH_CONFIG']
        entry = next(e for e in config if e['id'] == 'pov_continuation_service_prefetch')
        hook = ''.join('\t\t' + line + '\n' for line in entry['hook'].splitlines())
        for theirs in ('from threading import Thread\nmade = lambda f: Thread(target=f)', 'from threading import Timer\nmade = lambda f: Timer(0, f)'):
            for prefetch in (Mock(), None):             # None: the Wizard is just being exchanged, its folder is not there
                if prefetch: prefetch.return_value = types.SimpleNamespace(start=Mock(), join=Mock())
                ran, logger = Mock(), Mock()
                scope = {'ran': ran, 'logger': logger}
                exec(theirs + '\nclass Monitor:\n\tdef __call__(self):\n\t\ttry: threads = (made(ran),)\n\t\texcept: threads = ()\n'
                     + hook + entry['anchor'] + '\n\t\tfor i in threads: i.join()\n', scope)
                ours = types.SimpleNamespace(keeper=prefetch) if prefetch else None
                with patch.dict(sys.modules, {'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: p), 'pov_watch_sync': ours}):
                    monitor = scope['Monitor'](); monitor()
                ran.assert_called_once_with()
                if prefetch:
                    prefetch.assert_called_once_with(monitor); logger.assert_not_called()
                    prefetch.return_value.start.assert_called_once_with(); prefetch.return_value.join.assert_called_once_with()
                else:
                    logger.assert_called_once()

    def test_the_clock_stands_at_the_head_of_both_forms_of_povs_entry_file(self):
        import runpy
        config = runpy.run_path(str(SOURCE.with_name('patches_config.py')))['PATCH_CONFIG']
        entry = next(e for e in config if e['id'] == 'pov_directory_clock')
        spec = importlib.util.spec_from_file_location('clock_engine', ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=Mock())),
                                      'xbmc': types.SimpleNamespace(LOGERROR=3, LOGINFO=1, LOGWARNING=2),
                                      'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace()}):
            spec.loader.exec_module(module)
            for theirs in ('Thread', 'Timer'):
                source, _, status = module.PatchEngine([])._apply_single_patch(
                    'from threading import %s\nfrom modules import kodi_utils\n' % theirs, entry, '\n')
                self.assertEqual(status, 'applied')
                self.assertLess(source.index('_povil_entry_started ='), source.index('from threading import ' + theirs))

    def test_profile_change_during_prefetch_cannot_publish_new_ids(self):
        profile=['profile-a']
        self.utils.translate_path=lambda path:profile[0] if path=='special://profile/' else path
        def read(*args):profile[0]='profile-b';return {1396}
        with patch.object(helper,'_read_remote',side_effect=read):
            self.assertFalse(helper.prefetch_once())
        self.assertFalse(helper._load(helper._path('mdblist'),helper._identity('mdblist')).get('complete'))

    def test_rate_limited_read_keeps_last_verified_ids_and_respects_cooldown(self):
        path=str(self.root/'snapshot.json')
        self.assertEqual(helper.snapshot(path,'A',lambda:{1396},False,1000),{1396})
        reader=Mock(side_effect=helper.HiddenUnavailable(429,120))
        later=1000+helper.TTL
        self.assertEqual(helper.snapshot(path,'A',reader,False,later-1),{1396})
        self.assertEqual(reader.call_count,0)
        self.assertEqual(helper.snapshot(path,'A',reader,False,later),{1396})
        self.assertEqual(helper.snapshot(path,'A',reader,False,later+1),{1396})
        self.assertEqual(reader.call_count,1)
        self.assertEqual(helper._load(path,'A')['retry_at'],later+120)
        self.assertEqual(helper.snapshot(path,'A',lambda:{456},False,later+121),{456})

    def test_no_initial_snapshot_failure_is_not_cached_as_empty_success(self):
        path=str(self.root/'snapshot.json');reader=Mock(side_effect=helper.HiddenUnavailable())
        for stamp in (1000,1001):
            with self.assertRaises(helper.HiddenUnavailable):helper.snapshot(path,'A',reader,False,stamp)
        self.assertEqual(reader.call_count,1)
        self.assertFalse(helper._load(path,'A')['complete'])
        self.assertEqual(helper.snapshot(path,'A',lambda:{1396},False,1061),{1396})

    def test_account_or_profile_change_never_reads_another_snapshot(self):
        path=str(self.root/'snapshot.json')
        helper.snapshot(path,'A',lambda:{1396},False,1000)
        self.assertEqual(helper.snapshot(path,'B',lambda:{456},False,1001),{456})
        other=str(self.root/'profile2'/'snapshot.json')
        self.assertEqual(helper.snapshot(other,'B',lambda:set(),False,1002),set())
        self.assertEqual(helper._load(path,'B')['items'],[456])
        self.settings['trakt_user']='different-account'
        self.assertNotEqual(helper._identity('trakt'),helper._identity('mdblist'))

    def test_stale_known_snapshot_returns_immediately_while_refresh_finishes(self):
        path=str(self.root/'snapshot.json');stamp=time.time()-1000
        helper.snapshot(path,'A',lambda:{1396},False,stamp)
        entered=threading.Event();release=threading.Event()
        def reader():
            entered.set();release.wait(3);return {456}
        start=time.monotonic()
        self.assertEqual(helper.snapshot(path,'A',reader),{1396})
        self.assertLess(time.monotonic()-start,.15)
        self.assertTrue(entered.wait(1))
        self.assertEqual(helper.snapshot(path,'A',lambda:self.fail('duplicate refresh')),{1396})
        release.set()
        deadline=time.monotonic()+3
        while helper._load(path,'A').get('items')!=[456] and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(helper._load(path,'A')['items'],[456])

    def test_failed_remote_toggle_preserves_local_and_remote_exclusions(self):
        self.add('dropped','tvshow',1396,'Show')
        with patch.object(helper,'remote_hidden',return_value={1396}):
            self.assertFalse(helper.remote_toggle({'call_trakt':lambda *a,**kw:None},
                'trakt','1396','shows','tt0903747','dropped'))
        self.assertEqual(self.local_rows(None,'tvshow','all'),[{'tmdb_id':'1396','title':'Show'}])
        self.utils.notify_success.assert_not_called()
        self.check_history()

    def test_verified_provider_toggle_updates_local_snapshot_and_uses_tmdb_id(self):
        for provider in ('trakt','mdblist'):
            request=Mock(return_value={'added':{'shows':1}})
            native={'call_trakt':request,'call_mdblist':request}
            with patch.object(helper,'remote_hidden',return_value=set()):
                self.assertTrue(helper.remote_toggle(native,provider,'1396','shows',None,'dropped'))
            payload=request.call_args.kwargs.get('data',request.call_args.kwargs.get('json'))
            self.assertEqual(payload,{'shows':[{'ids':{'tmdb':1396}}]})
            self.assertIn(1396,helper._load(helper._path(provider),helper._identity(provider))['items'])
            request.return_value={'deleted':{'shows':1}}
            with patch.object(helper,'remote_hidden',return_value={1396}):
                self.assertTrue(helper.remote_toggle(native,provider,'1396','shows',None,'dropped'))
            self.assertEqual(self.local_rows(None,'tvshow','all'),[])
            self.assertEqual(helper._load(helper._path(provider),helper._identity(provider))['items'],[])
        self.check_history()

    def test_unverified_remote_mutation_cannot_clear_exclusions(self):
        self.add('dropped','tvshow',1396,'Show')
        for result in ({'deleted':{'shows':1},'not_found':None},
                       {'deleted':{'shows':1},'not_found':{'shows':[1396]}},
                       {'deleted':{'shows':'1'}}, {'error':'failure'}):
            with self.subTest(result=result), patch.object(helper,'remote_hidden',return_value={1396}):
                self.assertFalse(helper.remote_toggle({'call_trakt':lambda *a,**kw:result},
                    'trakt','1396','shows','tt0903747','dropped'))
            self.assertEqual(self.local_rows(None,'tvshow','all'),[{'tmdb_id':'1396','title':'Show'}])
        self.utils.notify_success.assert_not_called()
        self.check_history()

    def test_episode_actions_use_real_season_and_native_handler(self):
        cm=[];scope=dict(self=types.SimpleNamespace(cm_sort={'mark':6},watched_title='MDBList',list_type='next_episode_pov'),
            cm_append=cm.append, season=5,unaired=False,year=2020,tmdb_id=1396,tvdb_id=81189,title='Show',
            build_url=lambda p:json.dumps(p,sort_keys=True),run_plugin='RunPlugin(%s)')
        helper.append_episode_actions(scope)
        self.assertEqual(len(cm),2)
        self.assertIn('mark_as_watched_unwatched_season',cm[0][2])
        self.assertIn('"season": 5',cm[0][2])
        self.assertIn('dropped_choice',cm[1][2])
        # The native hook passes locals(); URL helpers are module globals.
        build_url=scope.pop('build_url');run_plugin=scope.pop('run_plugin')
        cm.clear();helper.append_episode_actions(scope,build_url,run_plugin)
        self.assertEqual(len(cm),2)
        scope.update(build_url=build_url,run_plugin=run_plugin)
        scope['unaired']=True;cm.clear();helper.append_episode_actions(scope)
        self.assertEqual(len(cm),1)
        scope['self'].list_type='trakt_calendar';cm.clear();helper.append_episode_actions(scope)
        self.assertEqual(cm,[])

    def test_current_season_action_remains_visible_when_optional_mark_group_is_off(self):
        cm=[]
        scope=dict(self=types.SimpleNamespace(cm_sort={'mark':0},watched_title='MDBList',list_type='next_episode_pov'),
            cm_append=cm.append,season=3,unaired=False,year=2020,tmdb_id=1396,tvdb_id=81189,title='Show')
        helper.append_episode_actions(scope,lambda p:json.dumps(p),'RunPlugin(%s)')
        visible=[action for priority,*action in cm if priority]
        self.assertEqual(len(visible),2)
        self.assertIn('mark_as_watched_unwatched_season',visible[0][1])
        self.assertIn('"action": "hide"',visible[1][1])

    def test_show_context_removal_is_available_in_cloud_and_local_lists(self):
        for action in ('in_progress_tvshows','mdblist_watchlist','trakt_watchlist','favorites_tvshows'):
            with self.subTest(action=action):
                cm=[(0,'Native drop group','RunPlugin(native-dropped-choice)')]
                scope=dict(self=types.SimpleNamespace(action=action,cm_sort={'favorites':0}),cm=cm,
                    cm_append=cm.append,tmdb_id=1396,title='Show',drop_manager_params='native-dropped-choice')
                helper.append_show_actions(scope,lambda p:json.dumps(p),'RunPlugin(%s)')
                self.assertEqual(len(cm),1)
                self.assertEqual(cm[0][0],1)
                self.assertEqual(cm[0][1],'[B]הסר מהמשך צפייה[/B]')
                self.assertIn('"action": "hide"',cm[0][2])

    def test_removal_asks_through_povs_own_dialog_when_the_module_has_no_such_global(self):
        # POV 6.11.03: modules.dialogs calls ku.confirm_dialog and no longer
        # has confirm_dialog among its globals; native['confirm_dialog']
        # raised KeyError and every removal ended in "POV error".
        params=dict(mediatype='tvshow',tmdb_id='1396',title='Show',action='hide')
        asked=[]
        with patch.object(self.utils,'confirm_dialog',lambda **kw:asked.append(kw) or True,create=True):
            self.assertTrue(helper.dropped_choice(params,{'ku':self.utils}))
        self.assertEqual(asked,[{'text':'להסיר מהמשך צפייה?[CR]Show'}])
        self.assertIn(1396,helper.dropped_info({},2))
        with patch.object(self.utils,'confirm_dialog',lambda **kw:False,create=True):
            self.assertIsNone(helper.dropped_choice(dict(params,action='unhide'),{}))
        self.assertIn(1396,helper.dropped_info({},2))

    def test_repeated_explicit_removal_does_not_toggle_back_a_stale_item(self):
        params=dict(mediatype='tvshow',tmdb_id='1396',title='Show',action='hide')
        native={'confirm_dialog':lambda **kw:True}
        self.assertTrue(helper.dropped_choice(params,native))
        with patch.object(self.local,'add_to_sync',return_value=False) as duplicate:
            self.assertTrue(helper.dropped_choice(params,native))
            duplicate.assert_not_called()
        self.assertEqual(self.local_rows(None,'tvshow','all'),[{'tmdb_id':'1396','title':'Show'}])
        self.check_history()

    def test_show_directory_uses_real_resumes_then_favorites_without_restarting_finales(self):
        self.local.local_favorites = Mock(return_value=[
            {'tmdb_id': key, 'title': 'title'} for key in ('1', '2', '3', '4', '4', '5', 'bad')])
        native = [{'id': '1', 'title': 'history', 'last_played': '2026-12-10'}]
        # 2 is a finished show, 3 hidden, 4 only bookmarked, 5 still unstarted.
        marks = {i: ('episode', key, 1, i, 0, 4, stamp, 0, 'ep') for i, (key, stamp) in enumerate(
            [('3', '2026-12-16'), ('4', '2026-12-15'), ('4', '2026-12-14'), ('6', '2026-12-11')])}
        reader = Mock(return_value=marks)
        actual = helper.complete_show_list(native, {'1': (), '2': ()}, {3}, 0, reader)
        reader.assert_called_once_with(0, 'episode')
        self.assertEqual([r['id'] for r in actual], ['1', '4', '6', '5'])
        self.assertEqual(actual[1]['last_played'], '2026-12-15')
        self.assertEqual(actual[3]['last_played'], '')
        self.assertEqual(len(native), 1)
        self.assertIs(helper.complete_show_list(native, {}, helper._UnknownHidden(), 1, reader), native)
        reader.assert_called_once()

    def test_show_directory_does_not_lose_history_when_favorites_and_bookmarks_fail(self):
        self.local.local_favorites = Mock(side_effect=OSError())
        rows = [{'id': 21}]
        self.assertIs(helper.complete_show_list(rows, {}, set(), 0, Mock(side_effect=OSError())), rows)

    def test_show_continuation_filters_hidden_titles_without_changing_personal_lists(self):
        rows=['1396','456','82728'];self.add('dropped','tvshow',1396,'Show')
        with patch.object(helper,'remote_hidden',return_value={82728}):
            menu=types.SimpleNamespace(action='in_progress_tvshows',watched_indicators=2,list=rows[:])
            helper.filter_show_sources(menu)
            self.assertEqual(menu.list,['456'])
            menu.action='mdblist_watchlist';menu.list=rows[:]
            helper.filter_show_sources(menu)
            self.assertEqual(menu.list,rows)

    def test_show_season_picker_uses_only_positive_aired_seasons_and_native_handler(self):
        # POV 6.10.06 made kodi_utils.dialog the Dialog class itself; the
        # picker opens its own Dialog() and never touches POV's.
        self.utils.dialog=None
        picker=types.SimpleNamespace(select=Mock(return_value=1))
        gui=types.SimpleNamespace(Dialog=lambda:picker)
        settings=types.SimpleNamespace(metadata_user_info=lambda:{})
        native={'get_datetime':lambda:'2026-10-09',
            'metadata':types.SimpleNamespace(tvshow_meta=lambda *a:{'season_data':[
                {'season_number':0,'episode_count':10,'air_date':'2020-01-01'},
                {'season_number':1,'episode_count':5,'air_date':'2021-01-01'},
                {'season_number':3,'episode_count':5,'air_date':'2023-01-01'},
                {'season_number':4,'episode_count':5,'air_date':'2027-01-01'}]}),
            'mark_as_watched_unwatched_season':Mock(return_value=True)}
        params=dict(tmdb_id='1396',title='Show',season='choose',action='mark_as_watched')
        with patch.dict(sys.modules,{'modules':types.SimpleNamespace(kodi_utils=self.utils,settings=settings),
                                     'xbmcgui':gui}):
            self.assertTrue(helper.choose_season(params,native))
            picker.select.assert_called_once_with('סמן עונה כנצפתה',['עונה 1','עונה 3'])
            native['mark_as_watched_unwatched_season'].assert_called_once_with(dict(params,season=3))
            self.assertEqual(params['season'],'choose')
            picker.select.return_value=-1
            native['mark_as_watched_unwatched_season'].reset_mock()
            self.assertIsNone(helper.choose_season(params,native))
            native['mark_as_watched_unwatched_season'].assert_not_called()

    def test_provider_hooks_preserve_native_actions_outside_show_dropped_lists(self):
        import runpy
        config=runpy.run_path(str(ROOT/'plugin.program.kodipovilwizard/resources/libs/patches/patches_config.py'))['PATCH_CONFIG']
        for prefix in ('trakt','mdbl'):
            entry=next(row for row in config if row['id']=='pov_'+prefix+'_verified_continue_toggle')
            namespace={};remote=Mock(return_value='verified')
            with patch.dict(sys.modules,{'xbmcvfs':types.SimpleNamespace(translatePath=lambda p:p),
                                         'pov_continue_watching':types.SimpleNamespace(remote_toggle=remote)}):
                exec('def native(action, mediatype, media_id, list_type):\n'+entry['hook']+'\n\treturn "native"\n',namespace)
                for media,list_type in (('movies','dropped'),('shows','watchlist')):
                    self.assertEqual(namespace['native']('hide',media,'1396',list_type),'native')
                remote.assert_not_called()
                self.assertEqual(namespace['native']('1396','shows',None,'dropped'),'verified')
                self.assertEqual(remote.call_count,1)

    def server(self, responses):
        requests=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                requests.append(dict(path=self.path,auth=self.headers.get('Authorization')))
                status,headers,body=responses[min(len(requests)-1,len(responses)-1)]
                raw=json.dumps(body).encode()
                self.send_response(status)
                for key,value in headers.items():self.send_header(key,str(value))
                self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join(2)))
        self.trakt.base_url=self.mdbl.base_url='http://127.0.0.1:%s'%server.server_port
        fixture=ROOT/'tests/fixtures/http_session/session.py'
        spec=importlib.util.spec_from_file_location('session',fixture)
        native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
        self.modules2=patch.dict(sys.modules,{'session':native})
        self.modules2.start();self.addCleanup(self.modules2.stop)
        self.addCleanup(lambda:(native.session.close(),native.http.clear()))
        return requests

    def test_http_429_with_long_retry_after_returns_without_sleep_or_retry(self):
        requests=self.server([(429,{'Retry-After':120},{'error':'rate limit'})])
        start=time.monotonic()
        with self.assertRaises(helper.HiddenUnavailable) as caught:
            helper._read_remote('trakt',helper._identity('trakt'))
        self.assertEqual(caught.exception.retry_after,120)
        self.assertLess(time.monotonic()-start,1)
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['auth'],'Bearer token-one')

    def test_all_trakt_hidden_pages_must_be_verified_before_snapshot(self):
        row=lambda id:{'show':{'ids':{'tmdb':id}}}
        self.server([(200,{'X-Pagination-Page-Count':2},[row(1396)]),
                     (200,{'X-Pagination-Page-Count':2},[row(456)])])
        self.assertEqual(helper._read_remote('trakt',helper._identity('trakt')),{1396,456})

    def test_trakt_empty_collection_with_zero_pages_is_a_verified_empty_list(self):
        requests=self.server([(200,{'X-Pagination-Page-Count':0,'X-Pagination-Item-Count':0},[])])
        identity=helper._identity('trakt')
        for stamp in (1000,1001):
            self.assertEqual(helper.snapshot(helper._path('trakt'),identity,
                lambda:helper._read_remote('trakt',identity),False,stamp),set())
        self.assertEqual(len(requests),1)

    def test_partial_or_malformed_trakt_response_is_not_an_empty_list(self):
        for responses in ([(200,{},[])],[(200,{'X-Pagination-Page-Count':1},{'error':'invalid'})],
                          [(200,{'X-Pagination-Page-Count':2},[{'show':{'ids':{'tmdb':1396}}}]),
                           (503,{},[]) ]):
            with self.subTest(responses=responses):
                self.server(responses)
                with self.assertRaises(helper.HiddenUnavailable):
                    helper._read_remote('trakt',helper._identity('trakt'))

    def test_repeated_debrid_hashes_update_only_the_same_provider(self):
        import runpy
        config=runpy.run_path(str(ROOT/'plugin.program.kodipovilwizard/resources/libs/patches/patches_config.py'))['PATCH_CONFIG']
        entry=next(row for row in config if row['id']=='pov_debrid_cache_upsert')
        namespace={};exec(entry['hook'],namespace)
        with closing(sqlite3.connect(':memory:')) as c:
            c.execute('CREATE TABLE debrid_data(hash TEXT,debrid TEXT,cached INTEGER,expiry INTEGER,UNIQUE(hash,debrid))')
            c.execute('INSERT INTO debrid_data VALUES("hash","other",1,1)')
            c.executemany(namespace['SET_MANY'],[('hash','main',0,10),('hash','main',1,20)])
            self.assertEqual(c.execute('SELECT * FROM debrid_data ORDER BY debrid').fetchall(),
                             [('hash','main',1,20),('hash','other',1,1)])

    def test_mdblist_complete_pages_and_real_empty_lists(self):
        row=lambda id:{'show':{'ids':{'tmdb':id}}}
        requests=self.server([(200,{}, {'shows':[row(1396)],'pagination':{'next_cursor':'next'}}),
            (200,{}, {'shows':[row(456)],'pagination':{'next_cursor':None}})])
        self.assertEqual(helper._read_remote('mdblist',helper._identity('mdblist')),{1396,456})
        self.assertIn('cursor=next',requests[1]['path'])
        self.server([(200,{}, {'shows':[],'pagination':{'next_cursor':None}})])
        self.assertEqual(helper._read_remote('mdblist',helper._identity('mdblist')),set())

    def test_mdblist_repeated_cursor_failure_and_unknown_completion_are_rejected(self):
        row={'show':{'ids':{'tmdb':1396}}}
        for response in ({'shows':[row]}, {'shows':[row],'pagination':{'next_cursor':'same'}},
                         {'shows':[row],'pagination':{'has_more':False,'next_cursor':'inconsistent'}}):
            with self.subTest(response=response):
                self.server([(200,{},response)])
                with self.assertRaises(helper.HiddenUnavailable):
                    helper._read_remote('mdblist',helper._identity('mdblist'))

    def test_mdblist_uses_oauth_header_and_verifies_identity_after_read(self):
        self.settings['mdblist.refresh']='refresh-present'
        requests=self.server([(200,{}, {'shows':[],'pagination':{'next_cursor':None}})])
        self.assertEqual(helper._read_remote('mdblist',helper._identity('mdblist')),set())
        self.assertEqual(requests[0]['auth'],'Bearer token-two')
        self.assertNotIn('apikey',requests[0]['path'])
        with self.assertRaises(helper.HiddenUnavailable):
            helper._read_remote('mdblist','wrong identity')


if __name__=='__main__':unittest.main()
