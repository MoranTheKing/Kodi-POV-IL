"""Independent POV folder order, local timing, suggestions and bounded prefetch."""
import datetime as dt
import hashlib, json, sqlite3, sys, tempfile, time, types, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import xml.etree.ElementTree as ET
from onyx_windows import flat

D=Path(__file__).resolve().parents[1]
BASE='skin.povil.onyx'
scripts = str(D/BASE/'scripts')
with patch.object(sys, 'dont_write_bytecode', True), patch.object(sys, 'path', [scripts] + sys.path), patch.dict(sys.modules, {'xbmc':NS(), 'xbmcgui':NS(WindowXMLDialog=object)}):
 for module in ('sync32','shelf21','velocity23','tonight23','weekly31','studio_core21','badges23','week_data31'):
  sys.modules.pop(module,None)
 import sync32 as align, shelf21 as shelf, velocity23 as speed, tonight23 as night, weekly31 as weekly
 import studio_core21 as core, badges23

class Alignment(unittest.TestCase):
 def setUp(self):
  self.pair='c'*24
  self.points=[[10,.5],[110,.7],[310,1.1],[610,1.7]]
 def test_personal_takes_priority(self):
  self.assertEqual(align.suggest([],200,0,-8)[0],-8)
  self.assertEqual(align.suggest(self.points,310,0)[0],11)
  self.assertIsNone(align.suggest(self.points,1700,0))
 def test_no_model_from_close_or_inconsistent_marks(self):
  for p in [[],self.points[:3],[[11,0],[12,.1],[20,.2],[610,1]],self.points+[[715,-3]],[[10,0],[120,0],[240,0],[400,0]],[None]*10]:
   self.assertIsNone(align.model(p))
 def test_reject_ambiguous_track(self):
  h=dict(language='heb',index=1)
  def check(items,enabled):
   resp=dict(result=dict(currentsubtitle=h,subtitles=items,subtitleenabled=enabled))
   with patch.object(align.xbmc,'executeJSONRPC',lambda q:json.dumps(resp),create=True):return align.track()
  self.assertTrue(check([h],True))
  self.assertFalse(check([h,h],True))
  self.assertFalse(check([h],False))
 def test_bound_to_stream_link_token_and_cut(self):
  token='v1'
  cut='cut1:'+'f'*32
  entry=dict(selection_token=token,stream_hash=core.digest('file'),selection_hash=core.digest('sub'),mode='global',key='a'*16+'|'+cut,cut_signature=cut)
  props={'moransubs.current_sub_token':token,'moransubs.current_sub':'sub'}
  with tempfile.TemporaryDirectory() as tmp:
   f=Path(tmp)/'one.srt';f.write_bytes('משפט'.encode())
   def attempt(**kwargs):
    props['subsync.delivered.'+token]=json.dumps(dict(entry,**kwargs))
    return align.pair_id(NS(p=props.get),f,NS(getPlayingFile=lambda:'file'))
   self.assertTrue(attempt())
   for field in entry:self.assertIsNone(attempt(**{field:'incorrect'}))
   old=attempt();f.write_bytes('משפט אחר'.encode());self.assertNotEqual(attempt(),old)
 def test_no_panel_without_a_running_preview_aware_service(self):
  self.assertIsNone(align.open_panel(NS(p=lambda k:'')))
 def test_no_sidecar_fallback(self):
  self.assertIsNone(align.pair_id(NS(p=lambda k:''),None,None))
 def test_cancel_restores_pause_and_position(self):
  a=align.Align();a.valid=lambda restoring=False:True
  a.initial=0;a.applied=13;a.accepted=False;a.rewound=True;a.paused=True;a.t=17;a.identity='same'
  done=[];a.adjust=lambda t,restoring=False:done.append(t) if restoring else self.fail("expected rollback");a.player=NS(seekTime=done.append,pause=lambda:done.append('pause'));a.u=NS(vis=lambda k:False)
  with patch.object(align,'current',lambda p,u:'same'):a.restore()
  self.assertEqual(done,[0,17,'pause'])
  done.clear();a.valid=lambda restoring=False:False;a.restore();self.assertEqual(done,[])

