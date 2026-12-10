"""MoranSubs 0.3.122: a viewer's manual subtitle delay is learned again, safely.

Field (10 Dec 2026): no human sync report reached the pool after 31 Oct. The delay watcher asked Kodi's
JSON-RPC for a 'subtitledelay' player property; Kodi 21.3 rejects it ("does not match any of the defined enum
values"), so every read was 0. The Player.SubtitleDelay label shows the real value ("0.700 s" after seven
subtitledelayplus presses on the QA Kodi). Kodi also saves that delay per file path and restores it on the next
play of the same path (local file and http, checked on the QA Kodi), so the viewer's stored fix must not be
applied on top of it, and the same viewer resuming must not count as a second vote.

The delay's sign (reviewer, 10 Dec 2026; seen on the QA Kodi): a positive Kodi delay shows the subtitle EARLIER (a
cue at 30.0 s showed at 29.5 s under +1.0, and was not yet shown at 30.5 s under -1.0). Our fix map is
t' = t - offset, so the viewer's d folds in as offset + d*1000 (until 0.3.122 it was subtracted -- never active, as the
delay was never read). Kodi's JSON-RPC never had the property the old watcher asked for, so the viewer records in the
pool from before 1 Nov 2026 are "watched untouched" votes on a machine fix and are judged as machine records.

Runs on the legacy SubSync harness (tools/test_subsync_remote_playback_safety.py), pointed at the current tree."""
import ast
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    'legacy_subsync_safety_for_delay', ROOT / 'tools/test_subsync_remote_playback_safety.py')
legacy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(legacy)
legacy.LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'
Base = legacy.RemotePlaybackSafety
CUT = 'cut1:' + 'd' * 32
PLAYING = 'Show.S01E03.1080p.WEB-DL.Mixed'
NEW, OLD = 1796000000, 1790000000          # written after / before 1 Nov 2026 (subsync._HUMAN_REAL_SINCE)
KODI21_REFUSAL = json.dumps({'error': {'code': -32602, 'message': 'Invalid params.'}, 'id': 1, 'jsonrpc': '2.0'})


