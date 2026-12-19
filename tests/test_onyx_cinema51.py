"""Cinema routes and cast matches are deterministic and private to a Kodi profile."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
# The release suite inspects the source tree after discovery. Keep the skin clean
# on standard Python invocations too, without affecting other tests' import settings.
with patch.object(sys, 'dont_write_bytecode', True):
    with patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
        import memory51 as m
        import engine43


class CinemaData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.u = SimpleNamespace(root=root, pov=root/'addon_data/plugin.video.pov',
                                 allowed=lambda:True, vis=lambda _:False)
        self.history = m.History(self.u)
        self.lib = m.Collection(self.history)

    def test_journey_data_is_closed_and_all_orders_are_consistent(self):
        all_tokens = set()
        for i, route in enumerate(self.lib.routes):
            full = route[3].split()
            self.assertEqual(len(full), len(set(full)), route[0])
            self.assertGreater(len(full), 1)
            self.assertRegex(route[2], r'^[A-F0-9]{6}$')
            for mode in self.lib.options(i):
                keys = [d['token'] for d in self.lib.path(i, mode)]
                self.assertTrue(keys)
                self.assertEqual(len(keys),len(set(keys)))
                self.assertLessEqual(set(keys),set(full))
                if mode == 1:
                    self.assertCountEqual(keys, full)
                if mode == 3:
                    self.assertTrue(all('.' not in k for k in keys))
            all_tokens.update(full)
        self.assertEqual(all_tokens, set(self.lib.records))
        self.assertEqual(len(self.lib.covers()),len(self.lib.routes))
        for key, d in self.lib.records.items():
            self.assertTrue(d['title'])
            self.assertTrue(m.tmdb_art(d['poster']), key)
            self.assertRegex(d['num'], m.ID)
            for provider in ('POV','Umbrella'):
                self.assertTrue(m.season_route(d, provider), key)

    def test_scope_and_saga_landmarks(self):
        star, marvel = self.lib.routes[:2]
        self.assertIn('83867.2',star[4].split())
        self.assertGreater(len(marvel[3].split()),80)
        self.assertEqual(marvel[3].split()[0], '1726')
        self.assertEqual(len(self.lib.path(1,3)),39)
        story=marvel[4].split()
        self.assertLess(story.index('84958.1'),story.index('84958.2'))
        for token in ('85271.1','61889.1','202555.2','299534','1003596'):
            self.assertIn(token,story)
        self.assertEqual(self.lib.find({'kind':'movie','num':'11'}),0)
        self.assertIsNone(self.lib.find({'kind':'tvshow','num':'11'}))

    def test_episode_routes_keep_season_and_provider_metadata(self):
        crisis = self.lib.path(5)
        self.assertEqual([(d['season'], d['episode']) for d in crisis],[(5,9),(1,9),(6,9),(8,8),(5,1)])
        for d in crisis:
            for engine in ('Umbrella','POV'):
                cmd = m.season_route(d,engine)
                args = parse_qs(urlsplit(cmd.split('"')[1]).query)
                self.assertEqual(args['season'],[str(d['season'])])
                if engine=='Umbrella':
                    self.assertEqual(args['action'], ['episodes'])
                    self.assertEqual(json.loads(args['meta'][0])['counts'][str(d['season'])],d['episodes'])
                else:
                    self.assertEqual(args['mode'], ['build_episode_list'])

    def test_partial_and_complete_seasons_and_missing_episodes(self):
        h=self.history
        for episode in range(1,13):
            if episode!=6:
                h.finished[('tvshow','83867',1,episode)]='2026-09-04'
        season=h.mark(dict(self.lib.records['83867.1']))
        self.assertEqual(season['next_ep'],6)
        self.assertFalse(season['done'])
        h.finished[('tvshow','83867',1,6)]='2026-09-06'
        self.assertTrue(h.mark(dict(self.lib.records['83867.1']))['done'])
        other=h.mark(dict(self.lib.records['83867.2']))
        self.assertFalse(other['seen'])
        self.assertEqual(m.following([{'done':True},other]),1)
        self.assertIsNone(m.following([{'done':True}]))

    def test_both_databases_overlay_and_privacy(self):
        for addon in ('pov','umbrella'):
            folder=self.u.root/('addon_data/plugin.video.'+addon)
            folder.mkdir(parents=True)
            con=sqlite3.connect(str(folder/'watched.db'))
            if addon=='pov':
                con.execute('CREATE TABLE watched_status(db_type,media_id,season,episode,last_played)')
                con.execute("INSERT INTO watched_status VALUES('movie',11,0,0,'2026-01-02')")
            else:
                con.execute('CREATE TABLE watched(media_type,tmdb_id,season,episode,last_played,overlay)')
                con.executemany('INSERT INTO watched VALUES(?,?,?,?,?,?)',[
                    ('movie',11,0,0,'2026-12-03',7),('movie',120,0,0,'2026-01-07',6),
                    ('episode',83867,2,3,'2026-05-06',7)])
            con.commit()
            con.close()
        h=m.History(self.u)
        self.assertTrue(h.mark(dict(self.lib.records['11']))['done'])
        self.assertEqual(h.recent['movie','11'],'2026-12-03')
        self.assertFalse(h.mark(dict(self.lib.records['120']))['done'])
        self.assertFalse(h.mark(dict(self.lib.records['83867.2']))['done'])
        self.u.vis=lambda _:True
        with patch.object(m,'rows',side_effect=AssertionError):
            self.assertFalse(m.History(self.u).recent)
            self.u.vis=lambda _:False
            self.u.allowed=lambda:False
            self.assertFalse(m.History(self.u).recent)

    def test_cast_is_id_based_and_priority_is_local(self):
        calls=[]
        def reader(path):
            calls.append(path)
            if 'person' not in path:
                return dict(cast=[dict(id=44,name='A'),dict(id=44,name='B'),dict(id=0,name='C')])
            return dict(cast=[
                dict(media_type='movie',id=40,title='Hit',vote_count=1000,release_date='2019-02-02'),
                dict(media_type='movie',id=11,title='Seen',character='Test role',release_date='1977-05-25'),
                dict(media_type='movie',id=120,title='Source',release_date='2001-12-19'),
                dict(media_type='movie',id=2,title='Blocked',adult=True,release_date='2020-01-01'),
                dict(media_type='tv',id=44,name='Future',first_air_date='2200-01-01')])
        d=self.lib.records['120']
        self.history.finished[('movie','11',0,0)]='2026-01-01'
        persons=m.people(reader,d)
        self.assertEqual(len(persons),1)
        works=m.filmography(reader,persons[0],d,self.history)
        self.assertEqual([x['title'] for x in works],['Seen','Hit'])
        self.assertEqual(works[0]['role'],'Test role')
        self.assertEqual(calls,['/3/movie/120/credits?language=he-IL','/3/person/44/combined_credits?language=he-IL'])
        self.assertFalse(m.filmography(reader,{'person':'0/other'},d,self.history))
        self.assertEqual(len(calls),2)

    def test_optional_collection_requires_seed_and_deduplicates(self):
        def read(path):
            if '/movie/' in path:
                return dict(belongs_to_collection={'id':55})
            part=dict(id=12345,title='Early',release_date='1981-01-01')
            return dict(name='My films',parts=[dict(part,id=12346,title='Last',release_date='2001-03-03'),
                        part,part,dict(part,id=12347,adult=True),dict(part,id=12348,release_date='2210-10-10')])
        self.assertIsNone(m.online_collection(read,'111'))
        self.assertIsNone(m.online_collection(read,'1/../../'))
        group=m.online_collection(read,'12345')
        i=self.lib.attach(group,self.history)
        self.assertEqual(self.lib.attach(group,self.history), i)
        self.assertEqual([x['num'] for x in self.lib.path(i)],['12345','12346'])

    def test_series_search_keeps_real_season_keys_and_ignores_specials(self):
        sample=dict(id=500432,name='Series',first_air_date='2020-01-15',seasons=[
            dict(season_number=i,air_date=y+'-01-15',episode_count=6)
            for i,y in [(0,'2019'),(1,'2020'),(2,'2021'),(3,'2190')]])
        self.assertIsNone(m.online_seasons(lambda _:sample,'22'))
        group=m.online_seasons(lambda _:sample,'500432')
        i=self.lib.attach(group,self.history)
        self.assertEqual([x['token'] for x in self.lib.path(i)],['500432.1','500432.2'])
        self.assertEqual(self.lib.options(i),[0])
        self.assertNotIn('500432',self.lib.records)
        self.assertIsNone(m.online_seasons(lambda _:dict(sample,adult=True),'500432'))
