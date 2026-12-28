"""Onyx TV planner and comparison. All provider and profile data is synthetic."""
import datetime as dt
import itertools
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

from onyx_looks import holds

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
SCRIPTS = SKIN / 'scripts'
stubs = dict(xbmc=NS(getInfoLabel=lambda k: '', getCondVisibility=lambda k: False,
                     getSkinDir=lambda: 'skin.povil.onyx', executebuiltin=Mock(), Monitor=object),
             xbmcgui=NS(WindowXMLDialog=object, Window=lambda n: NS(getProperty=Mock(), setProperty=Mock()),
                        getScreenHeight=lambda: 720),
             xbmcaddon=NS(Addon=Mock()), xbmcvfs=NS(translatePath=lambda p: p))
with patch.object(sys, 'dont_write_bytecode', True), patch.object(sys, 'path', [str(SCRIPTS)] + sys.path), patch.dict(sys.modules, stubs):
    for f in SCRIPTS.glob('*.py'):
        sys.modules.pop(f.stem, None)
    import lineup40 as schedule
    import plan40
    import arrivals41, velocity23, season23, fresh42
    import studio_core21 as core
    import tonight23
    import onyx21

TODAY = dt.date(2026, 12, 30)
NOW = 2000000


def day(offset):
    return (TODAY + dt.timedelta(days=offset)).isoformat()


def action(n):
    return NS(getId=lambda: n, getAmount1=lambda: 0, getAmount2=lambda: 0)