class HumanDelayLearning(unittest.TestCase):
    setUp = Base.setUp
    _stream_hash = Base._stream_hash
    _selection_snapshot = Base._selection_snapshot
    _selection_matches = Base._selection_matches
    _bound_job = Base._bound_job

    # ---- helpers -------------------------------------------------------------
    def kodi_delay(self, label, rpc=KODI21_REFUSAL):
        xbmc = sys.modules['xbmc']
        xbmc.getInfoLabel = Mock(side_effect=lambda name: label if name == 'Player.SubtitleDelay' else '')
        xbmc.executeJSONRPC = Mock(return_value=rpc)

    def record(self, offset=0.0):
        return {'key': 'subtitlehash|' + CUT, 'playing': PLAYING, 'scale': 1.0, 'offset': offset,
                'mode': 'global', 'cut_signature': CUT, 'info': {'tmdb_id': '1'}}

    def own_fix(self, offset=1200.0, base=0.0):
        sa = self.sub.sync_align
        return {'v': self.sub._VERDICT_VERSION, 'status': sa.STATUS_FIXABLE, 'scale': 1.0,
                'offset_ms': offset, 'mode': 'global', 'segments': [], 'diag': 'human-confirmed exact media cut',
                'own_fix': 1, 'base_scale': 1.0, 'base_offset_ms': base, 'human_delay_ms': offset - base}

    def community(self, entry, sub_hash='subtitlehash'):
        registry = self.sub._sync_registry_release(PLAYING, CUT).lower()
        pool = types.ModuleType('resources.lib.pool')
        pool.sync_map = Mock(return_value={sub_hash + '|' + registry: entry})
        pool.worker_norm_release = lambda s: str(s or '').lower()
        return patch.dict(sys.modules, {'resources.lib.pool': pool})

    # ---- reading the delay ---------------------------------------------------
    def test_delay_label_parses_kodi_format(self):
        parse = self.sub.parse_delay_label
        self.assertEqual(parse('0.700 s'), 0.7)
        self.assertEqual(parse('-1.250 s'), -1.25)
        self.assertEqual(parse('1,500 s'), 1.5)
        self.assertIsNone(parse(''))
        self.assertIsNone(parse('Player.SubtitleDelay'))

    def test_delay_comes_from_the_label_not_the_refused_rpc_property(self):
        self.kodi_delay('0.700 s')
        self.assertEqual(self.sub.kodi_subtitle_delay(), 0.7)
        sys.modules['xbmc'].executeJSONRPC.assert_not_called()
        # no label and Kodi 21's refusal: unknown, never a made-up 0
        self.kodi_delay('')
        self.assertIsNone(self.sub.kodi_subtitle_delay())
        # an older Kodi that still answers the property
        self.kodi_delay('', rpc=json.dumps({'result': {'subtitledelay': -0.4}}))
        self.assertEqual(self.sub.kodi_subtitle_delay(), -0.4)

    # ---- one viewing session -------------------------------------------------
    def test_changed_and_settled_delay_is_reported_with_what_was_on_screen(self):
        session = self.sub.DelaySession(self.record(offset=500.0))
        for t in range(40):                       # 400 s watched
            session.sample(0.0 if t < 6 else 1.2, True)
        rep = session.report()
        self.assertEqual(rep['offset_ms'], 500.0 + 1200.0)
        self.assertEqual((rep['base_offset_ms'], rep['base_scale']), (500.0, 1.0))
        self.assertAlmostEqual(rep['human_delay_ms'], 1200.0)
        self.assertEqual(rep['origin'], 'human')

    def test_a_positive_delay_is_folded_in_as_an_earlier_subtitle(self):
        # Kodi +1.0 = the subtitle 1 s earlier on screen; the stored fix must move the cue the same way
        rep = self.sub.finalize_delay_session(self.record(offset=0.0), 1.0, 600, settled_s=400)
        self.assertEqual(rep['offset_ms'], 1000.0)
        srt = '1\n00:00:30,000 --> 00:00:32,000\nAAAA\n'
        out = self.sub.sync_align.retime(srt, rep['scale'], rep['offset_ms'])
        self.assertIn('00:00:29,000 --> 00:00:31,000', out)
        rep = self.sub.finalize_delay_session(self.record(offset=0.0), -1.0, 600, settled_s=400)
        self.assertIn('00:00:31,000 --> 00:00:33,000',
                      self.sub.sync_align.retime(srt, rep['scale'], rep['offset_ms']))

    def test_untouched_inherited_or_unsettled_delay_is_not_a_report(self):
        # Kodi restored 1.2 s for this file (or kept it from the previous subtitle): never touched here
        session = self.sub.DelaySession(self.record())
        for _ in range(40):
            session.sample(1.2, True)
        self.assertIsNone(session.report())
        # changed, then stopped two minutes later
        session = self.sub.DelaySession(self.record())
        for t in range(32):
            session.sample(0.0 if t < 20 else 1.2, True)
        self.assertEqual(session.settled_s(), 120)
        self.assertIsNone(session.report())
        # paused time and unreadable samples do not count as watching or as a change
        session = self.sub.DelaySession(self.record())
        session.sample(0.0, True)
        session.sample(None, True)
        session.sample(0.0, False)
        self.assertEqual((session.watched, session.changed_at), (20, None))

    def test_same_viewer_resuming_is_not_a_second_vote(self):
        key = 'subtitlehash|' + CUT
        self.sub._load_verdicts = Mock(return_value={key: self.own_fix(offset=1200.0)})
        session = self.sub.DelaySession(self.record())
        for t in range(40):
            session.sample(0.0 if t < 3 else 1.3, True)   # within 0.5 s of the stored fix
        rep = session.report()                             # kept here as the finer fix, never a second vote
        self.assertEqual((rep['offset_ms'], rep['repeat']), (1300.0, True))
        session = self.sub.DelaySession(self.record())
        for t in range(40):
            session.sample(0.0 if t < 3 else 2.5, True)   # a new correction: shared
        rep = session.report()
        self.assertEqual(rep['offset_ms'], 2500.0)
        self.assertNotIn('repeat', rep)
        # a fix other viewers shared (stored here after use) is not this device's own vote
        self.sub._load_verdicts = Mock(return_value={key: dict(self.own_fix(offset=1200.0), own_fix=0)})
        session = self.sub.DelaySession(self.record())
        for t in range(40):
            session.sample(0.0 if t < 3 else 1.2, True)
        self.assertNotIn('repeat', session.report())

    def test_a_refinement_is_kept_here_but_not_shared(self):
        src = (ROOT / 'service.subtitles.kodipovilai/service.py').read_text(encoding='utf-8')
        at = src.index('_ss.store_human_verdict(rep)')
        block = src[at:src.index('reported.add(akey)', at)]
        self.assertIn("if not rep.get('repeat'):", block)
        self.assertLess(block.index("if not rep.get('repeat'):"), block.index('_pool.report_sync('))

    def test_own_fix_is_stored_with_what_was_on_screen_before_it(self):
        rep = self.sub.finalize_delay_session(self.record(offset=300.0), 1.0, 600, settled_s=400)
        self.assertTrue(self.sub.store_human_verdict(rep))
        stored = self.sub._store_verdict.call_args.args[1]
        self.assertEqual((stored['own_fix'], stored['offset_ms'], stored['base_offset_ms']), (1, 1300.0, 300.0))
        self.assertEqual((stored['human_delay_ms'], stored['made_at_ms']), (1000.0, [1000.0]))

    def test_a_refinement_on_another_link_keeps_the_delay_of_each_link(self):
        sa = self.sub.sync_align
        key = 'subtitlehash|' + CUT
        first = self.own_fix(offset=1000.0)                     # +1.0 on link A: Kodi keeps 1.0 for A
        self.sub._load_verdicts = Mock(return_value={key: first})
        rep = self.sub.finalize_delay_session(dict(self.record(offset=1000.0)), 0.5, 600, settled_s=400)
        self.assertTrue(self.sub.store_human_verdict(rep))      # +0.5 on link B, over the applied fix
        refined = self.sub._store_verdict.call_args.args[1]
        self.assertEqual((refined['offset_ms'], refined['made_at_ms']), (1500.0, [500.0, 1000.0]))
        self.kodi_delay('1.000 s')                              # link A again: the screen must show 1.5, not 2.5
        on_a = self.sub._own_fix_for_current_delay(refined)
        self.assertEqual((on_a['status'], on_a['offset_ms'], on_a['own_part']), (sa.STATUS_FIXABLE, 500.0, 1))
        self.assertNotIn('own_fix', on_a)                       # never stored or voted as the fix itself
        self.assertEqual(self.sub._fix_notice(on_a), 'הכתובית הוזזה לפי התיקון שלך (הוקדמה ב-0.5 שנ׳)')
        stored = dict(refined, v=self.sub._VERDICT_VERSION)           # as _store_verdict keeps it
        self.sub._load_verdicts = Mock(return_value={key: stored})    # a release-trusted row takes it too
        self.assertEqual(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT)['offset_ms'], 500.0)
        self.kodi_delay('0.500 s')                              # link B again: what was on screen before it
        on_b = self.sub._own_fix_for_current_delay(refined)
        self.assertEqual((on_b['offset_ms'], on_b['own_part']), (1000.0, 1))   # the viewer's first step
        # a release-trusted row replayed on link B: the file gets that first step (the reviewer: it got nothing,
        # so the screen showed only Kodi's 0.5 s)
        self.assertEqual(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT)['offset_ms'], 1000.0)
        self.kodi_delay('0.700 s')                              # a nudge made nowhere as a fix: on top
        self.assertIs(self.sub._own_fix_for_current_delay(refined), refined)
        # a few links at most, newest first; a delay already there is not repeated
        many = dict(refined, made_at_ms=[100.0, 200.0, 300.0, 400.0])
        self.sub._load_verdicts = Mock(return_value={key: many})
        self.sub.store_human_verdict(dict(rep, human_delay_ms=200.0))
        self.assertEqual(self.sub._store_verdict.call_args.args[1]['made_at_ms'], [200.0, 100.0, 300.0, 400.0])

    # ---- applying the viewer's own fix ---------------------------------------
    def test_own_fix_is_never_applied_on_top_of_the_delay_kodi_restored(self):
        sa = self.sub.sync_align
        own = self.own_fix(offset=1200.0)
        self.kodi_delay('0.000 s')                 # a new link: Kodi restored nothing
        self.assertIs(self.sub._own_fix_for_current_delay(own), own)
        self.kodi_delay('1.200 s')                 # same path: Kodi already shows the fix
        kept = self.sub._own_fix_for_current_delay(own)
        self.assertEqual((kept['status'], kept['offset_ms']), (sa.STATUS_CONFIRMED, 0.0))
        self.assertNotIn('own_fix', kept)
        # the viewer's delay was on top of an earlier proven fix: keep that one only
        kept = self.sub._own_fix_for_current_delay(self.own_fix(offset=3600.0, base=2400.0))
        self.assertEqual((kept['status'], kept['offset_ms']), (sa.STATUS_FIXABLE, 2400.0))
        # a nudge the viewer added on top of the applied fix (stopped before it settled): the fix
        # stays and Kodi's restored nudge adds to it, as on screen last time (QA Kodi, 10 Dec 2026)
        self.kodi_delay('0.700 s')
        self.assertIs(self.sub._own_fix_for_current_delay(own), own)
        self.kodi_delay('-1.200 s')
        self.assertIs(self.sub._own_fix_for_current_delay(own), own)
        self.kodi_delay('1.225 s')                 # Kodi's own finer step: still the same delay
        self.assertEqual(self.sub._own_fix_for_current_delay(own)['status'], sa.STATUS_CONFIRMED)
        # a fix without the delay it was made at: any restored delay is taken as part of it
        old = dict(own)
        old.pop('human_delay_ms')
        self.kodi_delay('0.700 s')
        self.assertEqual(self.sub._own_fix_for_current_delay(old)['offset_ms'], 500.0)
        self.kodi_delay('1.200 s')
        self.assertEqual(self.sub._own_fix_for_current_delay(old)['status'], sa.STATUS_CONFIRMED)
        # unknown delay, or a machine verdict: unchanged
        self.kodi_delay('')
        self.assertIs(self.sub._own_fix_for_current_delay(own), own)
        machine = dict(own, own_fix=0)
        self.kodi_delay('1.200 s')
        self.assertIs(self.sub._own_fix_for_current_delay(machine), machine)

    def test_cached_own_fix_delivery_follows_the_restored_delay(self):
        text = self.subtitle.read_text(encoding='utf-8')
        key = self.sub._cache_key(text, PLAYING, CUT)
        self.sub._load_verdicts = Mock(return_value={key: self.own_fix(offset=1200.0)})
        common = dict(enabled=Mock(return_value=True), playing_release=Mock(return_value=PLAYING),
                      _known_cut_signature=Mock(return_value=CUT))
        for label, applied in (('0.000 s', True), ('1.200 s', False)):
            self.kodi_delay(label)
            record = Mock()
            with patch.multiple(self.sub, **common), \
                    patch.object(self.sub, '_record_delivery', record), \
                    patch.object(self.sub, '_write_fixed', return_value='fixed.srt') as write:
                out, verdict = self.sub.process({}, str(self.subtitle), '')
            self.assertEqual(bool(verdict.get('applied')), applied, label)
            if applied:
                self.assertEqual(out, 'fixed.srt')
                self.assertEqual(record.call_args.args[4], 1200.0)
            else:
                write.assert_not_called()
                self.assertEqual(out, str(self.subtitle))
                self.assertEqual(record.call_args.args[3:5], (1.0, 0.0))

    def test_background_check_follows_the_restored_delay_too(self):
        sa = self.sub.sync_align
        text = self.subtitle.read_text(encoding='utf-8')
        key = self.sub._cache_key(text, PLAYING, CUT)
        self.sub._load_verdicts = Mock(return_value={key: self.own_fix(offset=1200.0)})
        bundle = {'cut_signature': CUT, 'cues': [], 'track_cues': []}
        for label, applied in (('0.000 s', True), ('1.200 s', False)):
            self.kodi_delay(label)
            with patch.object(self.sub, '_probe_reference_bundle', return_value=bundle),                     patch.object(self.sub, '_write_fixed', return_value='fixed.srt') as write:
                out, verdict = self.sub._deep_verify({}, str(self.subtitle), text, '', PLAYING, 'key')
            self.assertEqual(bool(verdict.get('applied')), applied, label)
            if not applied:
                write.assert_not_called()
                self.assertEqual(verdict['status'], sa.STATUS_CONFIRMED)

    # ---- other viewers' fixes ------------------------------------------------
    def test_one_viewers_small_fix_waits_for_a_second_viewer(self):
        sa = self.sub.sync_align
        key = 'subtitlehash|' + CUT

        def verdict(entry):
            with self.community(entry):
                return self.sub._community_verdict({}, key, PLAYING, cut_signature=CUT)
        self.assertIsNone(verdict({'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 1, 'h': 1, 'ts': NEW}))
        self.assertIsNone(verdict({'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 1, 'h': 3, 'ts': NEW}))  # replaced
        two = verdict({'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 2, 'h': 2, 'ts': NEW})
        self.assertEqual((two['status'], two['offset_ms'], two['human_votes']), (sa.STATUS_FIXABLE, -600.0, 2))
        big = verdict({'s': 1.0, 'o': -1500, 'st': 'FIXABLE', 'n': 1, 'h': 1, 'ts': NEW})
        self.assertEqual(big['offset_ms'], -1500.0)
        # a "viewer" record from before 1 Nov 2026 is a machine fix with an untouched-watch vote: the machine rules
        # apply (the fix stays, no viewer is credited, more than 6 s waits for the local check)
        for old in ({'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 2, 'h': 1, 'ts': OLD},
                    {'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 2, 'h': 1}):
            kept = verdict(old)
            self.assertEqual(kept['offset_ms'], -600.0, old)
            self.assertNotIn('human_votes', kept)
        self.assertIsNone(verdict({'s': 1.0, 'o': -7000, 'st': 'FIXABLE', 'n': 3, 'h': 2, 'ts': OLD}))
        self.assertEqual(verdict({'s': 1.0, 'o': 0, 'st': 'CONFIRMED', 'n': 2, 'h': 2, 'ts': OLD})['status'],
                         sa.STATUS_CONFIRMED)
        # machine records keep their old rule
        auto = verdict({'s': 1.0, 'o': -600, 'st': 'FIXABLE', 'n': 1, 'h': 0})
        self.assertEqual(auto['offset_ms'], -600.0)
        self.assertNotIn('human_votes', auto)
        self.assertIsNone(verdict({'s': 1.0, 'o': -7000, 'st': 'FIXABLE', 'n': 1, 'h': 0}))

    # ---- release-trusted rows ------------------------------------------------
    def test_trusted_row_takes_a_persons_fix_only_when_the_file_cannot_judge(self):
        key = 'subtitlehash|' + CUT
        own = self.own_fix(offset=1200.0)
        self.sub._load_verdicts = Mock(return_value={key: own})
        self.kodi_delay('0.000 s')
        self.assertEqual(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT)['offset_ms'], 1200.0)
        self.kodi_delay('1.200 s')
        self.assertIsNone(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT))
        # one step over what the file itself fixed: Kodi keeps the step, the file keeps the file's fix
        self.sub._load_verdicts = Mock(return_value={key: self.own_fix(offset=3600.0, base=2400.0)})
        under = self.sub._human_fix_for_trusted({}, key, PLAYING, CUT)
        self.assertEqual(under['offset_ms'], 2400.0)
        self.assertNotIn('own_part', under)
        self.sub._load_verdicts = Mock(return_value={})
        with self.community({'s': 1.0, 'o': -1500, 'st': 'FIXABLE', 'n': 1, 'h': 1, 'ts': NEW}):
            shared = self.sub._human_fix_for_trusted({}, key, PLAYING, CUT)
        self.assertTrue(shared['community'])
        with self.community({'s': 1.0, 'o': -1500, 'st': 'FIXABLE', 'n': 2, 'h': 1, 'ts': OLD}):  # untouched vote
            self.assertIsNone(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT))
        with self.community({'s': 1.0, 'o': -1500, 'st': 'FIXABLE', 'n': 1, 'h': 0}):
            self.assertIsNone(self.sub._human_fix_for_trusted({}, key, PLAYING, CUT))

    def test_trusted_file_check_applies_own_fix_without_file_timeline(self):
        text = self.subtitle.read_text(encoding='utf-8')
        key = self.sub._cache_key(text, PLAYING, CUT)
        self.sub._load_verdicts = Mock(return_value={key: self.own_fix(offset=1200.0)})
        self.kodi_delay('0.000 s')
        job = self._bound_job(key=key, path=str(self.subtitle), playing=PLAYING, info={}, file_only=True)
        swap = Mock(return_value=True)
        record = Mock()
        with patch.object(self.sub, '_wait_for_delivery_ack', return_value=True), \
                patch.object(self.sub, '_job_stream_is_current', return_value=True), \
                patch.object(self.sub, '_job_matches_current', return_value=True), \
                patch.object(self.sub, '_probe_reference_bundle',
                             return_value={'cut_signature': CUT, 'cues': [], 'track_cues': []}), \
                patch.object(self.sub, '_bundle_envelope', return_value=None), \
                patch.object(self.sub, '_write_fixed', return_value='fixed.srt'), \
                patch.object(self.sub, '_swap_if_current', swap), \
                patch.object(self.sub, '_record_delivery', record), \
                patch.object(self.sub, '_publish_selection_status', return_value=True):
            self.sub._run_file_only_job(job, {}, PLAYING, str(self.subtitle), self._selection_snapshot())
        swap.assert_called_once()
        self.assertEqual(record.call_args.args[4], 1200.0)
        # the harness stubs _announce: what it was given, and the words that gives
        announced = self.sub._announce.call_args
        self.assertTrue(announced.kwargs['fresh'])
        self.assertEqual(self.sub._fix_notice(announced.args[0]), 'הכתובית הוזזה לפי התיקון שלך (הוקדמה ב-1.2 שנ׳)')

    # ---- 0.3.122 wording -------------------------------------------------------
    def test_the_toast_says_whose_fix_moved_the_subtitle(self):
        notice = self.sub._fix_notice
        # words, not a sign: offset_ms > 0 moves every cue earlier (t' = t - offset)
        self.assertEqual(notice({'offset_ms': -1200.0, 'scale': 1.0}), 'הכתובית סונכרנה אוטומטית (אוחרה ב-1.2 שנ׳)')
        self.assertEqual(notice({'offset_ms': 1200.0, 'scale': 1.0, 'own_fix': 1}),
                         'הכתובית הוזזה לפי התיקון שלך (הוקדמה ב-1.2 שנ׳)')
        self.assertEqual(notice({'offset_ms': 800.0, 'scale': 1.0, 'human_votes': 2}),
                         'הכתובית סונכרנה לפי תיקון של צופים (הוקדמה ב-0.8 שנ׳)')
        self.assertEqual(notice({'offset_ms': 0.0, 'scale': 1.001, 'human_votes': 1}),
                         'הכתובית סונכרנה לפי תיקון של צופים')
        self.assertEqual(notice(None), 'הכתובית סונכרנה אוטומטית')
        # the real _announce (the harness stubs it): it speaks _fix_notice's words
        tree = ast.parse((ROOT / 'service.subtitles.kodipovilai/resources/lib/subsync.py').read_text(encoding='utf-8'))
        source = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_announce')
        ns = {'kodi_utils': Mock(), 'sync_align': self.sub.sync_align, '_fix_notice': notice,
              '_selection_matches': lambda selection: True}
        exec(compile(ast.Module([source], []), 'subsync._announce', 'exec'), ns)
        fix = {'status': self.sub.sync_align.STATUS_FIXABLE, 'applied': True, 'offset_ms': -2000.0, 'scale': 1.0}
        ns['_announce'](fix, fresh=True)
        ns['kodi_utils'].notify.assert_called_once_with('הכתובית סונכרנה אוטומטית (אוחרה ב-2.0 שנ׳)', time_ms=5000)
        ns['_announce'](dict(fix, own_fix=1), fresh=True, offset_hint=1500.0)
        ns['kodi_utils'].notify.assert_called_with('הכתובית הוזזה לפי התיקון שלך (הוקדמה ב-1.5 שנ׳)', time_ms=5000)
        ns['_announce'](dict(fix, applied=False), fresh=True)
        ns['_announce'](fix, fresh=False)
        self.assertEqual(ns['kodi_utils'].notify.call_count, 2)

    def test_trusted_row_the_audio_contradicts_is_published_as_a_conflict(self):
        text = self.subtitle.read_text(encoding='utf-8')
        key = self.sub._cache_key(text, PLAYING, CUT)
        self.sub._load_verdicts = Mock(return_value={})
        job = self._bound_job(key=key, path=str(self.subtitle), playing=PLAYING, info={}, file_only=True)
        publish = Mock(return_value=True)
        with patch.object(self.sub, '_job_matches_current', return_value=True), \
                patch.object(self.sub, '_probe_reference_bundle',
                             return_value={'cut_signature': CUT, 'cues': [], 'track_cues': []}), \
                patch.object(self.sub, '_bundle_envelope', return_value=object()), \
                patch.object(self.sub.sync_align, 'envelope_check', return_value={'status': 'conflict'}), \
                patch.object(self.sub, '_envelope_diag', return_value='audio'), \
                patch.object(self.sub, '_envelope_hypothesis_search', return_value=None), \
                patch.object(self.sub, '_human_fix_for_trusted', return_value=None), \
                patch.object(self.sub, '_record_delivery', Mock()), \
                patch.object(self.sub, '_publish_selection_status', publish):
            self.sub._run_file_only_job(job, {}, PLAYING, str(self.subtitle), self._selection_snapshot())
        self.assertEqual(publish.call_args.args[:2], ('unverified', 'conflict'))

    def test_a_fix_found_but_not_on_screen_is_an_unfinished_check(self):
        sa = self.sub.sync_align
        for status, source in ((sa.STATUS_FIXABLE, 'unapplied'), (sa.STATUS_UNKNOWN, 'local'),
                               (sa.STATUS_CONFIRMED, 'local')):
            key = 'subtitlehash|' + CUT
            job = self._bound_job(key=key, path=str(self.subtitle), playing=PLAYING, info={})
            publish = Mock(return_value=True)
            verdict = {'status': status, 'scale': 1.0, 'offset_ms': -900.0, 'cache_key': key}
            with patch.object(self.sub, '_job_stream_is_current', return_value=True), \
                    patch.object(self.sub, '_wait_for_delivery_ack', return_value=True), \
                    patch.object(self.sub, '_load_verdicts', return_value={}), \
                    patch.object(self.sub, '_deep_verify', return_value=(None, verdict)), \
                    patch.object(self.sub, '_job_matches_current', return_value=True), \
                    patch.object(self.sub, '_apply_verified_human_fallback', return_value=False), \
                    patch.object(self.sub, '_apply_proven_pool_fallback', return_value=False), \
                    patch.object(self.sub, '_record_delivery', Mock()), \
                    patch.object(self.sub, '_publish_selection_status', publish):
                self.sub.run_deep_job(job)
            state = 'confirmed' if status == sa.STATUS_CONFIRMED else 'unverified'
            self.assertEqual(publish.call_args.args[:2], (state, source), status)


class DelayWatcherFollowsThePick(unittest.TestCase):
    """0.3.122: the watcher keeps one session per pick. The pick's background check writes its delivery record
    again (the cut learned, a fix applied in place); starting over there forgot a delay the viewer had already
    changed, and only a change made while this subtitle is on counts."""
    setUp = Base.setUp
    _stream_hash = Base._stream_hash
    _selection_snapshot = Base._selection_snapshot
    _selection_matches = Base._selection_matches

    def rec(self, ts, key='subtitlehash|' + CUT, token='t1', offset=0.0):
        return {'key': key, 'ts': ts, 'playing': PLAYING, 'scale': 1.0, 'offset': offset, 'mode': 'global',
                'cut_signature': CUT, 'info': {'tmdb_id': '1'},
                'selection_token': token, 'selection_hash': 'link', 'stream_hash': 'stream'}

    def watch(self, active, session, record, delays):
        for delay in delays:
            active, session = self.sub.follow_delivery_record(active, session, record)
            session.sample(delay, True)
        return active, session

    def test_the_checks_rewrite_keeps_a_delay_changed_before_it(self):
        first = self.rec(1.0, key='subtitlehash|' + PLAYING.lower())        # cut not known yet
        active, session = self.watch(None, None, first, [0.0] * 3 + [1.2] * 3)
        again = self.rec(2.0)                                                 # the check: cut learned
        active, kept = self.watch(active, session, again, [1.2] * 30)
        self.assertIs(kept, session)
        self.assertIs(active, again)
        report = kept.report()
        self.assertIsNotNone(report)
        self.assertEqual(report['offset_ms'], 1200.0)
        self.assertEqual(report['cache_key'], again['key'])

    def test_a_fix_applied_after_the_change_must_be_watched_again(self):
        active, session = self.watch(None, None, self.rec(1.0), [0.0] * 3 + [1.2] * 20)
        moved = self.rec(2.0, offset=-900.0)                                  # the check moved the subtitle
        active, session = self.watch(active, session, moved, [1.2] * 10)
        self.assertEqual(session.settled_s(), 100)
        self.assertIsNone(session.report())
        active, session = self.watch(active, session, moved, [1.2] * 8)
        self.assertEqual(session.report()['offset_ms'], -900.0 + 1200.0)

    def test_a_new_pick_another_subtitle_or_no_record_starts_over(self):
        active, session = self.watch(None, None, self.rec(1.0), [0.0, 1.2])
        for other in (self.rec(2.0, token='t2'), self.rec(2.0, key='othersubtitle|' + CUT),
                      dict(self.rec(2.0), stream_hash='')):
            _a, fresh = self.sub.follow_delivery_record(active, session, other)
            self.assertIsNot(fresh, session)
            self.assertIsNone(fresh.changed_at)
        self.assertEqual(self.sub.follow_delivery_record(active, session, None), (None, None))
        self.assertEqual(self.sub.follow_delivery_record(active, session, active), (active, session))
        old = dict(active, selection_token='')                                # a record from before tokens
        self.assertIsNot(self.sub.follow_delivery_record(old, session, self.rec(2.0))[1], session)
        bare = {'selection_token': '', 'selection_hash': '', 'stream_hash': ''}
        self.assertIsNot(self.sub.follow_delivery_record(dict(active, **bare), session,
                                                         dict(self.rec(2.0), **bare))[1], session)


del Base     # unittest would otherwise collect (and run) the legacy suite from this module


if __name__ == '__main__':
    unittest.main()
