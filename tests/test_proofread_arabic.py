"""Aligned Arabic proofread context, translation routing and retry regression tests."""
from pathlib import Path
from unittest import mock
import tempfile
import sys
import unittest

import test_embedded_steps_resolve as fixture

LITE = 'gemini-3.5-flash-lite'
FULL = 'gemini-3.8-flash'
HY = 'gemini-4-hydrogen'
FAST = 'gemini-helium'
AR = 'هل أنت ذاهبة؟'
HE = 'אתה הולך?'
EN = 'Are you going?'


def cue(index, start, body):
    return '%s\n00:00:%02d,000 --> 00:00:%02d,990\n%s' % (index, start, start, body)


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = fixture._load()
        cls.t = cls.mods['resources.lib.translate']
        cls.ctx = cls.t.gp_context
        with mock.patch.dict(sys.modules, cls.mods):
            from resources.lib import gender_proofread, arabic_gender
            cls.gp = gender_proofread
            cls.ag = arabic_gender
            cls.mods.update({m.__name__: m for m in (gender_proofread, arabic_gender)})

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.path = str(Path(self.folder) / 'test.he.srt')
        self.src = cue(133, 5, EN)
        self.text = cue(1, 5, HE)
        Path(self.path).write_text(self.text, encoding='utf-8')
        patches = [mock.patch.dict(sys.modules, self.mods),
                   mock.patch.object(self.t.kodi_utils, 'log', lambda *a, **k: None),
                   mock.patch.object(self.t.kodi_utils, 'get_bool', lambda k, d=False: True),
                   mock.patch.object(self.t.kodi_utils, 'get_setting',
                                     lambda k, d='': {'model': LITE, 'api_key': 'fake'}.get(k,d)),
                   mock.patch.object(self.gp, 'exhausted_today', lambda *a: False)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_actual_model_and_reference(self):
        for model in [FULL, 'models/gemini-3.7-flash', 'Gemini-3.8-Flash-001']:
            self.assertTrue(self.ctx.skip(model, 'ar'))
            for ref in ['', None, '?', '-', 'he', 'es']:
                self.assertFalse(self.ctx.skip(model, ref))
        for model in [LITE, 'gemini-2.5-flash', 'gemini-3-flash-preview',
                      'gemini-2.5-flash-lite', 'gemini-3-flash-lite-preview', HY, FAST, '']:
            self.assertFalse(self.ctx.skip(model, 'ar'))

    def test_source_mapping_and_ambiguous_cues(self):
        s = [cue(40,2,EN),cue(75,3,EN)]
        o = [cue(1,3,HE),cue(2,4,HE)]
        self.assertEqual(self.ctx.aligned(s,o,{40:'bad',75:AR}), {1:AR})
        self.assertFalse(self.ctx.aligned(s+[cue(76,3,EN)],o,{75:AR}))
        self.assertFalse(self.ctx.aligned(s,o+[cue(3,3,HE)],{75:AR}))
        self.assertFalse(self.ctx.aligned(s+[cue(75,7,EN)],o,{75:AR}))

    def test_rejected_material_and_other_languages(self):
        hints={1:AR,2:'hola',3:'xyz'+self.t._AR_EXPLICIT_MARKERS[0],4:'שורה',5:AR*300}
        self.assertEqual(self.ctx.safe_hints(hints,self.t._AR_EXPLICIT_MARKERS),{1:AR})

    def test_retry_on_helium_keeps_aligned_arabic(self):
        calls=[]
        def send(model,prompt):
            calls.append((model,prompt))
            if model==FULL:
                raise self.gp.Skip(model)
            return '1|את הולכת?'
        out,rep=self.gp.proofread([EN],[HE],send,arabic={1:AR})
        self.assertEqual([c[0] for c in calls],[FULL,FAST])
        self.assertIn(' | AR: '+AR+' | HE: ',calls[0][1])
        self.assertIn('it is no evidence either way',calls[0][1])
        self.assertEqual(calls[1][1],calls[0][1])
        self.assertEqual(rep['model'],FAST)
        self.assertEqual(out,['את הולכת?'])

    def test_answered_failure_does_not_request_second_model(self):
        send=mock.Mock(side_effect=self.gp.Spent(FULL))
        _,r=self.gp.proofread([EN],[HE],send,arabic={1:AR})
        self.assertEqual(send.call_count,1)
        self.assertEqual(r['spent'],FULL)

    def test_guards_remain_active(self):
        for bad in ('את הולכת? '+AR,'את מטיילת?', 'את הולכת!!!', 'את לא הולכת?'):
            out,rep=self.gp.proofread([EN],[HE],lambda *args:'1|'+bad,arabic={1:AR})
            self.assertEqual(out,[HE])
            self.assertEqual(rep['refused'],1)

    def test_actual_request_fallback(self):
        def generate(**kw):
            if kw['model']==FULL:
                raise self.t.gemini.QuotaExceeded('mock')
            return ''
        with mock.patch.object(self.gp,'note_exhausted'), mock.patch.object(self.t.gemini,'generate',side_effect=generate) as ask:
            _,r=self.t._run_gender_proofread([self.text],self.src,'fake',LITE,[],lambda:False,arabic={133:AR})
        self.assertEqual([c.kwargs['model'] for c in ask.call_args_list],[FULL,FAST])
        self.assertIn(' | AR: ',ask.call_args_list[0].kwargs['prompt'])
        self.assertIn(AR,ask.call_args_list[1].kwargs['prompt'])
        self.assertEqual(r['model'],FAST)

    def test_cache_linkage_and_cleanup(self):
        self.ctx.save(self.path,self.text,self.src,False,{133:AR})
        self.assertEqual(self.t._gp_cached_inputs(self.path,self.src,False),{'arabic':{133:AR}})
        self.assertFalse(self.t._gp_cached_inputs(self.path,self.src,True))
        self.assertFalse(self.t._gp_cached_inputs(self.path,self.src+'x',False))
        with mock.patch.object(self.t.kodi_utils,'get_bool',return_value=False):
            self.assertFalse(self.t._gp_cached_inputs(self.path,self.src,False))
        self.assertEqual(self.t.cache._sidecar_parent(self.path+'.gpk1'),self.path)
        self.t._gp_mark(self.path,{'model':FULL})
        self.assertFalse(Path(self.path+'.gpk1').exists())

    def test_cache_skip_is_not_success_and_never_rescheduled(self):
        self.ctx.save(self.path,self.text,self.src,True,{133:AR})
        self.assertNotIn(AR,Path(self.path+'.gpk1').read_text(encoding='utf-8'))
        self.assertFalse(self.t._proofread_due(self.path,self.src,object()))
        self.assertFalse(self.t._gp_done(self.path))
        entry={'marker':self.path,'path':self.path,'src':self.path}
        self.assertFalse(self.t._gp_later_alive(entry))
        with mock.patch.object(self.t,'_gp_later_file') as queue, mock.patch.object(self.t.gemini,'generate') as gen:
            self.t._gp_later_add({'why':'busy'}, self.path,self.src,{})
            self.t._proofread_opened(self.path,self.src,'','',None,lambda p:p,lambda:False,{})
            gen.assert_not_called()
            queue.assert_not_called()
        Path(self.path).write_text(self.text+'x',encoding='utf-8')
        self.assertEqual(self.ctx.load(self.path,self.src),(False,{}))

    def test_unknown_cached_and_pooled_legacy_file(self):
        self.ctx.save(self.path,self.text,self.src,True,{})
        self.t._gp_ref_mark(self.path,'?')
        with mock.patch.object(self.t.kodi_utils,'get_setting',side_effect=lambda k,d='':{'api_key':'fake','model':FULL}.get(k,d)):
            self.assertTrue(self.t._proofread_due(self.path,self.src,object()))
        self.assertFalse(self.t._gp_cached_inputs(self.path,self.src,False))

    def run_job(self,model,reference,enabled=True,proof=True,handler=True):
        job=fixture.Job(self.mods,folder=self.folder,views=False,handler=handler)
        job.qa_settings={'model':model}
        job.qa_bools={'gender_ref_arabic':enabled,'gender_proofread':proof}
        job.qa_proof=lambda **kw:''
        plan=mock.Mock()
        ref={'ar':AR,'es':'Hola','he':'שלום'}.get(reference)
        plan.next.return_value=(reference,{n:ref for n in range(1,61)}) if ref else (None,None)
        with mock.patch.object(self.t,'_embedded_reference',return_value=None), \
             mock.patch.object(self.ag,'begin',return_value=(plan,{})):
            job.run()
        self.assertTrue(job.saved,'no saved translation')
        return [(model,prompt) for (model,kind),(_,prompt) in zip(job.sent,job.prompts)
                if prompt.startswith('You proofread')]

    def test_resolve_flash_ar(self):
        self.assertEqual(self.run_job(FULL,'ar'),[])
        slots=list(Path(self.folder).rglob('*.he.srt.gpk1'))
        self.assertTrue(slots)
        for slot in slots:
            self.assertTrue(self.ctx.load(str(slot)[:-5])[0])
            self.assertFalse(Path(str(slot)[:-5]+'.gp').exists())

    def test_resolve_flash_he(self):
        calls = self.run_job(FULL, 'he')
        self.assertEqual([m for m, _ in calls], [HY])
        self.assertNotIn(' | AR: ', calls[0][1])

    def test_resolve_legacy_flash_he(self):
        calls = self.run_job('gemini-2.5-flash', 'he')
        self.assertEqual([m for m, _ in calls], [HY])

    def test_unusable_arabic_does_not_skip(self):
        with mock.patch.object(self.t.prompt, 'build_gender_block', return_value=''):
            self.assertEqual([m for m, _ in self.run_job(FULL, 'ar')], [FAST])

    def test_resolve_lite_ar(self):
        calls=self.run_job(LITE,'ar')
        self.assertEqual([m for m,_ in calls],[FULL])
        self.assertIn(' | AR: '+AR,calls[0][1])
        self.assertFalse(list(Path(self.folder).rglob('*.gpk1')))

    def test_resolve_lite_he(self):
        calls=self.run_job(LITE,'he')
        self.assertEqual([m for m,_ in calls],[HY])
        self.assertNotIn(' | AR: ',calls[0][1])

    def test_resolve_lite_other(self):
        calls=self.run_job(LITE,'es')
        self.assertEqual([m for m,_ in calls],[FULL])
        self.assertNotIn(' | AR: ',calls[0][1])

    def test_resolve_flash_missing(self):
        self.assertEqual([m for m,_ in self.run_job(FULL,None)],[FAST])

    def test_resolve_flash_reference_disabled(self):
        self.assertEqual([m for m,_ in self.run_job(FULL,'ar',enabled=False)],[FAST])

    def test_resolve_proof_disabled(self):
        self.assertEqual(self.run_job(LITE,'ar',proof=False),[])
        self.assertFalse(list(Path(self.folder).rglob('*.gpk1')))

    def test_automatic_pick_persists_lite_context(self):
        self.assertEqual(self.run_job(LITE,'ar',handler=False),[])
        slots=list(Path(self.folder).rglob('*.he.srt.gpk1'))
        self.assertTrue(slots)
        self.assertTrue(any(AR in f.read_text(encoding='utf-8') for f in slots))


    def test_effective_fallback_to_lite(self):
        with mock.patch.object(self.t._ModelFallback,'__init__',self.force_lite):
            calls=self.run_job(FULL,'ar')
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],FAST)
        self.assertIn(' | AR: ',calls[0][1])

    @staticmethod
    def force_lite(obj,chosen,**kwargs):
        obj.model=LITE
        obj.chosen=chosen
        obj.fallback=LITE
        obj.why=''

    def test_opened_cache_consumes_only_its_matching_reference(self):
        self.ctx.save(self.path,self.text,self.src,False,{133:AR})
        with mock.patch.object(self.t,'_title_cast',return_value=([],'','')), \
             mock.patch.object(self.t,'_proofread_stopper',return_value=lambda:False), \
             mock.patch.object(self.t.gemini,'generate',return_value='') as gen:
            self.t._proofread_opened(self.path,self.src,'','',lambda *a:None,
                                     lambda p:p,lambda:False,{})
        self.assertEqual(gen.call_count,1)
        self.assertIn(' | AR: '+AR,gen.call_args.kwargs['prompt'])
        self.assertTrue(self.t._gp_done(self.path))
        self.assertFalse(Path(self.path+'.gpk1').exists())


