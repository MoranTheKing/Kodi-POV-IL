"""Search and waiting room regressions. Isolate the Kodi module stubs."""
import sys, unittest, datetime, tempfile, types, json, time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
base=Path(__file__).resolve().parents[1]/'skin.povil.onyx'/'scripts'
with patch.dict(sys.modules),patch.object(sys,'path',[str(base)]+sys.path):
 for name in ('rooms43','catalog22','expand43','lineup40','arrivals41','plan40','shelf21','studio_core21','fresh42','evidence43'):
  sys.modules.pop(name,None)
 sys.modules['xbmcaddon']=types.SimpleNamespace()
 sys.modules['xbmc']=types.SimpleNamespace()
 sys.modules['xbmcgui']=types.SimpleNamespace(WindowXMLDialog=object)
 import rooms43 as room, expand43 as expand, lineup40 as calendar, arrivals41, shelf21, studio_core21 as core
class TestSearch(unittest.TestCase):
 def setUp(self):
  lab=tempfile.TemporaryDirectory()
  self.addCleanup(lab.cleanup)
  self.pov=Path(lab.name)/'plugin.video.pov'
  self.store=self.pov.parent/'skin.povil.onyx'
  self.pov.mkdir()
  self.store.mkdir()
  self.today=datetime.date.today()
  self.data={'total_pages':3,'results':[dict(id=42,media_type='movie',title='כותר',release_date='2001-01-01'),dict(id=42,media_type='tv',name='כותר',first_air_date='2020-08-06'),dict(id=42,media_type='person',name='כותר'),dict(id=43,media_type='movie',title='כותר',adult=True),dict(id=0,media_type='movie',title='לא תקין')]}
  self.url=[]
  modules=patch.dict(sys.modules,{'shelf21':shelf21})
  modules.start()
  self.addCleanup(modules.stop)
  self.client=patch.object(expand.catalog22,'provider',lambda u:lambda url:self.url.append(url) or self.data)
  self.client.start()
  self.addCleanup(self.client.stop)
 def save(self,p,d):
  p.write_text(json.dumps(d),encoding='utf8')
  return True
 def allowed(self):return True
 def results(self,q='כותר',tv=False,local=()):
  return expand.matches(self,local,q,tv,1,self.allowed)[0]
 def persist(self):
  index={room.key(d):d for d in self.results()}
  index['tvshow:42']['dates']=[[3,2,self.today.isoformat()]]
  state={'wait':{k:{'rule':0} for k in index}}
  self.save(self.store/room.STORE,state)
  self.assertTrue(expand.remember(self,state,index))
  return state
 def test_kind_and_id_are_the_identity(self):
  self.assertEqual([room.key(x)for x in self.results()],['movie:42','tvshow:42'])
  self.assertEqual(len(self.results(local=self.results())),2)
 def test_tv_only(self):
  self.assertEqual([room.key(x)for x in self.results(tv=True)],['tvshow:42'])
  self.assertTrue(self.url[0].startswith('/3/search/tv?'))
 def test_hidden(self):
  self.save(self.store/'hidden32.json',dict(version=1,keys=[room.digest(('film','42'))]))
  self.assertEqual([room.key(x)for x in self.results()],['tvshow:42'])
 def test_empty_or_cancelled_does_not_call_provider(self):
  self.assertEqual(self.results('  !  '),[])
  expand.matches(self,[],'x',False,1,lambda:False)
  self.assertFalse(self.url)
 def test_encoding(self):
  q='א & include_adult=true?'
  self.results(q)
  params=parse_qs(urlsplit(self.url[0]).query)
  self.assertEqual(params['include_adult'],['false'])
  self.assertEqual(params['query'],[q])
 def test_offline(self):
  d=dict(self.results()[0],original='My Movie')
  self.data=None
  self.assertEqual(self.results('my movie',local=[d]),[d])
 def test_rebuilt_cards_retain_separate_titles(self):
  state=self.persist()
  self.assertEqual(set(expand.restored(self,expand.links(state))),set(state['wait']))
  self.assertTrue(expand.remember(self,{},{}))
  self.assertEqual(expand.restored(self,expand.links(state)),{})
 def test_schedule_has_real_dates_only(self):
  self.persist()
  res=calendar.build(self.pov,self.store)
  self.assertEqual([i['origin'] for i in res['shows']],[['onyx']])
  self.assertEqual([(x['season'],x['episode']) for x in res['events']],[(3,2)])
  res=calendar.build(self.pov,self.store,hidden=[room.digest(('series','42'))])
  self.assertEqual(res['shows'],[])
  self.assertEqual(res['events'],[])
 def test_watch_is_not_an_automatic_subtitle_job(self):
  self.persist()
  self.save(self.store/'he_avail_cache.json',{'42:movie:0:0:he':dict(names=['example'],ts=time.time())})
  ctx={}
  items=arrivals41.collect(self.pov,self.store,ctx=ctx)
  self.assertEqual(ctx['movies'],[])
  self.assertEqual({i['kind'] for i in items},{'movie','tvshow'})
 def test_isolation(self):
  self.persist()
  self.assertFalse(calendar.requests_from_board(self.store/'different'/'plugin.video.pov'))
 def test_remote_header_does_not_consume_card_navigation(self):
  win=type('Weekly',(),{'button':None,'setProperty':lambda *a:None,'clearProperty':lambda *a:None})()
  self.assertFalse(core._header_key(win,3))
  win.button=0
  self.assertTrue(core._header_key(win,3))
  self.assertTrue(core._header_key(win,92))
  self.assertFalse(win._top47)
  self.assertFalse(core._header_key(win,92))
if __name__=='__main__':unittest.main()
