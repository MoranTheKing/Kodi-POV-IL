"""Onyx TV planner and comparison. All provider and profile data is synthetic."""
import datetime as dt
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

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