class Evening(unittest.TestCase):
 def movie(self,i,n=100,genre='קומדיה',grade=7):
  return dict(kind='movie',title='סרט '+str(i),duration=n*60,plot='תקציר',gs=[genre],poster='a',num=str(i),rating=grade,grade=grade,rt={'avg':str(grade),'imdb':str(grade),'tmdb':str(grade)})
 def test_sorting_preserves_tail(self):
  pool=[self.movie(1,120,grade=9),self.movie(2,76),self.movie(3,120,'אקשן')]+[self.movie(i,115)for i in range(4,41)]
  d=night.shortlist(pool)
  self.assertEqual([e['num'] for e in d[:3]],['1','2','3'])
  self.assertIn('מ־2 מקורות',d[0]['match'])
  self.assertCountEqual([e['num']for e in pool],[e['num']for e in d])
 def test_personal_opt_in(self):
  pool=[self.movie(1,110,grade=9),dict(self.movie(2),reason='מהמועדפים שלכם')]
  self.assertEqual(night.shortlist(pool,0,True)[0]['num'],'2')
  self.assertEqual(night.shortlist(pool,0,False)[0]['num'],'1')
 def test_strict_gates_before_sort(self):
  cache={f'{i}:movie:0:0:he':dict(ts=time.time(),names=['he']) for i in (1,2,3,4,6,7)}
  pool=[self.movie(1),self.movie(2,150),self.movie(3,100,'אקשן'),self.movie(4,grade=5),self.movie(5),self.movie(6),self.movie(7)]
  selected=night.rank(pool,'movie',1,105,6,True,cache,({('movie','6')},{},{('movie','7')},set()),{},False)
  self.assertEqual([d['num'] for d in night.shortlist(selected)],['1'])
 def test_source_average(self):
  d=self.movie(1,grade=8)
  now=time.time()
  result=badges23.ratings(d,dict(at=now,ok=True,ratings={'imdb':'9.0','trakt':'70%'}),now)
  self.assertEqual(float(result['avg']),8)
  self.assertNotIn('vote_average.gte',night.param('movie',0,105,0,1))
 def test_empty_view(self):
  self.assertEqual(night.shortlist([]),[])
  self.assertEqual(len(night.shortlist([self.movie(1)])),1)


class Performance(unittest.TestCase):
 def test_slow_device(self):
  self.assertTrue(core.eco('2 GB',8,'1500 MB'))
  self.assertTrue(core.eco('4 GB',2,'3000 MB'))
  g=speed.Governor()
  self.assertEqual([g.sample(18)for _ in range(3)],[False,False,True])
  self.assertEqual([g.sample(42)for _ in range(6)],[True]*5+[False])
 def test_lookahead(self):
  a=speed.LookAhead()
  a.step('movies',1);a.step('movies',2)
  self.assertFalse(a.candidate(False,.3))
  self.assertFalse(a.candidate(True,.8))
  self.assertEqual(a.candidate(False,.5),(5011,7))
  self.assertFalse(a.candidate(False,.7))
  a.step('movies',1);self.assertFalse(a.candidate(False,.9))
  a.step('tv',2);self.assertFalse(a.candidate(False,.9))
  a.step('tv',1);a.step('tv',2);a.step('tv',3)
  self.assertEqual(a.candidate(False,.6),(5021,6))
  a.step('tv',2);self.assertEqual(a.candidate(False,.6),(5021,9))
 def test_weekly_mismatch_never_returns_another_item(self):
  u=NS(count=lambda n:10,prefix=lambda n,j:str(j),get=lambda k:'1'if k.endswith('rank)')else'wrong')
  self.assertEqual(weekly.listing(u,5011,'movie',dict(ids=['123'])),[])
 def test_lookahead_no_access_in_eco(self):
  speed.LookAhead().prefetch(NS(p=lambda k:'1'),(5011,7),'t')