class Calendar(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name)
        self.base = self.profile/'addon_data'/'plugin.video.pov'
        self.base.mkdir(parents=True)
        self.subs = self.base.parent/'subtitles'
        self.subs.mkdir()
        self.local = self.db('watched.db', """
            CREATE TABLE favorites(db_type,tmdb_id,title);
            CREATE TABLE progress(db_type,media_id,last_played);
            CREATE TABLE watched_status(db_type,media_id,season,episode,last_played);
            INSERT INTO favorites VALUES('tvshow','12','סדרה'), ('movie','8','סרט');
        """)
        self.meta = self.db('metacache.db', """
            CREATE TABLE metadata(db_type,tmdb_id,meta,expires);
            CREATE TABLE season_metadata(tmdb_id,meta,expires);
        """)

    def db(self, name, schema):
        con = sqlite3.connect(self.base/name, isolation_level=None)
        self.addCleanup(con.close)
        con.executescript(schema)
        return con

    def setup_show(self, n=12, offset=0, episode=1, **extra):
        nxt = dict(show_id=n, season_number=2, episode_number=episode, air_date=day(offset))
        obj = dict(tmdb_id=n, tvshowtitle='שם לדוגמה', season_data=[dict(season_number=2, air_date=day(-15))],
                   extra_info=dict(next_episode_to_air=nxt))
        obj.update(extra)
        self.meta.execute("INSERT INTO metadata VALUES('tvshow',?,?,?)", (str(n), json.dumps(obj), NOW+5000))

    def build(self, services=(), **kw):
        return schedule.build(self.base, self.subs, services, today=TODAY, now=NOW, **kw)

    def refresh(self, reader, enqueue, wait=lambda _sec:True, active=lambda:True, hidden=()):
        ctx = {}
        def save(path, data):
            path.write_text(json.dumps(data))
        u = NS(store=self.profile, root=self.profile, pov=self.base, subs=self.subs, save=save)
        arrivals41.collect(self.base, self.subs, hidden=hidden, ctx=ctx)
        ctx['suggestions'] = fresh42.recommendations(u, ctx)
        result = []
        fresh42.refresh(u, ctx, active, wait, lambda *args:result.append(args), reader, enqueue)
        return result[-1][0] if result else []

    def test_missing_series_date_fetched_once_and_rechecked_against_watched(self):
        today = dt.date.today().isoformat()
        raw = dict(id=12, name='סדרה', last_episode_to_air=dict(show_id=12,season_number=3,episode_number=1,air_date=today))
        reader = Mock(side_effect=lambda url:raw if '/tv/' in url else dict(id=8,title='סרט'))
        queue = Mock(return_value=True)
        first = self.refresh(reader,queue)
        self.assertEqual([(d['num'],d['tag']) for d in first],[('12','עונה חדשה')])
        self.assertEqual(self.refresh(reader,queue),first)
        self.assertEqual(reader.call_count,2)
        queue.assert_called_once()
        self.local.execute("INSERT INTO watched_status VALUES('episode','12',3,1,?)",(today,))
        self.assertNotIn('12', [d['num'] for d in self.refresh(reader,queue)])

    def test_no_metadata_no_sub_cache_reloads_a_completed_job_without_reopening(self):
        self.local.execute("DELETE FROM favorites WHERE db_type='tvshow'")
        reader = Mock(side_effect=lambda path:dict(id=8,title='סרט') if '/movie/8?' in path else dict(results=[]))
        queue = Mock(return_value=True)
        def complete(delay):
            (self.subs/'he_avail_cache.json').write_text(json.dumps({'8:movie:0:0:he':dict(ts=time.time(),names=['release'])}))
            return False
        result = self.refresh(reader,queue,complete)
        self.assertEqual([(i['num'],i['he']) for i in result],[('8','נמצאו כתוביות בעברית')])
        self.assertEqual(self.refresh(reader,queue),result)
        queue.assert_called_once()

    def test_no_profile_history_offline_and_cached_discovery_have_honest_labels(self):
        self.local.execute("DELETE FROM favorites")
        reader = Mock(return_value=dict(results=[dict(id=89,title='סרט',adult=True),
                                                  dict(id=90,title='כותר',adult=False)]))
        queue = Mock()
        result = self.refresh(reader,queue)
        self.assertEqual([(i['source'],i['num']) for i in result],[('catalog','90')])
        self.assertEqual(self.refresh(reader,queue),result)
        self.assertEqual(reader.call_count,2)
        queue.assert_not_called()
        (self.profile/fresh42.CACHE).unlink()
        offline = self.refresh(Mock(side_effect=OSError),queue,hidden=[core.digest(('film','771'))])
        self.assertTrue(offline)
        self.assertTrue(all(i['source']=='starter' and not i['he'] and 'day' not in i and i['num']!='771' for i in offline))

    def test_abort_stops_network_and_refresh_queue_is_bounded(self):
        reader, queue = Mock(),Mock(return_value=True)
        self.assertEqual(self.refresh(reader,queue,active=lambda:False),[])
        reader.assert_not_called()
        queue.assert_not_called()
        for n in range(21,41):
            self.local.execute("INSERT INTO favorites VALUES('movie',?,?)",(str(n),'סרט'))
            self.meta.execute("INSERT INTO metadata VALUES('movie',?,?,?)",(str(n),json.dumps(dict(tmdb_id=n,title='סרט')),0))
        reader.return_value = dict(results=[])
        for _ in range(3):
            self.refresh(reader,queue)
        self.assertEqual(queue.call_count,2)
        self.assertLessEqual(reader.call_count,8)

    def test_bootstrap_and_observer_are_mutually_exclusive_with_the_legacy_path(self):
        """Exactly one of the two looks after the profile that is open: when the home opens or, while its first row is still on its way, once it is there (Timers.xml, povil_go).
        A build whose chart nobody has told the skin about is asked for it at once. Where a script is awake for the small things of a start (wake12.py) the bootstrap is one of them."""
        legacy, combined = 'povil_wizard.py,profile_bootstrap.py', 'onyx21.py,boot42'
        def asks(root, tag):
            return {what: next(n.get('condition') for n in root.findall(tag) if what in n.text) for what in (legacy, combined)}
        home = asks(ET.parse(SKIN/'xml/Home.xml').getroot(), 'onload')
        clock = asks(next(t for t in ET.parse(SKIN/'xml/Timers.xml').getroot() if t.findtext('name') == 'povil_go'), 'onstart')
        empty = 'String.IsEmpty(Window(home).Property(%s))'
        asked = ('Skin.HasSetting(POVILChild)', 'String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)', 'Player.HasVideo', 'Skin.HasSetting(StudioPreview)',
                 'Skin.HasSetting(Onyx2LowMotion)', 'System.AddonIsEnabled(plugin.program.kodipovilwizard)', empty%'povil.community.movie',
                 'Skin.HasSetting(TopOwn_movie)', empty%'inf.begun', empty%'inf.chores')
        for yes in itertools.product((False,True), repeat=len(asked)):
            true = {question for question, said in zip(asked, yes) if said}
            child, marked, video, preview, still, wizard, no_chart, known, early, nobody = yes
            runs = combined if not (child or marked or video) and (preview or still or wizard and no_chart) else legacy
            now = [what for what in home if holds(home[what], true)]
            if early:
                self.assertEqual(now, [combined] if runs == combined and not known else [], true)
                now = [what for what in clock if holds(clock[what], true)]
                if runs == legacy and not nobody:
                    self.assertEqual(now, [], true)
                    continue
            self.assertEqual(now, [runs], true)

    def test_arrivals_separate_a_movie_from_a_series_and_never_infer_a_match(self):
        now = dt.datetime.combine(TODAY, dt.time(12)).timestamp()
        self.setup_show(offset=-1)
        self.meta.execute("INSERT INTO metadata VALUES('movie','8',?,?)", (json.dumps(dict(tmdb_id=8, title='כותר')), now))
        def listing(**kwargs):
            return arrivals41.collect(self.base, self.subs, today=TODAY, now=now, **kwargs)
        self.assertEqual([r['tag'] for r in listing()], ['עונה חדשה'])
        def save(**event):
            (self.subs/'he_avail_cache.json').write_text(json.dumps({'8:movie:0:0:he': event}))
        for args in [dict(ts=now+1, names=['x']), dict(ts=now-604801, names=['x']),
                     dict(ts=now, names=[]), dict(ts=now-601, ttl=600, names=['x'])]:
            save(**args)
            self.assertEqual(len(listing()), 1)
        save(ts=now, names=['x'])
        self.assertEqual([r['kind'] for r in listing()], ['movie', 'tvshow'])
        self.assertEqual(len(listing(hidden=[core.digest(('film','8'))])), 1)
        self.local.execute("INSERT INTO watched_status VALUES('movie','8',0,0,?)", (day(0),))
        self.assertEqual([r['num'] for r in listing()], ['12'])
        self.local.execute("INSERT INTO watched_status VALUES('episode','12',2,1,?)", (day(0),))
        self.assertEqual(listing(), [])

    def test_arrivals_batch_premiere_no_future_and_child_gate(self):
        self.setup_show(offset=0)
        batch = [dict(season=2, episode=e, premiered=day(offset)) for e, offset in [(1,0),(2,0),(3,2)]]
        self.meta.execute("INSERT INTO season_metadata VALUES('12_2',?,?)", (json.dumps(batch), NOW+1))
        items = arrivals41.collect(self.base, self.subs, today=TODAY, now=NOW)
        self.assertEqual([(d['season'],d['episode']) for d in items], [(2,1)])
        with patch.object(arrivals41, 'collect') as collect:
            arrivals41.show(NS(allowed=lambda:False))
            collect.assert_not_called()

    def test_timeline_partial_rewatch_future_special_and_wrong_id(self):
        self.setup_show(episode=5, offset=2, duration=1800, season_data=[
            dict(season_number=2, air_date=day(-16), episode_count=6),
            dict(season_number=0, air_date=day(-20), episode_count=4)])
        self.local.executescript("""
            ALTER TABLE progress ADD COLUMN season;
            ALTER TABLE progress ADD COLUMN episode;
            ALTER TABLE progress ADD COLUMN curr_time;
            INSERT INTO progress VALUES('episode','12','x',2,3,900);
            INSERT INTO watched_status VALUES('episode','12',2,1,'x'),('episode','12',2,1,'y'),
                ('episode','12',2,2,'z'),('episode','12',0,1,'z');
        """)
        r = season23.timeline(self.base,'12',TODAY)
        self.assertEqual((r['marks'],r['left'],r['minutes']), ([(2,2,4)],2,45))
        self.assertIn('50%', r['summary'])
        self.assertIn('02.01.27', r['next'], 'the evening of the first in America: here it is the second, as in the list of episodes')
        self.assertFalse(season23.timeline(self.base,'11',TODAY))
        batch = [dict(season=2,episode=4,duration=2700,premiered=day(0))]
        self.meta.execute("INSERT INTO season_metadata VALUES('12_2',?,?)", (json.dumps(batch), NOW))
        self.assertEqual(season23.timeline(self.base,'12',TODAY)['minutes'],60)

    def test_adaptive_late_frames_then_recovery(self):
        g = velocity23.Governor()
        for delay in (2.4, .096, .10):
            g.sample('50',delay)
        self.assertEqual((g.busy,g.light),(True,False))
        for _ in range(3):
            g.sample('39,0',.18)
        self.assertTrue(g.light)
        for _ in range(5):
            g.sample(60)
        self.assertTrue(g.light)
        self.assertFalse(g.sample(60))
        self.assertFalse(g.busy)
        for _ in range(8):
            g.sample(50,3)
        self.assertFalse(g.busy)

    def test_right_click_hold_context_and_back_are_distinct(self):
        tile = NS(getPosition=lambda:(900,600), getWidth=lambda:250, getHeight=lambda:210)
        w = NS(hold=Mock(),getControl=lambda n:tile)
        gui = NS(getScreenWidth=lambda:1280,getScreenHeight=lambda:720)
        with patch.dict(sys.modules,dict(xbmcgui=gui)):
            for key in (101,411,117):
                a = NS(getId=lambda:key,getAmount1=lambda:640,getAmount2=lambda:455)
                self.assertEqual(core.media_key(w,a), (0,None))
                self.assertEqual(core.held_slot(w,a,4600,3,2),2 if key==117 else 0)
            self.assertEqual(core.held_slot(w,action(101),4600,3,2),-1)
            self.assertEqual(core.media_key(w,action(92)), (92,None))
            self.assertEqual(w.hold.call_count,3)
        for f in (SKIN/'resources/skins/Default/1080i').glob('Onyx*.xml'):
            if f.stem.endswith('5'):          # (the windows of Onyx 5 have real buttons only: Kodi itself hears the finger)
                continue
            root = ET.parse(f)
            self.assertEqual(len(root.findall(".//control[@id='4439']")),1,f.name)

    def test_favorites_never_run_untrusted_provider_commands(self):
        u = NS(clean=lambda x:x,allowed=lambda:True,call=Mock())
        core.favorite_action(u, dict(num='88)',kind='movie',title='name'))
        u.call.assert_not_called()
        core.favorite_action(u, dict(num='88',kind='episode',series='series"),Quit()',title='episode'))
        link = u.call.call_args[0][0]
        self.assertIn('mediatype=tvshow&tmdb_id=88',link)
        self.assertNotIn('Quit()',link)

    def test_dedupe_per_episode_and_only_current_subtitle_evidence(self):
        self.setup_show()
        items = [dict(season=2, episode=n, premiered=day(n-1)) for n in range(1, 5)]
        self.meta.execute("INSERT INTO season_metadata VALUES('12_2',?,?)", (json.dumps(items), NOW+1))
        self.local.execute("INSERT INTO watched_status VALUES('episode','12',2,2,'yesterday')")
        (self.subs/'he_avail_cache.json').write_text(json.dumps({
            '12:episode:2:1:he': dict(ts=NOW-1, names=['ok']),
            '12:episode:2:3:he': dict(ts=NOW-100, ttl=60, names=['expired']),
            '12:episode:2:4:he': dict(ts=NOW-10, embedded=True),
        }))
        result = self.build()
        self.assertEqual([r['episode'] for r in result['events']], [1, 3, 4])
        self.assertEqual([r['he'] for r in result['events']], ['נמצאו כתוביות בעברית', '', 'דווח על עברית מובנית'])

    def test_two_seven_day_windows_and_no_guessed_date(self):
        for n, offset in enumerate([-8, -7, -1, 0, 6, 7], 100):
            self.local.execute("INSERT INTO progress VALUES('episode',?,0)", (str(n),))
            self.setup_show(n, offset)
        result = self.build()
        self.assertEqual([r['num'] for r in result['events']], ['101','102','103','104'])
        self.assertEqual(len(result['shows']), 7)

    def test_active_services_only_and_cached_calendar_deduplication(self):
        for key in ('trakt', 'mdbl'):
            con = self.db(key+'cache.db', 'CREATE TABLE '+key+'_data(id TEXT, data TEXT);')
            items = [dict(id=n, show=dict(ids=dict(tmdb=n)), first_aired=day(2),
                          season=1, episode=2, sort_title='Title s01 e02') for n in [12, 55 if key=='mdbl' else 44]]
            con.execute('INSERT INTO '+key+'_data VALUES(?,?)', (key+'_get_my_calendar_'+day(-3)+'_10', json.dumps(items)))
        self.assertEqual(self.build()['events'], [])
        self.assertEqual({d['num'] for d in self.build(['trakt'])['events']}, {'12','44'})
        self.assertEqual(len(self.build(['mdbl','trakt'])['events']), 3)
        self.assertEqual({item['title'] for item in self.build(['mdbl'])['events']}, {'סדרה','Title'})

    def test_authoritative_date_change_removes_stale_entry(self):
        self.setup_show()
        items = [dict(season=2, episode=1, premiered=day(12))]
        self.meta.execute("INSERT INTO season_metadata VALUES('12_2',?,?)", (json.dumps(items), NOW+5000))
        self.assertFalse(self.build()['events'])

    def test_profile_only_hidden_adult_and_untrusted_artwork(self):
        self.setup_show(adult=True)
        self.assertFalse(self.build()['shows'])
        self.local.execute("INSERT INTO progress VALUES('episode','4',0)")
        self.setup_show(4, poster='special://temp/untrusted', fanart='https://example.org/unsafe')
        show, = self.build()['shows']
        self.assertEqual((show['poster'], show['bg']), ('',''))
        self.assertFalse(self.build(hidden=[core.digest(('series','4'))])['shows'])
        self.assertFalse(schedule.build(self.profile/'other'/'addon_data'/'pov', self.subs)['shows'])

    def test_direct_kodi_favourite_does_not_execute_commands_or_import_movies(self):
        (self.profile/'favourites.xml').write_text("""<favourites>
<favourite name="Good">ActivateWindow(10025,"plugin://plugin.video.pov/?mode=build_season_list&amp;tmdb_id=333",return)</favourite>
<favourite name="Other">ActivateWindow(10025,"plugin://other/?mode=build_season_list&amp;tmdb_id=444",return)</favourite>
<favourite name="Movie">RunPlugin("plugin://plugin.video.pov/?mode=play_media&amp;tmdb_id=99")</favourite>
</favourites>""")
        self.assertEqual({s['num'] for s in self.build()['shows']}, {'12','333'})

    def test_empty_corrupt_read_only_and_local_timestamp(self):
        self.meta.execute("INSERT INTO metadata VALUES('tvshow','12','[',0)")
        self.meta.execute("INSERT INTO metadata VALUES('tvshow','12','{}',0)")
        self.assertEqual(self.build()['events'], [])
        self.assertIsNone(schedule.as_date('2026-02-30'))
        stamp = dt.datetime.fromisoformat('2026-12-31T23:30:00-08:00')
        self.assertEqual(schedule.as_date(stamp.isoformat()), stamp.astimezone().date())
        profile = self.profile/'new'/'addon_data'/'pov'
        self.assertEqual(schedule.build(profile, self.subs, services=['trakt','mdbl'])['shows'], [])
        self.assertFalse(profile.exists())

    def test_child_rejected_before_read_and_profile_rechecked(self):
        with patch.object(schedule, 'build') as read:
            plan40.show(NS(allowed=lambda: False))
            read.assert_not_called()
        self.setup_show()
        w = self.window()
        w.u.same = lambda: False
        w.onAction(action(7))
        self.assertIsNone(w.choice)
        w.close.assert_called_once()

    def window(self, private=False):
        w = plan40.Planner()
        w.close = Mock()
        w.values = {}
        w.setProperty = w.values.__setitem__
        w.setup(NS(p=lambda k: '', same=lambda: True, allowed=lambda: True, child=lambda: False,
                   vis=lambda k: private), self.build())
        w.paint()
        return w

    def test_rtl_empty_quick_return_and_touch_opens_seasons(self):
        self.setup_show()
        w = self.window()
        w.onAction(action(521))
        self.assertEqual((w.day,len(w.items)), (1,1))
        w.onAction(action(1))
        self.assertEqual((w.focus,w.values['empty']), ('days','1'))
        w.onAction(action(7))
        self.assertEqual((w.day, w.focus), (0, 'list'))
        self.assertIsNone(w.choice)
        w.onClick(4512)
        w.onAction(action(511))
        self.assertEqual(w.day,1)
        w.onClick(4510)
        w.onClick(4530)
        self.assertEqual(w.choice,dict(kind='tvshow',num='12'))
        w = self.window(private=True)
        self.assertNotIn('עונה',w.values['facts'])
        self.assertNotIn('פרק 1',w.values['meta0'])

    def test_comparison_focus_and_back_remote_or_touch(self):
        for index in (0, 4, 6, 7):
            w = tonight23.Tonight()
            w.items = list(range(8))
            original = w.items
            w.idx, w.compare, w.lock = index, False, threading.RLock()
            w.valid = lambda: True
            w.paint = Mock()
            w.onClick(4771)
            self.assertEqual((len(w.items),w.items[w.idx]), (3,index))
            w.onAction(action(2))
            if index % 2:
                w.onClick(4770)
            else:
                w.onAction(action(92))
            self.assertIs(w.items, original)
            self.assertEqual(w.idx, index)

    def test_labels_and_dialog_controls(self):
        self.assertEqual(onyx21.clean('[COLORdarkgoldenrod]אב[/COLOR] [COLOR magenta]גד[/COLOR]'), 'אב גד')
        self.assertEqual(schedule.text('[B]א[/B]'), 'א')
        xml = ET.parse(SKIN/'resources/skins/Default/1080i/OnyxCalendar40.xml')
        ids = [c.get('id') for c in xml.iter('control') if c.get('id')]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertTrue({'4411','4499','4502','4517','4523','4530'}.issubset(ids))
