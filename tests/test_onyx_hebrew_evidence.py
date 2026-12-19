"""Only synthetic metadata, no network during discovery or checks."""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skin.povil.onyx/scripts'
with patch.dict(sys.modules), patch.object(sys, 'path', [str(SCRIPTS)] + sys.path), patch.object(sys, 'dont_write_bytecode', True):
    import evidence43 as he
    import rooms43 as room


class AvailabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        def save(path, obj):
            path.write_text(json.dumps(obj))
            return True
        self.u = types.SimpleNamespace(pov=folder, subs=folder, store=folder, allowed=lambda: True, save=save)
        self.hit = dict(ts=time.time(), names=['release'])
        self.calls = []
        self.results = []

    def run_check(self, tasks, **kw):
        def lookup(*args):
            self.calls.append(args)
            return True
        with patch.object(he.time, 'sleep'):
            he.check(self.u, tasks, lambda: True, lambda *a: self.results.append(a), lookup=kw.pop('lookup',lookup), **kw)

    def test_padded_keys_cross_provider_ids_and_wrong_kind(self):
        self.u.save(self.u.subs/'he_avail_cache.json', {
            'tt1234567:episode:02:03:he':self.hit, '9:episode:01:03:he':self.hit,
            'tt1234567:movie:0:0:he':self.hit, '9:movie:0:0:he':dict(ts=1,names=['old'])})
        cache = he.mapped(self.u, [dict(kind='tvshow',num='9',imdb='tt1234567')])
        self.assertTrue(he.availability(cache, '9', 2, 3))
        self.assertTrue(he.availability(cache, '9', 1, 3))
        self.assertFalse(he.availability(cache, '9', 1, 1))
        self.assertFalse(he.availability(cache, '9'))
        self.assertTrue(he.tv_label(cache, '9'))

    def test_source_evidence_stays_distinct_and_expires(self):
        now=time.time()
        self.u.save(self.u.subs/'he_pool_raw.json', {
            he.media('2'):dict(ts=now,data=dict(ktuvit=['one'])),
            he.media('3'):dict(ts=now,data=dict(embedded=['two'])),
            he.media('4'):dict(ts=now,data=dict(sync_rel=['three'])),
            he.media('5'):dict(ts=now,data=dict(names=['four'])),
            he.media('6'):dict(ts=now,data=dict(names=[' '],ktuvit_checked=now)),
            he.media('7'):dict(ts=now-90000,data=dict(ktuvit=['stale'])),
            he.media('8'):dict(ts=now,data=dict(_ok=False,names=['rejected']))})
        cache = he.info(self.u)
        for n in ('2','3','4','5'):
            self.assertTrue(he.availability(cache,n))
            self.assertEqual(bool(cache[he.media(n)].get('human')),n=='5')
        self.assertIn('מובנית',he.availability(cache,'3'))
        self.assertIn('סנכרון',he.availability(cache,'4'))
        for n in ('6','7','8'):self.assertFalse(he.availability(cache,n))

    def test_positive_and_empty_source_coexist(self):
        self.u.save(self.u.store/he.FILE, dict(found={he.media('6'):time.time()-60}))
        self.u.save(self.u.subs/'he_avail_cache.json', {he.media('6'):dict(ts=time.time(),names=[])})
        self.assertTrue(he.availability(he.info(self.u),'6'))

    def test_unambiguous_episode_names_only(self):
        releases = ['Series.S01E01.720p','Series.S01E2','Series.103','Series.S01E04E05',
                    'Series.S01E06-S01E07','Series.S02E08','Series.S01E09-10','Series.S01E11.Complete']
        with patch.object(he,'_releases',return_value=releases):
            self.assertEqual(he.season_hits('tt1234567',1),{1,2})

    def test_all_seasons_find_late_episodes_without_promising_a_complete_season(self):
        releases = ['Example.S02E04.720p','Example.S02E05','Example.S09E01','Example.S01.Complete']
        with patch.object(he, '_releases', return_value=releases) as source:
            self.run_check([('7','tt1234567',1,1)],series_lookup=he.series_hits)
            self.run_check([('7','tt1234567',1,1)],series_lookup=he.series_hits)
            source.assert_called_once_with('tt1234567',0,0)
        cache = he.info(self.u)
        self.assertFalse(he.availability(cache,'7',1,1))
        self.assertTrue(he.availability(cache,'7',2,4))
        self.assertTrue(he.tv_label(cache,'7'))
        self.assertFalse(he.availability(cache,'7',9,2))
        self.assertFalse(he.availability(cache,'7'))

    def test_one_season_check_then_only_missing_episodes(self):
        tasks = [('42','tt1234567',2,e) for e in range(1,13)]
        batches = []
        def batch(i,s):
            batches.append((i,s))
            return set(range(1,13))-{5}
        self.run_check(tasks,season_lookup=batch)
        self.run_check(tasks,season_lookup=batch)
        self.assertEqual(batches,[('tt1234567',2)])
        self.assertEqual(self.calls,[('tt1234567',2,5)])
        self.assertEqual(self.results[-1][2:4],(0,0))
        cache = he.info(self.u)
        d = dict(kind='tvshow',num='42',seasons=[dict(s=2,n=12,aired=11)])
        room.refresh([d],cache)
        self.assertEqual(d['matched'],12)
        self.assertFalse(d['binge'])
        self.assertFalse(d['he'])
        self.assertFalse(d['human'])
        self.assertFalse(d['sync'])
        self.assertTrue(d['partial'])
        d['seasons'][0]['aired']=12
        room.refresh([d],cache)
        self.assertTrue(d['binge'])

    def test_visible_seasons_one_request_per_title_even_with_a_known_pilot(self):
        tasks=[(str(i),'tt123456'+str(i),2,1) for i in range(1,7)]
        self.u.save(self.u.store/he.FILE,dict(found={he.media('1',2,1):time.time()-30}))
        batches=[]
        def season(imdb,s):
            batches.append((imdb,s))
            return {2,3}
        for _ in range(2):self.run_check(tasks,season_lookup=season,seasons=True,maximum=6)
        self.assertEqual(len(batches),6)
        self.assertEqual(self.calls,[])
        cache=he.info(self.u)
        for n,_,_,_ in tasks:
            self.assertTrue(he.availability(cache,n,2,2))
            self.assertFalse(he.availability(cache,n,1,2))
            self.assertEqual(bool(he.availability(cache,n,2,1)),n=='1')

    def test_cancellation_profile_switch_and_budget(self):
        def first(*_):
            self.u.allowed=lambda:False
            return True
        self.run_check([('22','tt1234567',0,0)],lookup=first)
        self.assertFalse(he.availability(he.info(self.u),'22'))
        self.u.allowed=lambda:True
        self.run_check([(str(n),'tt1234567',0,0)for n in range(1,40)],maximum=32)
        self.assertEqual(len(self.calls),23)
        self.run_check([('77','tt1234567',0,0)])
        self.assertEqual(len(self.calls),23)

    def test_no_network_on_read_or_invalid_id_and_transient_error(self):
        def fail(*args):
            self.calls.append(args)
            raise TimeoutError()
        self.run_check([('3','bad',0,0),('1','tt1234567',0,0)],lookup=fail)
        self.run_check([('1','tt1234567',0,0)])
        self.assertEqual(len(self.calls),1)
        self.assertFalse(he.availability(he.info(self.u),'1'))
        with patch.object(he.time,'time',return_value=time.time()+121):
            self.run_check([('1','tt1234567',0,0)])
            self.assertTrue(he.availability(he.info(self.u),'1'))

    def test_missing_id_resolved_once_and_no_movie_episode_mixup(self):
        resolutions=[]
        def resolve(n,tv):
            resolutions.append((n,tv))
            return 'tt1234567'
        self.run_check([('23','',1,1),('23','',1,2),('23','',0,0)],resolve=resolve)
        self.assertEqual(resolutions,[('23',True),('23',False)])
        self.assertEqual(self.results[-1][2:4],(5,3))