class Continue(unittest.TestCase):
 def setUp(self):
  self.today=dt.date(2026,12,17)
  self.info=dict(total_aired_eps=15,extra_info=dict(next_episode_to_air=dict(season_number=3,episode_number=1,air_date='2026-12-18')))
 def test_counts_and_future(self):
  s=shelf.calendar(self.info,{(1,2),(2,2)},self.today)
  self.assertEqual(s['next'],'עונה 3 בעוד יומיים')          # (tomorrow evening in America: here the day after, as in the list of episodes)
  self.assertIn('2 מתוך 15',s['advance'])
  self.assertNotIn('next',shelf.calendar(self.info,{(3,1)},self.today))
 def test_missing_dates_do_not_invent_premiere(self):
  self.assertEqual(shelf.calendar({},set(),self.today),{})
  self.assertEqual(shelf.calendar(dict(extra_info=True),set(),self.today),{})
  self.info['extra_info']['next_episode_to_air']['air_date']='2026-02-30'
  self.assertFalse(shelf.calendar(self.info,set(),self.today))
 def test_recent_season(self):
  season=dict(season_data=[dict(air_date='2026-12-12',season_number=2)])
  self.assertIn('עונה 2',shelf.calendar(season,{(1,2)},self.today)['recent'])
  self.assertNotIn('recent',shelf.calendar(season,{(2,1)},self.today))
 def test_same_key_only_within_a_series(self):
  def p(k,n,e):return shelf.pin_key(dict(kind=k,num=n,episode=e))
  self.assertEqual(p('episode','5',2),p('episode','5',3))
  self.assertNotEqual(p('movie','5',2),p('episode','5',2))
  self.assertNotEqual(p('episode','5',2),p('episode','6',2))
 def test_hide_restore(self):
  with tempfile.TemporaryDirectory()as tmp:
   path=Path(tmp)
   u=NS(allowed=lambda:True,store=path,save=lambda f,d:f.write_text(json.dumps(d)))
   h=core.digest(('series',7))
   self.assertTrue(shelf.conceal(u,[h]))
   self.assertEqual(shelf.hidden(u),[h])
   u.allowed=lambda:False
   self.assertFalse(shelf.conceal(u,[]))
   self.assertFalse(shelf.hidden(u))
   u.allowed=lambda:True
   self.assertTrue(shelf.conceal(u,[]))
   self.assertFalse(shelf.hidden(u))
 def test_read_only_dedupe(self):
  with tempfile.TemporaryDirectory()as tmp:
   db=Path(tmp)
   for name in ('watched','traktcache','metacache'):
    c=sqlite3.connect(db/(name+'.db'))
    if name=='metacache':
     c.execute('create table metadata(db_type,tmdb_id,meta)')
     c.execute('insert into metadata values(?,?,?)',('tvshow','1',json.dumps(dict(self.info,tmdb_id=1))))
    else:
     c.execute('create table watched_status(db_type,media_id,season,episode)')
     c.execute("insert into watched_status values('episode','1',1,1)")
    c.commit();c.close()
   before={p.name:p.read_bytes()for p in db.iterdir()}
   with patch.dict(sys.modules,{'studio_core21':core}):
    s=shelf.schedules(db,['1','1',None,'bad'])
   self.assertIn('פרק אחד',s['1']['advance'])
   self.assertEqual(before,{p.name:p.read_bytes()for p in db.iterdir()})

class RtlLabels(unittest.TestCase):
 def test_first_words_preserved(self):
  sentence='השארתי לך את המפתח ליד דלת הכניסה, אבל לפני שניכנס צריך לבדוק אם מישהו ראה אותנו מגיעים לכאן עם המזוודות הכבדות האלה.'
  short=core.fit33(sentence,3100)
  self.assertTrue(short.startswith('השארתי לך את המפתח'))
  self.assertTrue(short.endswith('…'))
  self.assertTrue(core.fit33(sentence,3490,2).startswith('השארתי'))
 def test_balanced(self):
  title='ההרפתקאות המופלאות של סוכנות הבילוש המיוחדת בירושלים ובתל אביב'
  a,b=core.fit33(title,3220,2).splitlines()
  self.assertEqual(a+' '+b,title)
  self.assertLess(abs(core.width33(a)-core.width33(b)),480)
  self.assertNotIn('\\n',a+b)
 def test_short_and_mixed(self):
  for s in ('','שלום','סדרה חדשה','VIP 4','קו 42 בשעה 19:30','חלק 2 – פרק 14'):
   self.assertEqual(core.fit33(s,2000,2),s)
 def test_bounded_across_fonts(self):
  for limit in (690,1040,1350,1400,1770,1950,2930,3100,3220,3490):
   for sample in ['ש'*160,'W'*150,'חלק 2 בסרט משנת 2026 '*7,'מילים קצרות וארוכות הרבה יותר '*5,'MMIIIi .' *20]:
    for n in (1,2,4):
     rows=core.fit33(sample,limit,n).splitlines()
     self.assertLessEqual(len(rows),n)
     self.assertTrue(all(core.width33(s)<=limit for s in rows))
 def test_track_disabled_only_eligible_for_restore(self):
  cur=dict(index=2,language='heb')
  r=json.dumps(dict(result=dict(currentsubtitle=cur,subtitles=[cur],subtitleenabled=False)))
  with patch.object(align.xbmc,'executeJSONRPC',lambda q:r,create=True):
   self.assertIsNone(align.track())
   self.assertTrue(align.track(False))
 def test_no_external_reload_if_preview(self):
  a=align.Align();a.valid=lambda:True;a.phase='listen';a.started=time.monotonic()-1;a.applied=a.initial=0
  a.lines=[[10.0,12,'משפט']];a.index=1
  a.seek=lambda:None
  log=[];a.adjust=lambda t:log.append(t) or True
  for at in (10.15,10.0,9.90,8.7,10.8):
   a.phase='listen';a.player=NS(getTime=lambda:at);a.handle(7)
  self.assertEqual(log,[0,0,0,13,-8])
 def test_click_retry(self):
  v=night.Tonight();v.slot=5;v.failed=True;v.items=[];v.pending=False;v.nav='top'
  count=[];v.reload=lambda:count.append(1)
  v.change()
  self.assertEqual(count,[1]);self.assertEqual(v.nav,'row')
 def test_hebrew_availability(self):
  now=time.time()
  for k,s,e in (('movie',0,0),('episode',1,1)):
   key='3:%s:%d:%d:he'%(k,s,e)
   def test(obj):return core.availability({key:obj},'3',s,e,now)
   self.assertFalse(test(dict(ts=now-720000,names=['A'])))
   self.assertFalse(test(dict(ts=now+10,names=['A'])))
   self.assertFalse(test(dict(ts=now,names=[])))
   self.assertTrue(test(dict(ts=now-60,names=['A'])))
   self.assertTrue(test(dict(ts=now-60,embedded=True)))
 def test_two_different_selections_not_same_pair(self):
  p=Path
  a=align.Align();a.u=NS(allowed=lambda:True,p=lambda k:"info");a.delivery="info";a.player=None;a.identity=('film','token','srt');a.selected='same'
  with tempfile.TemporaryDirectory()as d:
   f=p(d)/'tmp.srt';f.write_bytes(b'one')
   a.source=f;a.signature=(f.stat().st_mtime_ns,3)
   with patch.object(align,'track',lambda allow:'same'),patch.object(align,'current',lambda pp,u:('film','new','srt')):
    self.assertFalse(a.valid(True))
   f.write_bytes(b'replaced')
   with patch.object(align,'track',lambda allow:'same'),patch.object(align,'current',lambda pp,u:a.identity):
    self.assertFalse(a.valid(True))