import test_gp_later as later


class Queue(later.Base):
    def prepare(self):
        state=self.add()
        state['entries'][0]['next']=0
        later.gp_later.save(self.queue,state)
        self.bools['gender_ref_arabic']=True

    def test_queue_discards_retranslated_flash_reference_without_any_call(self):
        self.prepare()
        t=later.translate
        t.gp_context.save(self.path,later.HE,later.EN,True,{})
        with mock.patch.object(t.gemini,'generate') as ask:
            t.gp_later_tick()
        ask.assert_not_called()
        self.assertEqual(later.gp_later.load(self.queue)['entries'],[])
        self.assertFalse(t._gp_done(self.path))
        self.assertFalse(self.contributed)

    def test_queue_keeps_hints_local_and_drops_after_success(self):
        self.prepare()
        t=later.translate
        t.gp_context.save(self.path,later.HE,later.EN,False,{1:AR})
        self.assertNotIn(AR,Path(self.queue).read_text(encoding='utf-8'))
        with mock.patch.object(t.gemini,'generate',return_value='') as ask:
            self.assertEqual(t.gp_later_tick(),'answered')
        self.assertEqual(ask.call_count,1)
        self.assertIn(' | AR: '+AR,ask.call_args.kwargs['prompt'])
        self.assertTrue(t._gp_done(self.path))
        self.assertFalse(Path(self.path+'.gpk1').exists())
        self.assertNotIn(AR,str(self.contributed))
