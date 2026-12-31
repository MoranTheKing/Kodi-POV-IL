"""Cinema routes and cast matches are deterministic and private to a Kodi profile."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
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

    def test_saved_order_is_used_for_the_cover_and_route(self):
        library=self.lib
        self.assertIn(3,library.options(4))
        library.records['77959']['done']=True
        self.assertEqual(library.covers()[4]['complete'],1)
        self.assertEqual(library.covers({'4':3})[4]['complete'],0)
        self.assertEqual(library.covers({'4':3})[4]['length'],len(library.path(4,3)))
        self.assertEqual(library.order(4,{'4':'invalid'}),0)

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

    def database(self, name, script, addon='pov'):
        db = (self.u.root / 'addon_data' / ('plugin.video.'+addon) / name if addon else self.u.root/'Database'/name)
        db.parent.mkdir(exist_ok=True,parents=True)
        con = sqlite3.connect(str(db))
        try:
            con.executescript(script)
            con.commit()
        finally:
            con.close()
        return db

    def test_real_overlay_mdb_and_large_trakt_history(self):
        self.database('watched.db', """
            CREATE TABLE watched(media_type TEXT,tmdb_id TEXT,imdb_id TEXT,season,episode,last_played,overlay INTEGER);
            INSERT INTO watched VALUES ('movie','9799','',0,0,'2026-01-03',5),
                ('movie','77959','',0,0,'2026-01-04',4),('episode','62688','',5,9,'2026-01-02',5),
                ('episode','60735','',6,8,'2026-01-02',5),('movie','','tt0076759',0,0,'2026-02-02',5);
            CREATE TABLE progress(media_type,tmdb_id,season,episode,last_played,curr_time);
            INSERT INTO progress VALUES ('movie','77959',0,0,'2026-01-01','125'),
                ('episode','60735',6,9,'2026-01-02','0');
        """, 'umbrella')
        schema = 'CREATE TABLE watched_status(db_type TEXT,media_id TEXT,season,episode,last_played);'
        self.database('mdblcache.db',schema+"""
            INSERT INTO watched_status VALUES ('movie','584',0,0,'2026-01-04'),('episode','1412',8,8,'2026-01-04');
        """)
        self.database('traktcache.db',schema+"""
            INSERT INTO watched_status VALUES ('movie','9615',0,0,'2015-01-04'),('episode','89247',1,9,'2015-01-04');
            WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<4100)
                INSERT INTO watched_status SELECT 'episode','910000',1,i,'2026-01-01' FROM n;
        """)
        self.database('watched.db',schema+"""
            INSERT INTO watched_status VALUES ('movie','9799',0,0,'2026-01-02'),('movie','13804',0,0,'2026-01-04');
        """)
        history = m.History(self.u)
        lib = m.Collection(history)
        self.assertNotIn(('tvshow','910000'), history.recent)
        self.assertEqual([i['done'] for i in lib.path(5)], [True,True,False,True,False])
        self.assertEqual(m.following(lib.path(5)),2)
        self.assertEqual(sum(i['done'] for i in lib.path(4)),4)
        self.assertEqual(lib.records['9799']['date'],'2026-01-03')
        self.assertTrue(lib.records['11']['done'])
        self.assertTrue(lib.records['77959']['seen'])
        self.assertFalse(lib.records['77959']['done'])
        self.assertFalse(lib.records['60735.6.9']['seen'])

    def test_umbrella_trakt_ranges_and_aliases(self):
        file = self.database('traktSync.db','CREATE TABLE watched(key TEXT, value TEXT, date INTEGER);','umbrella')
        con = sqlite3.connect(str(file))
        try:
            con.executemany('INSERT INTO watched VALUES(?,?,0)',[
                ('syncMovies'+'c'*32, repr(['tt0232500','tt0123456'])),
                ('syncTVShows'+'1'*32, repr([({'tmdb':'62688'},100,{5:[(1,8),(10,15)]}),
                                            ({'tmdb':'60735'},210,{6:[(5,9)]})])),
                ('syncMoviesSomethingElse',repr(['tt0076759']))])
            con.commit()
        finally:
            con.close()
        self.database('metacache.db',"""
            CREATE TABLE metadata(db_type TEXT,tmdb_id TEXT,imdb_id TEXT);
            INSERT INTO metadata VALUES('movie','900001','tt0123456');
        """)
        h=m.History(self.u)
        lib=m.Collection(h)
        self.assertTrue(lib.records['9799']['done'])
        self.assertFalse(lib.records['11']['done'])
        self.assertFalse(lib.records['62688.5.9']['done'])
        self.assertTrue(lib.records['60735.6.9']['done'])
        self.assertEqual(h.mark(dict(kind='tvshow',num='62688',season=5,episodes=15))['next_ep'],9)
        self.assertTrue(h.mark(dict(kind='movie',num='900001'))['done'])
        self.assertFalse(h.mark(dict(kind='tvshow',num='900001'))['seen'])

    def test_umbrella_mdb_explicit_season_and_untouched_profile(self):
        self.database('mdbSync.db',"""
            CREATE TABLE mdb_watched_movies(imdb,tmdb,last_watched_at);
            INSERT INTO mdb_watched_movies VALUES('tt0232500','','2026-02-01');
            CREATE TABLE mdb_watched_episodes(show_imdb,show_tmdb,season,episode,last_watched_at);
            INSERT INTO mdb_watched_episodes VALUES('','62688',5,9,'2026-02-01');
        """,'umbrella')
        self.database('watched.db',"""
            CREATE TABLE watched(media_type,tmdb_id,season,episode,last_played,overlay);
            INSERT INTO watched VALUES('season','83867',1,0,'2026-02-02',5);
        """,'umbrella')
        lib=m.Collection(m.History(self.u))
        for token in ('9799','62688.5.9','83867.1'):
            self.assertTrue(lib.records[token]['done'])
        self.assertFalse(lib.records['83867.2']['done'])
        self.assertNotIn('next_ep', lib.records['83867.1'])
        self.u.root = self.u.root/'profiles/other'
        self.u.pov = self.u.root/'addon_data/plugin.video.pov'
        self.assertFalse(m.Collection(m.History(self.u)).records['9799']['seen'])

    def test_kodi_library_uses_parent_show_not_episode_id_and_distinguishes_resume(self):
        self.database('MyVideos131.db',"""
            CREATE TABLE movie(idMovie,idFile);
            CREATE TABLE episode(idEpisode,idShow,idFile,c12,c13);
            CREATE TABLE uniqueid(media_id,media_type,type,value TEXT);
            CREATE TABLE files(idFile,playCount,lastPlayed,idPath,strFilename);
            CREATE TABLE path(idPath,strPath);
            CREATE TABLE bookmark(idFile,type,timeInSeconds);
            INSERT INTO uniqueid VALUES (1,'movie','tmdb','9799'),(2,'tvshow','tmdb','62688'),
                (3,'episode','tmdb','89247'),(4,'movie','imdb','tt0076759');
            INSERT INTO movie VALUES (1,1),(4,4);
            INSERT INTO episode VALUES (3,2,2,5,9);
            INSERT INTO files VALUES (1,1,'2025-01-01',0,''),(2,1,'2025-02-01',0,''),(4,NULL,'2025-03-01',0,''),
                (5,1,'2025-01-02',1,'?mode=play_media&mediatype=movie&tmdb_id=584'),
                (6,1,'2025-01-03',2,'?action=play_Item&season=8&episode=8&tmdb=1412'),
                (7,1,'2025-01-03',2,'?action=seasons&tmdb=13804');
            INSERT INTO bookmark VALUES(4,1,60);
            INSERT INTO path VALUES (1,'plugin://plugin.video.pov/'),(2,'plugin://plugin.video.umbrella/');
        """,None)
        self.database('MyVideos132.db','CREATE TABLE incomplete(id);',None)
        lib=m.Collection(m.History(self.u))
        for token in ('9799','62688.5.9','584','1412.8.8'):
            self.assertTrue(lib.records[token]['done'],token)
        for token in ('11','89247.1.9','13804'):
            self.assertFalse(lib.records[token]['done'],token)
        self.assertTrue(lib.records['11']['seen'])

    def test_cast_card_does_not_assume_same_order_or_resolve_ambiguous_names(self):
        from urllib.parse import quote
        import xml.etree.ElementTree as ET
        base='https://image.tmdb.org/t/p/w185/'
        actors=[dict(title='A',poster=base+'aa.jpg'),dict(title='B',poster=base+'bb.jpg')]
        self.assertEqual(m.actor_index(actors,'שם אחר','image://'+quote(base+'bb.jpg',safe='')+'/'),1)
        self.assertEqual(m.actor_index(actors,'a',''),0)
        self.assertIsNone(m.actor_index(actors+[actors[0]],'A',''))
        xml=ET.parse(SKIN/'xml/DialogVideoInfo.xml')
        control=lambda key:xml.find(".//control[@id='%d']"%key)
        self.assertIn('![',control(5).findtext('visible'))
        self.assertIn('cinema51,info',control(7881).findtext('onclick'))
        for n in range(3):
            self.assertIn('cinema51,face%d'%n,control(7890+n).findtext('onclick'))

    def playing(self, told=None, uid='', imdb='tt9', title='הסדרה', shown=400, kind='tvshow'):
        """What "where have I seen them?" makes of a film that plays: `shown` others passed the home since."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / 'metacache.db'
        kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcvfs', 'deep62', 'five_about')}
        kodi['xbmcgui'] = SimpleNamespace(WindowXMLDialog=object)
        with patch.object(sys, 'dont_write_bytecode', True), patch.dict(sys.modules, kodi), patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
            sys.modules.pop('cinema51', None)
            import cinema51          # (patch.dict takes it out again)
        with closing(sqlite3.connect(db)) as c, c:
            c.execute('CREATE TABLE metadata (db_type TEXT, tmdb_id TEXT, meta TEXT)')
            c.execute('INSERT INTO metadata VALUES (?,?,?)', (kind, '77', json.dumps({'title': 'הסדרה', 'year': 2020})))
            c.executemany('INSERT INTO metadata VALUES (?,?,?)', [(kind, str(1000 + i), json.dumps({'title': 'אחרת %d' % i})) for i in range(shown)])
        says = {'VideoPlayer.TVShowTitle': title if kind == 'tvshow' else '', 'VideoPlayer.Title': title, 'VideoPlayer.DBType': 'episode' if kind == 'tvshow' else 'movie',
                'VideoPlayer.UniqueID(tmdb)': uid, 'VideoPlayer.IMDBNumber': imdb}
        u = SimpleNamespace(get=lambda k: says.get(k, ''), p=lambda k: json.dumps(told) if told and k == 'script.trakt.ids' else '', pov=db.parent)
        return (cinema51.source(u, True) or {}).get('num')

    def test_the_series_that_plays_is_known_however_many_were_shown_since(self):
        self.assertEqual(self.playing(), '77')
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt9', 'tvdb': 3}, title='שם אחר'), '5')
        self.assertIsNone(self.playing(title='שם אחר'))

    def test_what_another_film_left_behind_is_not_believed(self):
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt8', 'tvdb': 3}), '77')
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt9', 'tvdb': 3}, imdb=''), '77')          # (a channel right after an episode)
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt9'}), '77')                              # (a film's)
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt9', 'tvdb': 3}, kind='movie'), '77')     # (a series')
        self.assertEqual(self.playing({'tmdb': 5, 'imdb': 'tt9', 'tvdb': None}, kind='movie'), '5')

    def test_no_history_lookup_or_playcount_in_private_mode(self):
        self.u.vis=lambda _:True
        with patch.object(m,'rows',side_effect=AssertionError):
            h=m.History(self.u)
            h.prime([dict(kind='movie',num='9799',played=1)])
            self.assertFalse(m.Collection(h).records['9799']['done'])
            self.assertTrue(h.private)

    def test_profile_changes_and_privacy_during_async_fetch_stop_database_access(self):
        history=m.History(self.u)
        with patch.object(m,'rows',side_effect=AssertionError):
            self.u.allowed=lambda:False
            history.prime([dict(kind='movie',num='11',played=1)])
            self.u.allowed=lambda:True
            self.u.vis=lambda key: 'StudioPrivacy' in key
            history.prime([dict(kind='movie',num='11',played=1)])
        self.assertFalse(history.recent)

    def test_same_id_different_media_season_and_partial_rewatch(self):
        self.database('watched.db', """
            CREATE TABLE watched_status(db_type,media_id,season,episode,last_played);
            CREATE TABLE progress(db_type,media_id,season,episode,last_played,curr_time);
            INSERT INTO watched_status VALUES ('episode','11',1,1,'2026-02-01'),
                ('movie','9799',0,0,'2025-04-01');
            INSERT INTO progress VALUES ('movie','9799',0,0,'2026-03-01',125),
                ('episode','11',2,1,'2026-02-02',450);
        """)
        h=m.History(self.u)
        self.assertFalse(h.mark(dict(kind='movie',num='11'))['seen'])
        self.assertTrue(h.mark(dict(kind='movie',num='9799'))['done'])
        self.assertTrue(h.mark(dict(kind='tvshow',num='11',season=1,episode=1))['done'])
        part=h.mark(dict(kind='tvshow',num='11',season=2,episode=1))
        self.assertTrue(part['seen'])
        self.assertFalse(part['done'])
        self.assertFalse(h.mark(dict(kind='tvshow',num='11',season=2,episode=2))['seen'])