class FavouriteOrder(unittest.TestCase):
 def setUp(self):
  base = D/'plugin.program.kodipovilwizard/resources/libs/patches'
  with patch.object(sys, 'dont_write_bytecode', True), patch.object(sys, 'path', [str(base)] + sys.path), patch.dict(sys.modules):
   sys.modules.pop('pov_favorites_order', None)
   sys.modules.pop('povil_rtl', None)
   import pov_favorites_order, povil_rtl
   self.order, self.rtl = pov_favorites_order, povil_rtl

 def test_separate_directions_and_profiles(self):
  with tempfile.TemporaryDirectory() as tmp:
   with patch.object(self.order, '_path', return_value=str(Path(tmp)/'current')):
    self.assertTrue(self.order.direction('tvshows', False, True))
    self.assertTrue(self.order.direction('tvshows', False))
    self.assertFalse(self.order.direction('tvshows', True))
    self.assertFalse(self.order.direction('movies', False))
    with self.assertRaises(ValueError): self.order.direction('../escape', True, True)
   with patch.object(self.order, '_path', return_value=str(Path(tmp)/'next')):
    self.assertFalse(self.order.direction('tvshows', False))

 def test_folder_route_guard(self):
  calls=[]
  xb=NS(getInfoLabel=lambda _label:folder,executebuiltin=calls.append)
  urls=['plugin://plugin.video.pov/?mode=build_tvshow_list&action=favorites_tvshows',
        'plugin://plugin.video.pov/?mode=build_season_list&tmdb_id=1',
        'plugin://plugin.video.pov/?mode=build_movie_list&action=favorites_tvshows',
        'plugin://another/?mode=build_tvshow_list&action=favorites_tvshows']
  with patch.dict(sys.modules,{'xbmc':xb}),patch.object(self.order,'direction') as change,patch.object(self.order,'current',return_value='az'):
   for folder in urls:self.order.reverse_folder()
   change.assert_called_once_with('tvshows',True,True)
  self.assertEqual(calls,['Container.Refresh'])

 def test_independent_season_path_and_pinned_items(self):
  def item(i,pin=''):
   props={'SpecialSort':pin}
   return ('plugin://plugin.video.pov/?mode=build_season_list&tmdb_id='+str(i),
           NS(setProperty=props.__setitem__,getProperty=lambda k:props.get(k,'')),True)
  items=[item(1),item(2),item(3,'bottom')]
  with patch.dict(sys.modules,{'pov_favorites_order':self.order}), patch.object(self.order,'direction',return_value=True):
   result=self.rtl._favourite_folder(items,'tvshows',False)
   self.assertEqual([e[0]for e in result],[items[i][0]+'&povil_from=favorites' for i in (1,0,2)])
   self.assertEqual(self.rtl._favourite_folder(result,'tvshows',False)[0][0].count('povil_from='),1)
   self.assertEqual(self.rtl._favourite_folder(items,'movies',False)[0][0],items[1][0])

class PreviewVisibility(unittest.TestCase):
 def test_native_slider_yields_only_while_the_timing_dialog_owns_it(self):
  dialog=ET.parse(D/BASE/'xml/DialogSlider.xml')
  self.assertEqual([v.text for v in flat(dialog.getroot()).iter('visible')][:2], ['String.IsEmpty(Window(home).Property(five.night))',          # (the night mode moves this slider itself: nobody has to see it)
      '!Window.IsVisible(11172) + !String.IsEqual(Window(home).Property(studio.align33),1)'])
