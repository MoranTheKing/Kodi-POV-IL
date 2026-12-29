# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# SubSync Phase S2 -- delivery-time verify & auto-retime orchestration.
#
# Called by translate.resolve() right before a Hebrew subtitle (engine human /
# community pool) is handed to Kodi. If the sub's release does NOT match the
# playing release, we try to verify/fix its timing against a timing ORACLE --
# a subtitle whose release DOES match the playing release, in ANY language
# (the aligner only reads timestamps). Verdicts are cached per
# (subtitle-content, playing-release) so each pair is computed once per
# device; S3 will share them globally via the pool /sync registry.
#
# Fail-open by design: ANY problem (no oracle, gate failed, import error)
# delivers the original file exactly as today. Never raises.

import os
import re
import json
import time
import base64
import hashlib
import math
import threading
import zlib

try:
    from resources.lib import kodi_utils
except Exception:
    kodi_utils = None

try:
    from resources.lib import release_match
except Exception:
    release_match = None

try:
    from resources.lib import sync_align
except Exception:
    sync_align = None

try:
    from resources.lib import sync_stairs
except Exception:
    sync_stairs = None

try:
    from resources.lib import double_part
except Exception:
    double_part = None

try:
    from resources.lib import other_episode
except Exception:
    other_episode = None


_VERDICT_FILE = ('special://profile/addon_data/service.subtitles.kodipovilai/'
                 'subsync_verdicts.json')
_MAX_VERDICTS = 400
# Bump to invalidate ALL previously stored verdicts after an engine change.
# v6: offset refinement (median of deltas) supersedes the coarse 500ms bin
# -- fixes stored at bin precision (field: +1500ms should have been ~+1000)
# recompute to the refined value.
# v5: probe cues are rebased to the playback timeline (first-cluster PTS
# origin) -- UNKNOWNs judged against un-rebased references (field: +313s
# "implausible offset" on a synced sub) deserve a recompute.
# v4: the probe now unions ALL embedded tracks + bitrate-aware windows --
# UNKNOWNs stored while it sampled one sparse track (9 cues on a BDRip in the
# field) deserve a recompute.
# v13: small-shift (<1.5s) acceptance now leans on OVERLAP (>=0.85) + magnitude
# rather than the coarse vote (source-oracle min_vote lowered 0.55->0.50). Field:
# four correct small offsets ran vote 54-64% / overlap 87-90% / tight 40-45% --
# the -677ms/54% one still failed the vote floor. Recompute.
# v12: the small-shift (<1.5s) tight floor now drops to ~0.35 when BOTH vote
# (>=0.60) and overlap (>=0.85) corroborate -- different-subber subs cap ~40%
# tight even at the correct offset (field: S01E02 -436ms/64%/87%/40% was right
# but rejected at 42%). Large spurious offsets stay strict. Recompute.
# v11: the tight floor for SMALL (<1.5s) shifts is relaxed to ~0.42 when the
# overlap corroborates (>=0.85). Real subs from a different subber segment lines
# differently, capping tight ~45% even at the correct offset (field: The Flash
# Pilot ~1s-early sub, 45% tight against every oracle) -- previously rejected.
# Recompute so those small real offsets now apply.
# v10: pick_oracle now prefers an ENGLISH oracle within the same tier (the
# Hebrew candidate is translated from English, so an English reference segments
# like it and aligns tightly; a Dutch oracle gave only 45% tight on the real
# -926ms offset). Verdicts that failed the gate against a foreign oracle must
# recompute so the English oracle can be chosen.
# v9: same-source oracle alignment is pinned to identity scale + a relaxed vote
# floor (cross-language segmentation depressed a real -926ms match to 61% vote,
# and a full scale search produced a +560s FPS-fit). Verdicts that FAILED the
# gate under v8 must recompute so a genuine small offset now reaches the tight
# gate and applies.
# v8: pick_oracle now accepts SAME-SOURCE-class oracles (a BluRay sub anchors a
# BluRay REMUX even with a different group/codec). Files that found NO oracle
# under v7 -- and were left unfixed or judged only against the noisy file probe
# (field: The Flash Pilot, ~1s early, no oracle) -- must recompute so the newly
# eligible oracle can supply the real offset.
# v7: the tight-agreement gate is now REQUIRED for every non-trivial shift and
# scaled by its magnitude (a multi-second jump needs ~0.85-0.9 agreement, not
# the old flat 0.65 that only ran for sparse refs). Field: a 31-cue file-probe
# union voted -20.3s at 68% tight and de-synced an already-good sub -- any
# FIXABLE stored under the looser gate must recompute so those spurious large
# shifts are dropped.
# v3: force recompute so UNKNOWNs stored before the adaptive second pass
# get their pass-2 chance. v2: the pre-dedupe voting could store a spurious
# FIXABLE (field case:
# offset=-350s) -- those cached verdicts must never be re-applied.
# v14: validate HTTP ranges and resume interrupted probes within their budgets.
# v15: local-consistency guard + conservatively validated piecewise maps.  Old
# global FIXABLE verdicts must recompute because a dominant region could have
# hidden a differently-cut second half.
# v16: bounded adaptive scale proposals recover continuous drift when irregular
# inserted/deleted cues defeat index quantiles. Every normal acceptance gate is
# still required, so older UNKNOWNs must recompute while older fixes are rechecked.
# v17: every proposed non-identity clock must remain locally continuous; soft
# multi-track probes cannot make sub-second editorial nudges, and a newer
# subtitle selection invalidates any older background hot-swap.
# v18: actual-media cut signatures scope local verdicts; embedded tracks are
# judged independently and sparse modern tracks are never unioned into a fake
# majority, preventing shifted language tracks from moving an exact one.
# v19: repeated short edit pads can be corrected only after five disjoint
# holdouts reproduce the map and a distinct full-span text/PGS timing family
# validates it. Old UNKNOWNs must recompute; exact-cut keys prevent reuse.
# v20: a remote file with no embedded subtitle timeline may prove that same map
# with two distinct provider-oracle timing families. Both must independently
# rebuild an agreeing map and pass >=4/5 held-out folds; translated timing
# clones never count as a second family.
# v21: provider rows that fail, return non-SRT data or repeat one timing family
# no longer exhaust the usable-evidence budget before a later independent row.
# Recompute v20 UNKNOWNs so subtitles already tried on the affected source get
# the corrected bounded search instead of inheriting the old refusal forever.
# v22: when the user's ordinary language set contains no independent provider
# family, perform one separately cached all-language timing search in the deep
# worker. v21 UNKNOWNs may therefore have new evidence and must be recomputed.
# v23: a physical-disc timing lane can be proven by the primary plus two other
# release groups with strong bidirectional/frozen-map checks. v22 UNKNOWNs may
# therefore have new evidence and must be recomputed.
# v24: exact/same-group oracles can prove a strictly gated generic piecewise
# map, and every v23 refusal is retried under that new evidence rule.
# v25: enrich POV season-pack names with the active episode metadata before
# ranking and proof. v24 decisions made against incomplete Sxx identities must
# be retried against the real SxxEyy cut.
# v26: the automatic first-play path can continue through a bounded set of
# already-discovered Hebrew alternatives after the first candidate cannot be
# verified.  Recompute old UNKNOWNs so they do not stop that tournament before
# a later candidate is tested against the exact playing cut.
# v27: autosub tries cached, already-discovered human alternatives before a
# slow foreign-oracle search. Retry earlier UNKNOWN decisions under that order.
# v28: speech-coverage corroboration lets a real multi-second shift between
# differently segmented subtitles pass (it was always refused by the onset
# "tight" bar) and vetoes weak sub-1.5s nudges; release names no longer read
# "WEB-DL"/"DTS-HD" as a group, and service/edition differences are no longer
# trusted. Locally stored "human" CONFIRMED records came from unadjusted
# watches, not from viewers. A cue-level region planner now proves the
# repeated act-break pads of disc remuxes that fixed windows missed, and
# region cuts skip non-dialogue lines instead of stacking them. Every
# older verdict must recompute. v29: a PGS/VobSub track is read as display
# events (appear AND clear) and its offset re-measured on caption starts, so
# PGS-only files decide where they used to abstain.
# v30: a file whose subtitles are all text (a streaming WEB-DL) proves a
# short-edit map with its own other-language tracks, the cue-level planner
# keeps sub-second act steps, and a track tagged 'en-US' is read as English.
# Every UNKNOWN stored for such a file must recompute.
# v31: the file's own tracks (or a subtitle of its release) are first read as a
# staircase (sync_stairs).  Copies of one episode differ by another length of
# black at every act break, so one subtitle is 0.1 s late in the first act and
# 2 s late in the last: no single shift, and too small for the older planners.
# Every older verdict must recompute.
# v32: where the lines of a file belong is asked of all its languages, and of
# two that differ the later one is taken: one English track in four begins 0.4
# to 0.8 s before the voice (33 files, by ear).  Beside English alone a
# subtitle that comes up to 0.6 s after it stays as it is.
_VERDICT_VERSION = 32
# Trusted tiers need no verification at delivery time (same release / same
# group+source are de-facto synced; S3+ may still cross-check them cheaply).
_STATUS_TRUSTED = 'TRUSTED'
_STATUS_NO_ORACLE = 'NO_ORACLE'
_STATUS_ALTERNATE_APPLIED = 'ALTERNATE_APPLIED'
# A community sync record with a shift larger than this is only APPLIED blindly
# when a human confirmed it. A large AUTO (machine-computed) offset can be a
# poisoned share (field: a spurious -20.3s file-probe verdict reached the
# registry before the local gate was tightened); rather than jump an
# already-good sub by many seconds on one unverified auto vote, we skip the
# record and let the locally-gated deep-verify decide. Small auto offsets stay
# on the fast pool path.
_COMMUNITY_AUTO_MAX_OFFSET_MS = 6000
# A viewer's manual delay reaches OTHER viewers of the same exact cut only once
# it is clearly a correction, not a matter of taste: one viewer is enough for a
# shift of at least a second; a smaller shift waits for a second report that
# agrees within the Worker's 0.5 s (its vote count n >= 2). The viewer's own fix
# always applies to that viewer at once.
_HUMAN_SOLO_MIN_MS = 1000
# A manual delay counts only after the viewer changed it during this subtitle
# and then kept watching this long, with subtitles on, since the last change.
HUMAN_SETTLE_S = 180
# A report this close to the fix this device already holds for the same
# subtitle and cut is the same viewer again (a resumed episode, or Kodi
# restoring the delay it saved for the file): never a second vote.
_HUMAN_REPEAT_MS = 500
# Viewer records written before 1 Nov 2026 are no viewer fixes.  Kodi's
# JSON-RPC never had the 'subtitledelay' property the old watcher asked for, so
# every read gave 0 and the watcher voted "watched without touching the delay"
# on whatever fix was applied (the last such write: 31 Oct, when the Worker's
# 0.3.50 floor stopped them).  They are judged as the machine records they are.
# Only 0.3.122 reads the delay (Player.SubtitleDelay), so a viewer record
# written since is a real fix (the reviewer, 10 Dec 2026: 1,654 FIXABLE ones
# in the 1 Dec pool backup, none written after 31 Oct 20:50 UTC).
_HUMAN_REAL_SINCE = 1793491200          # 2026-11-01 00:00 UTC
# The delays the viewer's own fix was made at, newest first (one per link the
# fix was made or refined on: Kodi saved that delay for that link).
_OWN_MADE_AT_KEEP = 4
# Same-source oracles (BluRay/DVD) are the SAME disc master -> framerate is
# identical, so their alignment is pinned to identity scale: a full scale search
# on a cross-language oracle finds spurious FPS fits (field: scale=0.999/+560s).
# Cross-language cue segmentation also depresses the coarse vote (field: a real
# -926ms offset scored only 61%), so the vote floor is relaxed for this path --
# the graduated tight gate (sync_align) stays the real correctness guard.
_ORACLE_SOURCE_SCALES = (1.0,)
# A majority (>50%) of cues must still agree on the offset, but not more: a
# different-subber sub segments its lines differently, so the correct small
# offset ran as low as 54% vote in the field (S01E04 -677ms) -- the real
# correctness guard is the graduated tight/overlap gate, not the coarse vote.
_ORACLE_SOURCE_MIN_VOTE = 0.50
# This rare rescue runs only after an ordinary oracle abstains and only in the
# background worker. Bound its extra downloads so one difficult cross-cut
# subtitle cannot turn into an open-ended provider crawl.
_ORACLE_PIECEWISE_MAX_DOWNLOADS = 6
# A provider row can disappear, be rate-limited, or yield an invalid archive.
# Such a miss is not timing evidence and must not consume one of the six
# evidence slots.  Keep a separate hard attempt ceiling so the background
# rescue remains bounded while still reaching later, independent languages.
_ORACLE_PIECEWISE_MAX_ATTEMPTS = 12


def _selection_snapshot():
    try:
        return kodi_utils.current_subtitle_selection() or {}
    except Exception:
        return {}


def _publish_selection_status(state, source='local', selection=None):
    """Update the current pick's tiny UI record; never performs network I/O."""
    try:
        if kodi_utils is not None:
            expected = selection or {}
            if not all(expected.get(k) for k in (
                    'token', 'link_hash', 'stream_hash')):
                return False
            return bool(kodi_utils.set_subtitle_sync_status(
                state, source=source,
                selection_token=expected.get('token') or '',
                link_hash=expected.get('link_hash') or '',
                stream_hash=expected.get('stream_hash') or ''))
    except Exception:
        return False
    return False


def _log(msg, level='INFO'):
    try:
        kodi_utils.log('subsync: ' + msg, level=level)
    except Exception:
        pass


def enabled():
    try:
        return (kodi_utils.get_setting('subsync_verify', 'true') or
                'true').strip().lower() != 'false'
    except Exception:
        return True


def playing_release(info):
    """The playing stream's release name (same priority order the picker's %
    uses), or '' when unknown/synthetic -- a synthesized player filename must
    never anchor verification."""
    try:
        candidates = (info.get('picked_release'), info.get('tagline'),
                      info.get('label'),
                      os.path.basename(info.get('filepath') or ''),
                      info.get('title'))
        ref = next((str(value).strip() for value in candidates
                    if value and not kodi_utils.release_conflicts_with_episode(
                        value, info.get('season'), info.get('episode'))), '')
        if not ref or release_match is None:
            return ''
        if release_match.is_synthetic(ref):
            return ''
        # POV can expose a season-pack release for the playing episode, e.g.
        # ``Show.S01.1080p...``.  Ranking/caching that incomplete identity made
        # every real S01E06 subtitle look unrelated and also prevented a
        # field-proven timing map from matching.  Kodi's player metadata is
        # already bound to the active item, so fill only the missing episode
        # part of an explicit, matching season token.  Never rewrite an
        # existing SxxEyy or a token naming a different season.
        try:
            episodic = (info.get('is_episode') is True
                        or str(info.get('is_episode') or '').strip().lower()
                        == 'true')
            media_type = str(info.get('media_type') or '').strip().lower()
            season = int(str(info.get('season') or '').strip())
            episode = int(str(info.get('episode') or '').strip())
            if (episodic and media_type != 'movie'
                    and season > 0 and episode > 0
                    and not re.search(r'(?i)(?<![a-z0-9])s\d{1,2}e\d{1,3}'
                                      r'(?![a-z0-9])', ref)):
                season_token = re.compile(
                    r'(?i)(?<![a-z0-9])s0*(\d{1,2})(?![a-z0-9])')
                match = season_token.search(ref)
                if match and int(match.group(1)) == season:
                    ref = (ref[:match.start()]
                           + 'S%02dE%02d' % (season, episode)
                           + ref[match.end():])
        except (TypeError, ValueError):
            pass
        return ref
    except Exception:
        return ''


# ---- verdict cache ----------------------------------------------------------

def _verdict_path():
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(_VERDICT_FILE)
    except Exception:
        return ''


def _cache_key(sub_text, playing, cut_signature=''):
    h = hashlib.sha1(sub_text.encode('utf-8', 'replace')).hexdigest()[:16]
    sig = (cut_signature or '').strip().lower()
    if re.fullmatch(r'cut1:[0-9a-f]{32}', sig):
        return h + '|' + sig
    rel = release_match.normalize(playing) if release_match else playing.lower()
    return h + '|' + rel


def _load_verdicts():
    path = _verdict_path()
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _is_usable(known):
    """A stored verdict that is delivered as it is: one of this version of the
    check, or the viewer's own fix -- a person's decision, which a better
    check does not take back."""
    return bool(known) and (known.get('v') == _VERDICT_VERSION
                            or bool(known.get('own_fix')))


# The job that checks and the watcher of the delay write from two threads.
_VERDICTS_LOCK = threading.RLock()


def _store_verdict(key, verdict):
    with _VERDICTS_LOCK:
        _store_verdict_now(key, verdict)


def _store_verdict_now(key, verdict):
    path = _verdict_path()
    if not path:
        return
    try:
        data = _load_verdicts()
        # Piecewise verdicts carry their validation certificate.  Dropping it
        # made apply_verdict correctly refuse a cached map on the next play.
        # Verdict dictionaries contain only small JSON-safe scalar/list data;
        # preserve that proof instead of reducing every record to a global
        # offset-shaped subset.
        entry = dict(verdict or {})
        entry.update({'ts': time.time(), 'v': _VERDICT_VERSION,
                      'status': verdict.get('status'),
                      'scale': verdict.get('scale', 1.0),
                      'offset_ms': verdict.get('offset_ms', 0.0),
                      'mode': verdict.get('mode', 'global'),
                      'segments': verdict.get('segments') or [],
                      'diag': verdict.get('diag', '')})
        data[key] = entry
        if len(data) > _MAX_VERDICTS:
            data = dict(sorted(data.items(),
                               key=lambda kv: kv[1].get('ts', 0),
                               reverse=True)[:_MAX_VERDICTS])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # (a name of its own: the picker writes too, from another script)
        tmp = '%s.%x.tmp' % (path, threading.get_ident())
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:
        _log('verdict store failed: %r' % e, level='WARNING')


# ---- oracle acquisition -----------------------------------------------------

def _decode_link(link):
    try:
        import urllib.parse
        return json.loads(urllib.parse.unquote(link))
    except Exception:
        return None


def _oracle_candidates(info, include_he=False, all_languages=False,
                       search_state=None):
    """Foreign-language engine candidates as [{'release', 'payload'}] -- the
    bridge's 24h result cache makes this cheap right after the picker/autosub
    built the list. Never raises.

    Hebrew is excluded by DEFAULT and that is not an oversight: this list's
    original job is to be a timing ORACLE for correcting Hebrew, so Hebrew is
    the thing being corrected and cannot also be the reference.

    `include_he=True` is for the one caller that wants the opposite -- re-timing
    an external HEBREW subtitle onto the embedded track's timeline, where
    Hebrew is the payload rather than the reference. Without the flag that
    caller silently gets zero candidates and falls through to English, which
    would deliver an ENGLISH subtitle to someone who asked for Hebrew.
    """
    out = []
    try:
        from resources.lib import subs_engine_bridge as bridge
        if not bridge.enabled():
            return out
        if (all_languages
                and hasattr(bridge, 'search_all_languages_for_timing')):
            rows = bridge.search_all_languages_for_timing(info)
            if rows is None:
                if isinstance(search_state, dict):
                    search_state['transient'] = True
                return out
        else:
            # Compatibility with an older bridge must remain background-only;
            # never reopen the manual provider dialog from SubSync's worker.
            rows = bridge.search(info, modal_progress=False)
        for c in rows:
            if (c.get('language') or '') == 'he' and not include_he:
                continue
            # The kind filter has to widen with the language filter: Hebrew
            # results are tagged 'human_he'/'mt_he', so leaving this at
            # ('other', None) would drop every Hebrew row again one line after
            # letting it through.
            _kind = c.get('_engine_kind')
            _ok_kinds = ((None, 'other', 'human_he', 'mt_he') if include_he
                         else (None, 'other'))
            if _kind not in _ok_kinds:
                continue
            pl = _decode_link(c.get('link') or '')
            if not pl or pl.get('type') != 'engine' or pl.get('embedded'):
                continue
            rel = (pl.get('filename') or '').strip()
            if rel:
                # Keep the language so the picker can prefer an oracle that
                # SEGMENTS like the Hebrew candidate (which is almost always
                # translated from English). A same-release oracle in a different
                # language splits lines differently -> its cue onsets drift from
                # the Hebrew's, tanking the tight agreement (field: a Dutch
                # ROVERS oracle gave only 45% tight on a real -926ms offset).
                out.append({'release': rel, 'payload': pl,
                            'language': (c.get('language') or '').strip().lower()})
    except Exception as e:
        _log('oracle candidate scan failed: %r' % e, level='WARNING')
    return out


def _merge_oracle_candidates(*groups):
    """Stable de-duplication for ordinary plus all-language oracle rows."""
    out = []
    seen = set()
    for group in groups:
        for candidate in group or []:
            try:
                key = (
                    (candidate.get('release') or '').strip().lower(),
                    (candidate.get('language') or '').strip().lower(),
                    json.dumps(candidate.get('payload') or {}, sort_keys=True,
                               ensure_ascii=False, default=str),
                )
            except Exception:
                continue
            if key in seen:
                continue
            seen.add(key)
            out.append(candidate)
    return out


def _download_oracle(payload):
    try:
        from resources.lib import subs_engine_bridge as bridge
        path = bridge.download(payload)
        if path and os.path.isfile(path):
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        _log('oracle download failed: %r' % e, level='WARNING')
    return ''


# ---- file probe (S4): the playing file's own embedded track as reference ----

_PROBE_CACHE_FILE = ('special://profile/addon_data/'
                     'service.subtitles.kodipovilai/subsync_probe_cache.json')
_MAX_PROBE_ENTRIES = 60
# Bump when the probe's cue semantics change; older entries re-probe.
# v2: cues are rebased to the playback timeline (first-cluster origin) and
# union all non-forced tracks -- v1 entries may carry an un-rebased origin.
# v3: remote Matroska uses the debrid-safe per-subtitle Cues index reader
# (head + Cues + origin, a handful of ranged reads) instead of being skipped.
# v4: the remote reader unions every non-forced subtitle track, including
# bitmap tracks, matching the local-file probe and covering PGS-only releases.
# v5: cache entries are scoped to the hashed playback transport/content rather
# than a release label and preserve every track separately plus a cut signature.
# v6: local ISO BMFF/QuickTime timed-text indexes are now probeable.
# v7: opaque remote MP4/MOV streams use the same bounded Range source; old
# negative entries must not suppress the new index probe after upgrade.
_PROBE_CACHE_VERSION = 7
_NEGATIVE_PROBE_TTL_S = 6 * 60 * 60


def _probe_enabled():
    try:
        return (kodi_utils.get_setting('subsync_probe', 'true') or
                'true').strip().lower() != 'false'
    except Exception:
        return True


def _playing_url(info):
    """Return a local playing file suitable for automatic probing.

    Never open extra HTTP media connections alongside Kodi playback: range
    probes can exhaust a host's request/connection allowance and interrupt
    the player itself. Cached references are consulted before this gate.
    Subtitle-provider oracle downloads do not use this media path.
    """
    url = _media_url(info)
    clean = (url or '').split('|')[0].strip()
    low = clean.lower()
    if not low:
        return ''
    if low.endswith(('.m3u8', '.mpd', '.f4m')) or 'manifest' in low:
        # A playlist is not the media bytes. Hashing its text as a cut ID
        # would scope corrections to the manifest rather than the video.
        return ''
    if low.startswith(('http://', 'https://')):
        _log('remote media probing skipped to protect playback')
        return ''
    if os.path.isfile(clean):
        return clean
    return ''


def _remote_playing_url(info):
    """Direct HTTP(S) Matroska URL, stripped of Kodi's `|Header=...` suffix.

    HLS/DASH manifests are not byte-addressable media files and never enter the
    cue-index probe.  This is intentionally separate from _playing_url(), whose
    contract remains local-only for the heavier mkv_probe/audio paths.
    """
    url = _media_url(info)
    clean = (url or '').split('|')[0]
    low = clean.lower()
    if (low.startswith(('http://', 'https://'))
            and '.m3u8' not in low and '.mpd' not in low
            and '.f4m' not in low and 'manifest' not in low):
        return clean
    return ''


def _current_stream_url():
    """The stream Kodi is playing now, without Kodi's header suffix."""
    return _current_stream_transport().split('|')[0].strip()


def _current_stream_transport():
    """Exact Kodi transport, including its content-selecting header suffix."""
    try:
        import xbmc
        return (xbmc.Player().getPlayingFile() or '').strip()
    except Exception:
        return ''


def _media_url(info):
    """Media URL for this operation, pinned by a queued job when available.

    A service job may outlive the film that created it.  Using Kodi's current
    URL in that case would compare the old subtitle with the next film and could
    poison both local and community timing memory.  Queued jobs inject their
    captured URL through the private key below; foreground calls still use the
    live player and then the metadata fallback.
    """
    try:
        pinned = (info.get('_subsync_stream_url') or '').strip()
    except Exception:
        pinned = ''
    if pinned:
        return pinned
    current = _current_stream_transport()
    if current:
        return current
    try:
        return (info.get('filepath') or '').strip()
    except Exception:
        return ''


def _transport_cache_key(info):
    """Opaque session/file key for the probe cache; never stores a URL token."""
    try:
        value = _media_url(info)
        if not value:
            return ''
        raw = value.strip()
        clean = raw.split('|')[0].strip()
        # Local paths can be reused after replacement.  Size+mtime keep their
        # transport entry separate until the content signature is recomputed.
        is_local = os.path.isfile(clean)
        if is_local:
            st = os.stat(clean)
            clean = '%s|%d|%d' % (
                os.path.abspath(clean), int(st.st_size),
                int(getattr(st, 'st_mtime_ns', int(st.st_mtime * 1e9))))
        identity = clean if is_local else raw
        digest = hashlib.sha256(
            identity.encode('utf-8', 'replace')).hexdigest()
        return 'media:' + digest[:32]
    except Exception:
        return ''


def _local_cut_signature(info):
    """Cheap three-sample content identity for a local playing file."""
    path = _playing_url(info)
    if not path:
        return ''
    try:
        from resources.lib import embedded_extract
        return embedded_extract.media_cut_signature(
            path, allow_http=False,
            log=lambda m: _log('cut-id: ' + m)) or ''
    except Exception as e:
        _log('local cut-id failed: %r' % e, level='DEBUG')
        return ''


def _remote_probe_ready(max_wait_s=8.0, expected_url=''):
    """Wait in the background until playback is stable enough for tiny reads."""
    try:
        import xbmc
        player = xbmc.Player()
        deadline = time.monotonic() + max(0.0, float(max_wait_s))
        while time.monotonic() < deadline:
            if not player.isPlayingVideo():
                return False
            if expected_url and _current_stream_url() != expected_url:
                return False
            try:
                played = float(player.getTime() or 0.0)
            except Exception:
                played = 0.0
            busy = (xbmc.getCondVisibility('Player.Caching')
                    or xbmc.getCondVisibility('Player.Paused'))
            if played >= 6.0 and not busy:
                return True
            xbmc.sleep(400)
        return False
    except Exception:
        return False


def _starts_to_cues(starts):
    points = sorted({int(x) for x in (starts or []) if int(x) >= 0})
    cues = []
    for i, start in enumerate(points):
        nxt = points[i + 1] if i + 1 < len(points) else start + 3000
        cues.append({'start': start,
                     'end': start + max(600, min(3000, nxt - start - 100))})
    return cues


def _remote_reference_bundle(url):
    """Per-track video reference + cut id via bounded container-index reads.

    This deliberately does not extract subtitle text or scan media clusters.
    The underlying reader reuses one keep-alive connection, paces requests,
    validates byte ranges and trips on provider pressure.  Failure is a silent
    miss; the selected subtitle remains untouched.
    """
    ready_started = time.monotonic()
    if not url or not _remote_probe_ready(expected_url=url):
        _log('remote-cues: playback not ready after %.2fs'
             % (time.monotonic() - ready_started))
        return {'probe_error': True}
    started = time.monotonic()
    _log('remote-cues: playback ready in %.2fs'
         % (started - ready_started))

    def abort():
        if time.monotonic() - started > 35.0:
            return True
        try:
            import xbmc
            return (not xbmc.Player().isPlayingVideo()
                    or _current_stream_url() != url)
        except Exception:
            return False

    try:
        from resources.lib import embedded_extract
        reader = getattr(embedded_extract, 'cue_reference_profile', None)
        if reader is not None:
            raw = reader(url, allow_http=True, abort_cb=abort,
                         log=lambda m: _log('remote-cues: ' + m)) or {}
        else:  # older in-memory module after a quick update
            starts = embedded_extract.cue_reference_times(
                url, allow_http=True, abort_cb=abort,
                log=lambda m: _log('remote-cues: ' + m))
            raw = {'starts': starts or [], 'track_starts': [],
                   'legacy_single_track': True}
    except Exception as e:
        _log('remote cue-index probe failed after %.2fs: %r'
             % (time.monotonic() - started, e), level='WARNING')
        return {'probe_error': True}
    _log('remote-cues: index read in %.2fs (%d request(s), %d byte(s))'
         % (time.monotonic() - started, int(raw.get('requests') or 0),
            int(raw.get('bytes') or 0)))
    cues = _starts_to_cues(raw.get('starts') or [])
    profiles = []
    for item in raw.get('track_starts') or []:
        tc = _starts_to_cues(item.get('starts') or [])
        if tc:
            profiles.append({'track': item.get('track') or {}, 'cues': tc})
    if cues:
        _log('remote-cues: %d union cues / %d independent track(s) ready'
             % (len(cues), len(profiles)))
    return {'cues': cues, 'track_cues': profiles,
            'tracks': raw.get('tracks') or [],
            'cut_signature': raw.get('cut_signature') or '',
            'envelope': raw.get('envelope'),
            'bytes': raw.get('bytes') or 0,
            'requests': raw.get('requests') or 0,
            'legacy_single_track': bool(raw.get('legacy_single_track')),
            'track': {'source': 'matroska-cues-index'}}


def _remote_cue_reference(url):
    """Compatibility wrapper returning the legacy union cue list."""
    bundle = _remote_reference_bundle(url)
    cues = bundle.get('cues') or []
    return cues if len(cues) >= MIN_REMOTE_CUES else None


MIN_REMOTE_CUES = 8


def _probe_cache_path():
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(_PROBE_CACHE_FILE)
    except Exception:
        return ''


_AUDIO_PROMPT = (
    'This is a short audio clip from a TV episode or movie. Identify every '
    'segment of human SPEECH (dialogue in any language, including dubbed '
    'speech). Return ONLY a JSON array, no other text, of objects with start '
    'and end in SECONDS relative to the beginning of THIS clip, e.g. '
    '[{"s": 1.24, "e": 3.41}, {"s": 5.03, "e": 7.75}]. TIMING PRECISION IS '
    'CRITICAL: "s" must be the exact moment the first word begins (two '
    'decimal places). Split segments at pauses longer than 0.7 seconds. '
    'Ignore music, effects and silence.')
# Second-pass sample positions (between the first pass points) used when a
# promising-but-unconfirmed peak needs more reference cues.
_AUDIO_PASS2_POSITIONS = (0.36, 0.62)
# Audio-VAD boundaries are softer than subtitle cues -> relaxed vote/overlap,
# BUT hard discipline everywhere else: identity scale only (a sparse VAD
# reference cannot support scale estimation -- every extra scale candidate
# multiplies the spurious-peak chance) and a narrow offset window. The field
# incident: 10 sparse cues x 15 scales x +/-10min window "found" a bogus
# offset=-350s that shifted the subs out of sight.
_AUDIO_MIN_VOTE = 0.55
_AUDIO_MIN_OVERLAP = 0.65
_AUDIO_SCALES = (1.0,)
_AUDIO_MAX_OFFSET_MS = 180000
# A container-probe reference with fewer than this many cues is treated as
# sparse (identity scale only) -- high-bitrate 2160p files can't be sampled
# densely within the byte budget.
_SPARSE_PROBE_CUES = 40


def _audio_probe_reference(info, playing, second_pass=False):
    """LAST-RESORT reference (S5): speech intervals from the playing file's
    own AUDIO, timestamped by Gemini (user's existing key). Only reached when
    there is no matching sub in any DB AND no embedded subtitle track. AAC
    audio only (Gemini accepts it as-is after ADTS wrap; AC3/DTS cannot be
    sent or decoded on device). Cached per exact local transport, never by
    release name. None when unavailable.
    second_pass=True samples ADDITIONAL positions and MERGES with the cached
    cues (used once when a promising peak failed the tight check for lack of
    reference points); it marks the cache so it never repeats."""
    try:
        if (kodi_utils.get_setting('subsync_audio', 'true') or
                'true').strip().lower() == 'false':
            return None
        api_key = (kodi_utils.get_setting('api_key', '') or '').strip()
        if not api_key:
            return None
        # A cache hit must obey the same local-only contract as extraction.
        # A release-keyed entry could belong to a different cut, or be reused
        # by a remote stream carrying the same release label.
        url = _playing_url(info)
        if not url:
            return None
        transport_key = _transport_cache_key(info)
        if not transport_key:
            return None
        rel_key = 'audio2:' + transport_key
        cpath = _probe_cache_path()
        prior = []
        if cpath:
            ent = _read_probe_entry(rel_key)
            if ent is not None and ent.get('pv') != _PROBE_CACHE_VERSION:
                ent = None   # older engine (un-rebased origin) -- redo
            if ent is not None:
                # Sorted on the way in too: entries cached before the sort
                # below would otherwise keep failing the in-order preflight.
                prior = sorted(ent.get('cues') or [], key=lambda c: c['start'])
                if not second_pass:
                    _log('audio: cache %s for %r'
                         % ('hit (%d cues)' % len(prior) if prior
                            else 'negative', rel_key))
                    return prior or None
                if ent.get('pass2'):
                    return prior or None   # already extended once -- done
        try:
            from resources.lib import mkv_probe
            from resources.lib import gemini
        except Exception:
            return None
        segs = mkv_probe.audio_segments(
            url,
            positions=(_AUDIO_PASS2_POSITIONS if second_pass
                       else (0.22, 0.50, 0.78)),
            log=lambda m: _log('audio: ' + m))
        cues = []
        whole_seconds = [0, 0]
        api_failed = False
        if segs:
            model = (kodi_utils.get_setting('model', '') or
                     'gemini-3.5-flash-lite')
            for seg in segs[:3]:
                try:
                    txt = gemini.generate_media(
                        api_key, model, _AUDIO_PROMPT, seg['data'],
                        'audio/aac', timeout=60)
                except Exception as e:
                    # Quota/key/network failure is TRANSIENT: stop burning
                    # further calls now, and do NOT cache a negative below --
                    # tomorrow's refreshed quota should get a fresh chance.
                    _log('audio: gemini failed: %r' % e, level='WARNING')
                    api_failed = True
                    break
                m = re.search(r'\[.*\]', txt or '', re.DOTALL)
                if not m:
                    continue
                try:
                    items = json.loads(m.group(0))
                except Exception:
                    continue
                for it in items or []:
                    try:
                        s = float(it.get('s')) * 1000.0 + seg['start_ms']
                        e = float(it.get('e')) * 1000.0 + seg['start_ms']
                        if e > s:
                            cues.append({'start': int(s), 'end': int(e)})
                            whole_seconds[0] += float(it.get('s')).is_integer()
                            whole_seconds[1] += 1
                    except Exception:
                        continue
            # The model lists speech in its own order; the aligner's preflight
            # refuses a reference with one start out of order, and the cache
            # would repeat that refusal for this file every time (NG
            # subtitle-alignment 9.5: model-written references come with order
            # defects). Sort, and drop exact duplicate starts.
            _seen_starts = set()
            cues = [c for c in sorted(cues, key=lambda c: c['start'])
                    if not (c['start'] in _seen_starts or _seen_starts.add(c['start']))]
            # NG measured whole-second times from general Flash models; a reply
            # that is mostly whole seconds can rarely pass the tight check.
            _log('audio: %d speech cues from %d segment(s), %d of %d starts on a '
                 'whole second' % (len(cues), len(segs), whole_seconds[0], whole_seconds[1]))
        if api_failed and not cues:
            return None   # transient -- no negative cache, retry next time
        if second_pass:
            # MERGE with the first-pass cues (dedupe by start time).
            seen = set(c['start'] for c in prior)
            merged = list(prior)
            for c in cues:
                if c['start'] not in seen:
                    seen.add(c['start'])
                    merged.append(c)
            merged.sort(key=lambda c: c['start'])
            cues = merged
        if cpath:
            entry = {'ts': time.time(), 'cues': cues,
                     'pv': _PROBE_CACHE_VERSION}
            if second_pass:
                entry['pass2'] = True
            _write_probe_cache(rel_key, entry)
        return cues or None
    except Exception as e:
        _log('audio reference failed: %r' % e, level='WARNING')
        return None


# One small file per media profile in subsync_probe/. The old single
# subsync_probe_cache.json grew to 11 MB (60 multi-track profiles), and it was
# read whole about six times at the start of every episode. json.load parses
# in C without ever releasing the interpreter lock -- 0.1-0.15 s each on a PC,
# seconds on an Android box -- and while it runs no other script can start
# (the "בחירת כתוביות" button waited behind it). Now each lookup reads only
# its own entry; the old file is split once and removed.
_PROBE_DIR_NAME = 'subsync_probe'
_PROBE_MIGRATE_LOCK = threading.Lock()
_PROBE_MIGRATED = [False]


def _probe_entries_dir():
    path = _probe_cache_path()
    return os.path.join(os.path.dirname(path), _PROBE_DIR_NAME) if path else ''


def _probe_entry_path(cache_key):
    folder = _probe_entries_dir()
    if not folder or not cache_key:
        return ''
    name = hashlib.sha1(cache_key.encode('utf-8')).hexdigest()[:32]
    return os.path.join(folder, name + '.json')


def _store_probe_entry(cache_key, bundle):
    fpath = _probe_entry_path(cache_key)
    if not fpath:
        return False
    os.makedirs(os.path.dirname(fpath), exist_ok=True)
    tmp = '%s.%d.tmp' % (fpath, threading.get_ident())
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'key': cache_key, 'entry': bundle}, f)
        # Windows refuses while a reader has the file open; never leave the
        # temporary copy behind (prune only looks at *.json).
        os.replace(tmp, fpath)
    except Exception:
        try:
            os.remove(tmp)
        except Exception:
            pass
        raise
    try:
        # Pruning keeps the newest by file time; a migrated entry keeps its age.
        stamp = float(bundle.get('ts') or 0)
        if stamp > 0:
            os.utime(fpath, (stamp, stamp))
    except Exception:
        pass
    return True


def _prune_probe_entries():
    folder = _probe_entries_dir()
    try:
        paths = [os.path.join(folder, n) for n in os.listdir(folder)
                 if n.endswith('.json')]
    except Exception:
        return
    if len(paths) <= _MAX_PROBE_ENTRIES:
        return

    def age(p):
        try:
            return os.path.getmtime(p)
        except Exception:
            return 0.0

    for old in sorted(paths, key=age, reverse=True)[_MAX_PROBE_ENTRIES:]:
        try:
            os.remove(old)
        except Exception:
            pass


def _migrate_probe_cache():
    """Split the legacy single-file cache into per-entry files, once."""
    if _PROBE_MIGRATED[0]:
        return
    path = _probe_cache_path()
    if not path or not os.path.isfile(path):
        return
    with _PROBE_MIGRATE_LOCK:
        if _PROBE_MIGRATED[0] or not os.path.isfile(path):
            return
        # Once per interpreter, even if the old file cannot be removed: a
        # failed remove must not turn every lookup into a full parse again.
        _PROBE_MIGRATED[0] = True
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f) or {}
        except Exception:
            data = {}
        moved = 0
        for key, ent in (data.items() if isinstance(data, dict) else ()):
            if (isinstance(ent, dict) and key
                    and not os.path.isfile(_probe_entry_path(key))):
                try:
                    moved += bool(_store_probe_entry(key, ent))
                except Exception:
                    pass
        try:
            os.remove(path)
        except Exception:
            pass
        _prune_probe_entries()
        _log('probe cache: split %d entr%s into %s/'
             % (moved, 'y' if moved == 1 else 'ies', _PROBE_DIR_NAME))


def _read_probe_entry(cache_key):
    """One cached media profile (dict) or None."""
    if not cache_key:
        return None
    _migrate_probe_cache()
    fpath = _probe_entry_path(cache_key)
    if not fpath or not os.path.isfile(fpath):
        return None
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            doc = json.load(f)
    except Exception:
        return None
    if not isinstance(doc, dict) or doc.get('key') != cache_key:
        return None
    ent = doc.get('entry')
    return ent if isinstance(ent, dict) else None


def _write_probe_cache(cache_key, bundle):
    """Atomically store one media profile in the bounded probe cache."""
    if not cache_key or not isinstance(bundle, dict):
        return False
    _migrate_probe_cache()
    try:
        if not _store_probe_entry(cache_key, bundle):
            return False
        _prune_probe_entries()
        return True
    except Exception as e:
        _log('probe cache store failed: %r' % e, level='WARNING')
        return False


def _known_cut_signature(info, playing=''):
    """Known exact-media id without any network request.

    Local files are sampled directly (192 KiB total).  A remote id is returned
    only after this exact hashed stream URL was already probed during the
    current/previous delivery; a same release name can never borrow it.
    """
    local = _local_cut_signature(info)
    if local:
        return local
    cache_key = _transport_cache_key(info)
    if not cache_key:
        return ''
    ent = _read_probe_entry(cache_key)
    if not isinstance(ent, dict) or ent.get('pv') != _PROBE_CACHE_VERSION:
        return ''
    sig = (ent.get('cut_signature') or '').strip().lower()
    return sig if re.fullmatch(r'cut1:[0-9a-f]{32}', sig) else ''


def _learn_cut_signature(info):
    """Learn a remote media id with only three 64 KiB content samples.

    This is for a subtitle already trusted by release name: there is no reason
    to parse Matroska Cues or inspect timing merely to namespace a future manual
    correction.  It runs in the service process, after playback is stable, and
    aborts if Kodi changes streams or the provider applies pressure.
    """
    known = _known_cut_signature(info)
    if known:
        return known
    if not _probe_enabled():
        return ''
    url = _remote_playing_url(info)
    if not url or not _remote_probe_ready(expected_url=url):
        return ''
    started = time.monotonic()

    def abort():
        if time.monotonic() - started > 15.0:
            return True
        try:
            import xbmc
            return (not xbmc.Player().isPlayingVideo()
                    or _current_stream_url() != url)
        except Exception:
            return True

    try:
        from resources.lib import embedded_extract
        sig = embedded_extract.media_cut_signature(
            url, allow_http=True, abort_cb=abort,
            log=lambda m: _log('cut-id: ' + m)) or ''
    except Exception as e:
        _log('remote cut-id failed: %r' % e, level='DEBUG')
        return ''
    sig = sig.strip().lower()
    if not re.fullmatch(r'cut1:[0-9a-f]{32}', sig):
        return ''
    cache_key = _transport_cache_key(info)
    old = _read_probe_entry(cache_key) if cache_key else None
    if not isinstance(old, dict) or old.get('pv') != _PROBE_CACHE_VERSION:
        old = {}
    bundle = dict(old)
    bundle.update({'ts': time.time(), 'pv': _PROBE_CACHE_VERSION,
                   'cut_signature': sig})
    bundle.setdefault('cues', [])
    bundle.setdefault('track_cues', [])
    bundle.setdefault('tracks', [])
    bundle.setdefault('timing_attempted', False)
    _write_probe_cache(cache_key, bundle)
    return sig


def _pack_envelope(envelope):
    """JSON-safe compressed MP4 audio envelope for the probe cache."""
    try:
        values = (envelope or {}).get('values') or []
        if not values:
            return None
        raw = bytes((int(value) + 128) & 0xFF for value in values)
        return {'step_ms': int(envelope.get('step_ms') or 0),
                'z': base64.b64encode(zlib.compress(raw, 6)).decode('ascii'),
                'frames': int(envelope.get('frames') or 0),
                'distinct': int(envelope.get('distinct') or 0)}
    except Exception:
        return None


def _bundle_envelope(bundle):
    """The playing file's audio envelope (values unpacked), or None."""
    packed = (bundle or {}).get('envelope')
    if not isinstance(packed, dict):
        return None
    if isinstance(packed.get('values'), list):
        return packed
    try:
        raw = zlib.decompress(base64.b64decode(packed.get('z') or ''))
        return {'step_ms': int(packed.get('step_ms') or 0),
                'values': [byte - 128 for byte in bytearray(raw)]}
    except Exception:
        return None


def _envelope_diag(check):
    check = check or {}
    return ('audio envelope %s (trusted %d/%d, polarity %+d, plateaus %s%s)'
            % (check.get('status', 'unknown'), int(check.get('trusted') or 0),
               int(check.get('windows') or 0), int(check.get('polarity') or 0),
               ', '.join('%+dms x%d' % (int(o), c)
                         for o, c in check.get('plateaus') or []) or '-',
               ('; ' + check['reason']) if check.get('reason') else ''))


_PROBE_LOCK = threading.RLock()
_PREFETCH_KEYS = set()


def _probe_reference_bundle(info, playing):
    # Autosub may begin this same exact-file read while its first subtitle is
    # downloading.  The service worker must reuse that result, never send a
    # second set of Range requests to the playback provider.
    with _PROBE_LOCK:
        return _probe_reference_bundle_unlocked(info, playing)


def _probe_reference_bundle_unlocked(info, playing):
    """Actual playing-file reference, with independent track timelines.

    The disk cache is keyed by an opaque transport identity, never merely the
    release label.  Its content signature then scopes timing verdicts and human
    corrections to the exact media bytes.
    """
    if not _probe_enabled():
        return {}
    cache_key = _transport_cache_key(info)
    cpath = _probe_cache_path()
    ent = _read_probe_entry(cache_key) if cache_key else None
    if ent is not None and ent.get('pv') != _PROBE_CACHE_VERSION:
        ent = None
    if ent:
        has_ref = isinstance(ent.get('cues'), list) and bool(ent.get('cues'))
        has_sig = bool(ent.get('cut_signature'))
        if has_ref:
            _log('probe: media cache hit (%d cues, %d track(s), cut=%s)'
                 % (len(ent.get('cues') or []),
                    len(ent.get('track_cues') or []),
                    'yes' if has_sig else 'no'))
            return ent
    if (ent is not None and not ent.get('cues')
            and ent.get('timing_attempted', True)
            and ent.get('envelope_attempted')):
        # No timeline may mean "no embedded subtitles" or transient provider
        # pressure.  Keep the useful cut id, but retry the timing read after the
        # normal negative TTL instead of letting signature success freeze a cue
        # miss forever.
        if time.time() - float(ent.get('ts') or 0) < _NEGATIVE_PROBE_TTL_S:
            return ent if (ent.get('cut_signature')
                           or ent.get('envelope')) else {}

    local_url = _playing_url(info)
    if local_url:
        try:
            with open(local_url, 'rb') as media_file:
                header = media_file.read(12)
            if header[4:8] in (b'ftyp', b'moov', b'wide',
                               b'mdat', b'free', b'skip'):
                from resources.lib import mp4_probe
                res = mp4_probe.subtitle_reference(
                    local_url, log=lambda m: _log('probe: ' + m)) or {}
                if not res.get('track_cues'):
                    # Only a file without timed text needs the audio envelope;
                    # re-reading a local index costs nothing.
                    try:
                        res['envelope'] = mp4_probe.audio_envelope_source(
                            None, None,
                            index_data=mp4_probe._read_movie_index(local_url),
                            log=lambda m: _log('probe: ' + m))
                    except Exception:
                        pass
            else:
                res = {}
                if local_url.lower().endswith('.webm'):
                    # WebM commonly has an exact subtitle Cues index. Read it
                    # before the older sparse byte-window fallback.
                    from resources.lib import embedded_extract
                    raw = embedded_extract.cue_reference_profile(
                        local_url, allow_http=False,
                        log=lambda m: _log('probe: ' + m)) or {}
                    cues = _starts_to_cues(raw.get('starts') or [])
                    if len(cues) >= MIN_REMOTE_CUES:
                        track_cues = [
                            {'track': item.get('track') or {},
                             'cues': _starts_to_cues(item.get('starts') or [])}
                            for item in raw.get('track_starts') or []]
                        res = {'cues': cues, 'track_cues': track_cues,
                               'tracks': raw.get('tracks') or [],
                               'cut_signature': raw.get('cut_signature') or '',
                               'bytes': raw.get('bytes') or 0}
                if not res:
                    from resources.lib import mkv_probe
                    res = mkv_probe.subtitle_reference(
                        local_url, log=lambda m: _log('probe: ' + m)) or {}
        except Exception:
            res = {}
        res['cut_signature'] = (res.get('cut_signature') or
                                _local_cut_signature(info))
    else:
        remote_url = _remote_playing_url(info)
        if not remote_url:
            _log('probe: no probeable playing url')
            return {}
        res = _remote_reference_bundle(remote_url)

    bundle = {
        'ts': time.time(), 'pv': _PROBE_CACHE_VERSION,
        'cues': res.get('cues') or [],
        'track_cues': res.get('track_cues') or [],
        'tracks': res.get('tracks') or [],
        'track': res.get('track') or {},
        'cut_signature': (res.get('cut_signature') or
                          ((ent or {}).get('cut_signature') or '')),
        'bytes': int(res.get('bytes') or 0),
        'legacy_single_track': bool(res.get('legacy_single_track')),
        'timing_attempted': not bool(res.get('probe_error')),
        'envelope': _pack_envelope(res.get('envelope')),
        'envelope_attempted': True,
    }
    # A blocked/not-ready Range read is not evidence that the media has no
    # subtitle track.  In particular, an early prefetch must never poison the
    # negative cache and prevent the ordinary deep worker from retrying.
    if cpath and cache_key and not res.get('probe_error'):
        _write_probe_cache(cache_key, bundle)
    return bundle


def prefetch_autosub_reference(info, candidates):
    """Overlap one safe media read with an uncertain human candidate download.

    This is deliberately narrower than generic on-play prefetch: exact/group
    matches and a single Hebrew choice already have a fast foreground path.
    No provider subtitle search, audio read or Gemini call is started here.
    The deep worker shares _PROBE_LOCK and the same cache entry.
    """
    registered_key = ''
    try:
        if (not _probe_enabled()
                or (kodi_utils.get_setting('subsync_autorank', 'true') or
                    'true').strip().lower() == 'false'):
            return False
        playing = playing_release(info)
        if not playing or _cached_reference_bundle(info):
            return False
        humans = []
        for candidate in candidates or []:
            if (candidate.get('language') or '').strip().lower() not in (
                    'he', 'heb', 'hebrew'):
                continue
            payload = _decode_link(candidate.get('link') or '') or {}
            if _is_human_hebrew_candidate(payload):
                humans.append((candidate, payload))
            if len(humans) >= 2:
                break
        if len(humans) < 2:
            return False
        first, payload = humans[0]
        release = (payload.get('filename') or payload.get('release') or
                   first.get('filename') or '').strip()
        _pct, tier, _diag = release_match.score(playing, release)
        if tier in release_match.AUTO_OK_TIERS:
            return False
        local_url = _playing_url(info)
        remote_url = '' if local_url else _remote_playing_url(info)
        if not (local_url or remote_url):
            return False
        key = _transport_cache_key(info)
        if not key:
            return False
        with _PROBE_LOCK:
            if key in _PREFETCH_KEYS or _cached_reference_bundle(info):
                return False
            _PREFETCH_KEYS.add(key)
            registered_key = key
        frozen = dict(info)

        def work():
            started = time.monotonic()
            try:
                # Waiting for playback stability must not poison the negative
                # cache.  The ordinary deep worker can still retry later.
                if remote_url and not _remote_probe_ready(
                        max_wait_s=18.0, expected_url=remote_url):
                    _log('autosub reference prefetch: playback not ready '
                         'after %.2fs' % (time.monotonic() - started))
                    return
                if remote_url and _current_stream_url() != remote_url:
                    return
                bundle = _probe_reference_bundle(frozen, playing)
                _log('autosub reference prefetch: %.2fs, %d cue(s)'
                     % (time.monotonic() - started,
                        len(bundle.get('cues') or [])))
            except Exception as e:
                _log('autosub reference prefetch failed: %r' % e,
                     level='DEBUG')
            finally:
                with _PROBE_LOCK:
                    _PREFETCH_KEYS.discard(key)

        threading.Thread(target=work, daemon=True,
                         name='MoranSubs-ReferencePrefetch').start()
        return True
    except Exception as e:
        if registered_key:
            with _PROBE_LOCK:
                _PREFETCH_KEYS.discard(registered_key)
        _log('autosub reference prefetch skipped: %r' % e, level='DEBUG')
        return False


def _probe_reference_cues(info, playing):
    """Compatibility wrapper returning the all-track union cue list."""
    return _probe_reference_bundle(info, playing).get('cues') or None


def _cached_reference_bundle(info):
    """Return a proven media-scoped reference without I/O beyond one JSON read."""
    cache_key = _transport_cache_key(info)
    if not cache_key:
        return {}
    ent = _read_probe_entry(cache_key)
    if (not isinstance(ent, dict)
            or ent.get('pv') != _PROBE_CACHE_VERSION
            or not ent.get('cues')):
        return {}
    return ent


def _ready_candidate_text(info, candidate):
    """Canonical subtitle text already on disk; never starts a download."""
    try:
        payload = _decode_link(candidate.get('link') or '') or {}
        kind = payload.get('type')
        path = ''
        if kind == 'passthrough':
            path = payload.get('path') or ''
        elif kind == 'engine' and not payload.get('embedded'):
            from resources.lib import subs_engine_bridge as bridge
            path = bridge.cached_source(payload) or ''
        elif kind == 'pool':
            from resources.lib import translate
            body, _sid = translate._pool_source_text(
                info, payload.get('hash'), cache_only=True)
            return body or '', payload
        if path and os.path.isfile(path):
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read(), payload
    except Exception:
        pass
    return '', {}


def _is_human_hebrew_candidate(payload):
    kind = payload.get('type')
    if kind == 'passthrough':
        return True
    if kind == 'pool':
        return (payload.get('pool_kind') or 'ai') == 'ktuvit'
    if kind == 'engine' and not payload.get('embedded'):
        lang = payload.get('language') or ''
        return (isinstance(lang, str) and 'Hebrew' in lang
                and 'MachineTranslated' not in lang)
    return False


def _names_other_episode(name, info):
    try:
        # 0.3.120: a subtitle made for a file of two or three episodes
        # ("S01E01-E02") is timed to that whole file. It is this episode's
        # while that very file plays (double_part), and another episode's for
        # a later episode of it played from any other file.
        held = double_part.span(name, (info or {}).get('season')) if double_part else None
        if held:
            episode = int(str((info or {}).get('episode') or '').strip())
            if held[0] <= episode <= held[1]:
                if double_part.fits(name, double_part.playing(info or {})):
                    return False
                if held[0] != episode:
                    return True
    except Exception:
        pass
    try:
        return bool(kodi_utils.release_conflicts_with_episode(
            name, (info or {}).get('season'), (info or {}).get('episode')))
    except Exception:
        return False


def _from_beside(payload):
    """A subtitle of the episode beside the one in the file's name, which the
    file itself has proven to be its own (other_episode)."""
    return bool(other_episode is not None and other_episode.number(payload))


def diverse_human_alternatives(candidates, limit=6, info=None):
    """Keep first-play alternates from distinct release timing families.

    The provider search has already finished.  We only inspect row metadata;
    no subtitle download or additional provider query occurs here.  Preserve
    the top row, take the earliest representative of each other release family,
    then fill spare slots in original order.  An unparseable name is not proof
    that two rows share a timeline, so it gets its own family.
    """
    if limit <= 0:
        return []
    rows = []
    seen_links = set()
    for candidate in candidates or []:
        if not isinstance(candidate, dict):
            continue
        language = candidate.get('language')
        if not isinstance(language, str) or language.strip().lower() not in (
                'he', 'heb', 'hebrew'):
            continue
        link = candidate.get('link') or ''
        if not isinstance(link, str) or not link or link in seen_links:
            continue
        payload = _decode_link(link) or {}
        if (not isinstance(payload, dict)
                or not _is_human_hebrew_candidate(payload)
                or payload.get('embedded')):
            continue
        release_fields = (payload.get('filename'), payload.get('release'),
                          candidate.get('filename'))
        if any(value is not None and not isinstance(value, str)
               for value in release_fields):
            continue
        seen_links.add(link)
        release = next((value.strip() for value in release_fields
            if isinstance(value, str) and value.strip()), '')
        if (info is not None and not _from_beside(payload)
                and _names_other_episode(release, info)):
            continue
        try:
            parsed = release_match.parse(release)
        except Exception:
            parsed = {}
        family = ((parsed.get('source') or '').lower(),
                  (parsed.get('group') or '').lower(),
                  (parsed.get('edition') or '').lower(),
                  bool(parsed.get('proper')))
        if not any(family):
            family = ('unknown', release.lower(), link, False)
        rows.append((link, family))
    if not rows:
        return []
    chosen = [rows[0][0]]
    seen_families = {rows[0][1]}
    for link, family in rows[1:]:
        if family not in seen_families:
            chosen.append(link)
            seen_families.add(family)
        if len(chosen) >= limit:
            return chosen
    chosen_set = set(chosen)
    for link, _family in rows[1:]:
        if link not in chosen_set:
            chosen.append(link)
            chosen_set.add(link)
        if len(chosen) >= limit:
            break
    return chosen


def rank_ready_candidates(info, candidates, max_candidates=4, cached_only=False):
    """Conservatively promote a stronger human Hebrew autosub candidate.

    cached_only (the manual chooser): use only timing verdicts already stored
    for the playing file and never run a new comparison -- one comparison
    against a ~1500-cue profile took 7.7 s on a Shield, and the chooser waited
    16 s for two of them before it opened (field log, Oct 2026).

    This is used only by autosub.  It never fetches candidates, never changes
    the manual picker and never moves an AI/non-human row.  On first play it may
    swap human slots for a clear release-name winner.  With an exact cached
    playing-file profile it may instead promote a CONFIRMED human candidate.
    Any doubt preserves the existing order.
    """
    try:
        if (kodi_utils.get_setting('subsync_autorank', 'true') or
                'true').strip().lower() == 'false':
            return candidates
        playing = playing_release(info)
        if not playing:
            return candidates
        rows = list(candidates or [])
        # First remote play has no media cue profile yet. Provider order alone
        # can then put a malformed/weak HDTV name ahead of a substantially
        # closer human release. Re-rank human rows only when release_match has
        # a clear >=4-point winner (or a stronger trusted tier); manual picker
        # order and AI placement remain untouched.
        meta = []
        tier_rank = {
            release_match.TIER_EXACT: 4,
            release_match.TIER_GROUP: 3,
            release_match.TIER_SOURCE: 2,
        }
        try:
            double = double_part.playing(info) if double_part else None
        except Exception:
            double = None
        for index, candidate in enumerate(rows):
            listed_lang = (candidate.get('language') or '').strip().lower()
            payload = _decode_link(candidate.get('link') or '') or {}
            if (listed_lang not in ('he', 'heb', 'hebrew')
                    or not _is_human_hebrew_candidate(payload)):
                continue
            rel = (payload.get('filename') or payload.get('release') or
                   candidate.get('filename') or '').strip()
            try:
                pct, tier, _diag = release_match.score(playing, rel)
            except Exception:
                pct, tier = 0, ''
            rank = tier_rank.get(tier, 0)
            if double and double_part.fits(rel, double):
                # 0.3.120: made for the very file of two episodes that plays
                # (S01E01-E02): timed to the whole file, unlike any single
                # episode's subtitle, whatever its release score.
                rank = 5
            if _from_beside(payload):
                rank = 6        # proven against this file (other_episode)
            elif _names_other_episode(rel, info):
                # A row explicitly naming another episode ("...2014.201...",
                # "S02E01") is never a first choice, whatever its score.
                rank = -1
            meta.append({'index': index, 'pct': int(pct or 0),
                         'tier': tier, 'rank': rank, 'release': rel})
        if len(meta) >= 2:
            first = meta[0]
            best = max(meta, key=lambda item: (
                item['rank'], item['pct'], -item['index']))
            clear_win = (best['rank'] > first['rank'] or
                         (best['rank'] == first['rank']
                          and best['pct'] >= first['pct'] + 4))
            if clear_win and best['index'] != first['index']:
                picked = rows[best['index']]
                # Swap only human slots.  In particular, an interleaved AI row
                # must retain the exact same index and relative placement.
                rows[first['index']], rows[best['index']] = (
                    rows[best['index']], rows[first['index']])
                _log('autosub release-rank: promoted human candidate %r '
                     '(%d%% vs %d%%)' % (
                         best['release'] or picked.get('filename') or '?',
                         best['pct'], first['pct']))

        bundle = _cached_reference_bundle(info)
        if not bundle:
            return rows
        human_indexes = []
        checked = []
        cut_signature = (bundle.get('cut_signature') or '').strip().lower()
        stored = _load_verdicts() if cached_only else {}
        for index, candidate in enumerate(rows):
            text, payload = _ready_candidate_text(info, candidate)
            listed_lang = (candidate.get('language') or '').strip().lower()
            if (listed_lang not in ('he', 'heb', 'hebrew')
                    or not _is_human_hebrew_candidate(payload)):
                continue
            human_indexes.append(index)
            if text and len(checked) < max(1, int(max_candidates)):
                if cached_only:
                    known = stored.get(_cache_key(text, playing, cut_signature))
                    if not _is_usable(known):
                        continue
                    verdict, label, count = dict(known), 'cached', 0
                else:
                    verdict, label, count = _verify_file_bundle(bundle, text, playing)
                verdict = verdict or {}
                status = verdict.get('status')
                # This comparison uses the cached cue profile of the exact
                # playing object.  Keep the proof under that cut identity so a
                # later click can apply a proven correction immediately instead
                # of repeating the same analysis in the service worker.
                if (status in (sync_align.STATUS_CONFIRMED,
                               sync_align.STATUS_FIXABLE)
                        and re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature)):
                    if not cached_only:   # read from that key already
                        exact_key = _cache_key(text, playing, cut_signature)
                        _store_beside(exact_key, dict(
                            _held_notes(exact_key, verdict), **verdict))
                    candidate['_subsync_state'] = (
                        'confirmed' if status == sync_align.STATUS_CONFIRMED
                        else 'fixable')
                    candidate['_subsync_label'] = (
                        'תזמון אומת לקובץ זה' if
                        status == sync_align.STATUS_CONFIRMED else
                        'יסונכרן אוטומטית')
                checked.append({'index': index, 'candidate': candidate,
                                'payload': payload, 'verdict': verdict or {},
                                'label': label, 'count': count})
        if not checked or not human_indexes:
            return rows
        accepted = [x for x in checked
                    if x['verdict'].get('status') in (
                        sync_align.STATUS_CONFIRMED,
                        sync_align.STATUS_FIXABLE)]
        if not accepted:
            return rows
        chosen = max(accepted, key=lambda x: (
            1 if x['verdict'].get('status')
            == sync_align.STATUS_CONFIRMED else 0,
            float(x['verdict'].get('after_score') or 0.0),
            float(x['verdict'].get('overlap') or 0.0),
            float(x['verdict'].get('vote') or 0.0), x['count']))
        first_index = human_indexes[0]
        if chosen['index'] == first_index:
            return rows
        first_checked = next((x for x in checked
                              if x['index'] == first_index), None)
        if first_checked is None:
            # A real cut-scoped confirmation beats a release-name guess even
            # when the guessed first file has not yet been downloaded. Without
            # that exact proof, keep the old protection for trusted names.
            first_payload = _decode_link(rows[first_index].get('link') or '') or {}
            first_release = (first_payload.get('filename') or
                             rows[first_index].get('filename') or '')
            _pct, tier, _diag = release_match.score(playing, first_release)
            exact_confirmed = (
                chosen['verdict'].get('status') == sync_align.STATUS_CONFIRMED
                and re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature))
            if tier in release_match.AUTO_OK_TIERS and not exact_confirmed:
                return rows
        else:
            first_status = first_checked['verdict'].get('status')
            chosen_status = chosen['verdict'].get('status')
            if first_status == sync_align.STATUS_CONFIRMED:
                return rows
            if (first_status == sync_align.STATUS_FIXABLE
                    and chosen_status != sync_align.STATUS_CONFIRMED):
                return rows
        picked = rows[chosen['index']]
        # Preserve every non-human slot, including an interleaved AI fallback.
        rows[first_index], rows[chosen['index']] = (
            rows[chosen['index']], rows[first_index])
        _log('autosub timing-rank: promoted cached human candidate %r (%s, '
             '%d cues)' % (picked.get('filename') or '?', chosen['label'],
                           chosen['count']))
        return rows
    except Exception as e:
        _log('autosub timing-rank skipped: %r' % e, level='DEBUG')
        return candidates


def rank_picker_candidates(info, candidates, max_candidates=4, cached_only=False):
    """Put the strongest ready Hebrew choices first in the manual picker.

    Provider search order is not timing evidence.  Reuse the exact same
    conservative release and cached-media proof used by autosub, while keeping
    an already-applied row at the top so reopening the chooser never hides what
    is currently on screen.  This performs no provider or media request: on a
    first visit it uses release metadata; after the bounded media profile has
    been learned it can check a few subtitle files that are already cached.
    """
    try:
        rows = list(candidates or [])
        current = [row for row in rows if
                   (row.get('filename') or '').startswith('» נוכחית')]
        if not current:
            return rank_ready_candidates(
                info, rows, max_candidates=max_candidates,
                cached_only=cached_only)
        pinned = current[0]
        rest = [row for row in rows if row is not pinned]
        return [pinned] + rank_ready_candidates(
            info, rest, max_candidates=max_candidates,
            cached_only=cached_only)
    except Exception as e:
        _log('picker timing-rank skipped: %r' % e, level='DEBUG')
        return candidates


def proven_pool_ai_fallback(info, candidates):
    """Find a release-proven community AI row without fetching anything.

    Human Hebrew remains autosub's first choice.  This only remembers a pool
    alternative that may be used later if deep verification definitively fails
    to align that human subtitle.  It does not reorder the manual picker or make
    a provider/pool request.
    """
    try:
        if release_match is None:
            return ''
        playing = playing_release(info)
        if not playing:
            return ''
        for candidate in candidates or []:
            if (candidate.get('language') or '').strip().lower() not in (
                    'he', 'heb', 'hebrew'):
                continue
            link = candidate.get('link') or ''
            payload = _decode_link(link) or {}
            if payload.get('type') != 'pool':
                continue
            if (payload.get('pool_kind') or 'ai') == 'ktuvit':
                continue
            rel = (payload.get('release') or '').strip()
            if not rel:
                continue
            _pct, tier, _diag = release_match.score(playing, rel)
            if tier in release_match.AUTO_OK_TIERS:
                return link
    except Exception as e:
        _log('autosub AI fallback discovery skipped: %r' % e, level='DEBUG')
    return ''


# ---- main entry -------------------------------------------------------------

def process(info, path, delivered_release, selection=None, fallback_link='',
            fallback_links=None):
    """Verify (and when confidently possible, FIX) the timing of the Hebrew
    sub at `path` against the playing release. Returns (final_path, verdict)
    where verdict is a dict with at least {'status'} plus 'applied': True when
    a retimed copy was written and returned, or (path, None) when SubSync did
    not run (disabled / no anchor / unreadable file). Fail-open, never raises."""
    try:
        # The caller snapshots the selected candidate when resolve() starts.
        # A download/AI translation may finish much later; by then another
        # subtitle may be current. Never cancel, label, learn from or queue the
        # old result against that newer selection.
        selection = (_selection_snapshot()
                     if selection is None else selection)
        if not _selection_matches(selection):
            _log('delivery skipped: selection no longer owns player')
            return path, None
        if sync_align is None or release_match is None or not enabled():
            _log('delivery skipped: verifier unavailable or disabled')
            return path, None
        if not path or not os.path.isfile(path):
            return path, None
        if (info or {}).get('_subsync_proven'):
            # The tournament proved this row and corrects it by itself. It got
            # a corrected copy from here when the same row had been proven on
            # an earlier play, and moved it a second time (0.3.137).
            return path, None
        playing = playing_release(info)
        if not playing and not (_playing_url(info)
                                or _remote_playing_url(info)):
            _log('delivery unverified: playing release unavailable')
            kodi_utils.stage_subtitle_delivery(
                path, selection=selection,
                status='unverified', source='no-release')
            return path, None
        if not playing:
            # No trustworthy release name (e.g. "Episode.Title.mp4"): nothing
            # can anchor a provider oracle or a shared record, but the playing
            # file's own subtitle timeline needs no name at all.
            _log('playing release unavailable; file evidence only')

        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except Exception:
            return path, None
        if not text.strip():
            return path, None
        cut_signature = _known_cut_signature(info, playing)
        key = _cache_key(text, playing, cut_signature)

        # Trusted tier -> synced by release identity; nothing to do (still
        # recorded so a manual-delay fix on it feeds the community registry).
        rel = (delivered_release or '').strip()
        if rel:
            _pct, tier, _ = release_match.score(playing, rel)
            if tier in release_match.AUTO_OK_TIERS:
                _log('delivery trusted by release tier: %s (%r for %r)'
                     % (tier, rel, playing))
                _record_delivery(info, playing, key, 1.0, 0.0,
                                 cut_signature=cut_signature,
                                 selection=selection)
                # A release label is a claim, not proof: Hebrew uploads are
                # routinely tagged with a release they were never timed to.
                # When the playing file carries its own subtitle timeline, the
                # service checks the trusted row against THAT (file evidence
                # only -- no provider oracle, audio or alternate rows) and
                # corrects it only on a proven >=1s shift. The same job learns
                # the content id a later manual delay needs. Stage first: the
                # job must only ever observe an already-staged delivery.
                kodi_utils.stage_subtitle_delivery(
                    path, selection=selection,
                    status='confirmed', source='release')
                if _playing_url(info) or _remote_playing_url(info):
                    marked = _mark_pending(key, selection=selection)
                    if (marked and not _enqueue_deep(
                            info, path, rel, playing, key,
                            file_only=True, selection=selection,
                            fallback_links=fallback_links)):
                        _log('file-check job queue unavailable', level='DEBUG')
                return path, {'status': _STATUS_TRUSTED, 'tier': tier}

        cached = _load_verdicts().get(key)
        if not _is_usable(cached):
            cached = None   # stored by an older engine -- recompute
        cached = _remembered(key, cached)
        if cached:
            status = cached.get('status')
            if status == sync_align.STATUS_FIXABLE:
                try:
                    fixed = sync_align.apply_verdict(text, cached)
                except Exception as e:
                    _log('cached FIXABLE failed structural recheck: %r' % e,
                         level='WARNING')
                    fixed = ''
                fixed, moved, plain = _for_held_delay(path, fixed, cached)
                out = _write_fixed(path, fixed)
                if out:
                    _remember_held(selection, moved, plain, key)
                    # Quiet on repeat plays: the fix was announced ONCE when it
                    # was first computed; from then on it just works silently.
                    _log('cached FIXABLE applied: ' + cached.get('diag', ''))
                    if cached.get('mode', 'global') == 'global':
                        _record_delivery(info, playing, key,
                                         cached.get('scale', 1.0),
                                         _screen_offset(cached, moved),
                                         cut_signature=cut_signature,
                                         selection=selection, under_ms=moved)
                    else:
                        # A scalar manual-delay record cannot describe a
                        # subtitle corrected by several timeline regions.
                        # Remove the original zero/global record immediately,
                        # before the delay watcher can learn or share it.
                        _record_piecewise(info, playing, key,
                                          cut_signature=cut_signature,
                                          selection=selection, under_ms=moved)
                    kodi_utils.stage_subtitle_sync_fix(
                        out, selection=selection, source='cache')
                    return out, {'status': status, 'applied': True,
                                 'offset_ms': cached.get('offset_ms', 0.0),
                                 'scale': cached.get('scale', 1.0),
                                 'mode': cached.get('mode', 'global'),
                                 'segments': cached.get('segments') or [],
                                 'diag': cached.get('diag', ''), 'cached': True}
            if status in (sync_align.STATUS_CONFIRMED,
                          sync_align.STATUS_UNKNOWN):
                held, moved, plain = _for_held_delay(path, text, cached)
                out = _write_fixed(path, held) if moved else ''
                path, moved = (out, moved) if out else (path, 0.0)
                _remember_held(selection, moved, plain, key)
                _record_delivery(info, playing, key, 1.0, -moved,
                                 cut_signature=cut_signature,
                                 selection=selection, under_ms=moved)
                kodi_utils.stage_subtitle_delivery(
                    path, selection=selection,
                    status=('confirmed'
                            if status == sync_align.STATUS_CONFIRMED
                            else 'unverified'),
                    source='cache')
                if (status == sync_align.STATUS_UNKNOWN
                        and (fallback_link or fallback_links
                             or _nobody_looked_beside(info, playing,
                                                      cut_signature))
                        and _mark_pending(key, selection=selection)):
                    _enqueue_deep(
                        info, path, rel, playing, key, selection=selection,
                        fallback_link=fallback_link,
                        fallback_links=fallback_links)
                return path, {'status': status, 'cached': True,
                              'diag': cached.get('diag', '')}

        # COMMUNITY registry (S3): a verdict some other device (or a human
        # delay-fix) already established for this exact (subtitle, release)
        # pair -- served inside the pool /lookup the picker already made, so
        # this is a dict lookup, not a request. First hit on THIS device gets
        # the one gentle toast; it's stored locally so repeats are silent.
        # A remote first play has no exact cut id yet.  Do not apply the old
        # release-only community record blindly; the background verifier will
        # fingerprint the actual file and consult/store the scoped namespace.
        cv = (None if ((_remote_playing_url(info) and not cut_signature)
                       or not playing) else
              _community_verdict(info, key, playing,
                                 cut_signature=cut_signature))
        # A community record is a shortcut, never stronger evidence than the
        # playing file. When this exact transport already has a cached
        # subtitle timeline, let the background worker judge against it first
        # (it consults the community record only if the file cannot decide).
        # A CONFIRMED record never skips that check: older clients reported
        # any unadjusted 15-minute watch as a human confirmation.
        if cv is not None and (
                cv.get('status') == sync_align.STATUS_CONFIRMED
                or _cached_reference_bundle(info).get('cues')):
            _log('community record deferred to file verification (%s)'
                 % cv.get('status'))
            cv = None
        if cv is not None:
            status = cv.get('status')
            if status == sync_align.STATUS_FIXABLE:
                cv = _note_held_delay(cv)
                try:
                    fixed = sync_align.apply_verdict(text, cv)
                except Exception:
                    fixed = ''
                fixed, moved, plain = _for_held_delay(path, fixed, cv)
                out = _write_fixed(path, fixed)
                if out:
                    _remember_held(selection, moved, plain, key)
                    _store_verdict(key, cv)
                    _log('community FIXABLE applied: ' + cv.get('diag', ''))
                    verdict = dict(cv, applied=True, community=True)
                    if cv.get('mode', 'global') == 'global':
                        _record_delivery(info, playing, key,
                                         cv.get('scale', 1.0),
                                         _screen_offset(cv, moved),
                                         cut_signature=cut_signature,
                                         selection=selection, under_ms=moved)
                    else:
                        _record_piecewise(info, playing, key,
                                          cut_signature=cut_signature,
                                          selection=selection, under_ms=moved)
                    kodi_utils.stage_subtitle_sync_fix(
                        out, selection=selection, source='community',
                        notice=_fix_notice(verdict))
                    return out, verdict
            elif status == sync_align.STATUS_CONFIRMED:
                _store_verdict(key, cv)
                _log('community CONFIRMED: ' + cv.get('diag', ''))
                _record_delivery(info, playing, key, 1.0, 0.0,
                                 cut_signature=cut_signature,
                                 selection=selection)
                kodi_utils.stage_subtitle_delivery(
                    path, selection=selection,
                    status='confirmed', source='community')
                return path, dict(cv, community=True)

        # DEEP verification needed (oracle download / file probe / audio) --
        # NEVER inline: it can take 10-30s and used to hold the autosub
        # "searching subtitles" overlay up (and the picker spinner) the whole
        # time. Hand the job to the long-lived service (same disk-queue
        # pattern as the he_warm drainer), deliver the ORIGINAL file now, and
        # let the worker swap in a fixed copy when (and only when) it proves
        # one -- self-healing delivery, per the plan's latency budget.
        marked = _mark_pending(key, selection=selection)
        delivery_staged = bool(
            marked and kodi_utils.stage_subtitle_delivery(
                path, selection=selection))
        # Publish before the job file becomes visible to the service. A fast
        # worker can only replace "checking" with its result, never have this
        # foreground path overwrite a verdict that has already completed.
        if delivery_staged:
            _publish_selection_status(
                'checking', 'local', selection=selection)
        _record_delivery(info, playing, key, 1.0, 0.0,
                         cut_signature=cut_signature, selection=selection)
        if (delivery_staged and _enqueue_deep(
                info, path, rel, playing, key, selection=selection,
                fallback_link=fallback_link,
                fallback_links=fallback_links)):
            return path, {'status': 'PENDING'}
        # Remove only this selection's half-created coordination records. A
        # newer pick has another token and cannot be disturbed here.
        try:
            kodi_utils.clear_subtitle_delivery(path, selection=selection)
        except Exception:
            pass
        _clear_job_pending({
            'key': key,
            'selection_token': selection.get('token') or '',
            'selection_hash': selection.get('link_hash') or '',
            'stream_hash': selection.get('stream_hash') or '',
        })
        # Queue unwritable (rare): keep playback responsive and the chosen
        # subtitle untouched.  Deep verification can include provider and media
        # reads; doing it synchronously here would bring the old 10-30s picker
        # freeze back precisely when the background service is unavailable.
        kodi_utils.stage_subtitle_delivery(
            path, selection=selection,
            status='unverified', source='queue')
        _log('deep verify deferred: service queue unavailable', level='WARNING')
        return path, {'status': 'DEFERRED'}
    except Exception as e:
        _log('process failed (fail-open): %r' % e, level='WARNING')
        return path, None


def _sync_registry_release(playing, cut_signature=''):
    """Backward-compatible exact-cut namespace for the existing Worker key."""
    sig = (cut_signature or '').strip().lower()
    if re.fullmatch(r'cut1:[0-9a-f]{32}', sig):
        return '%s POVILCUT %s' % (playing, sig.split(':', 1)[1])
    return playing


def _community_verdict(info, key, playing, cut_signature=''):
    """A community /sync record for this (subtitle, release) pair, converted
    to a local-verdict dict -- or None. Never raises, never blocks (the map
    was stashed by the picker's pool lookup; at worst ONE throttled lookup)."""
    try:
        from resources.lib import pool as _pool
        sm = _pool.sync_map(info)
        if not sm:
            return None
        sub_hash = key.split('|', 1)[0]
        registry_release = _sync_registry_release(playing, cut_signature)
        ent = sm.get(sub_hash + '|' +
                     _pool.worker_norm_release(registry_release))
        if not isinstance(ent, dict):
            return None
        scale = float(ent.get('s') or 1.0)
        off = float(ent.get('o') or 0.0)
        st = ent.get('st')
        human = int(ent.get('h') or 0)
        if human >= 1:
            try:
                written = float(ent.get('ts') or 0.0)
            except (TypeError, ValueError):
                written = 0.0
            if written < _HUMAN_REAL_SINCE:
                # an untouched-watch vote on a machine fix (_HUMAN_REAL_SINCE):
                # the automatic rules apply, and no viewer is credited
                human = 0
        try:
            votes = int(ent.get('n') or 1)
        except (TypeError, ValueError):
            votes = 1
        diag = 'community record (votes=%s human=%s)' % (
            ent.get('n', 1), human)
        if st == 'CONFIRMED' or (scale == 1.0
                                 and abs(off) <= sync_align.CONFIRM_OFFSET_MS):
            return {'status': sync_align.STATUS_CONFIRMED, 'scale': 1.0,
                    'offset_ms': 0.0, 'diag': diag}
        if not (sync_align.SCALE_MIN <= scale <= sync_align.SCALE_MAX):
            return None
        if abs(off) > sync_align.MAX_PLAUSIBLE_OFFSET_MS:
            return None
        # Don't blindly jump a sub by many seconds on one unverified AUTO vote
        # (poisoned-record guard) -- fall through to the locally-gated
        # deep-verify instead. Human-confirmed records apply at any magnitude.
        if abs(off) > _COMMUNITY_AUTO_MAX_OFFSET_MS and human < 1:
            _log('community record skipped (large auto offset %+dms, no human '
                 'confirmation) -- deferring to local verify' % int(off),
                 level='DEBUG')
            return None
        # A viewer's record is set (or replaced) by one person with n=1; only
        # an agreeing report raises n. One viewer's sub-second nudge can be
        # taste, so it waits for a second viewer.
        if human >= 1 and votes < 2 and abs(off) < _HUMAN_SOLO_MIN_MS:
            _log('community record skipped (one viewer, small shift %+dms) -- '
                 'waiting for a second viewer' % int(off), level='DEBUG')
            return None
        verdict = {'status': sync_align.STATUS_FIXABLE, 'scale': scale,
                   'offset_ms': off, 'diag': diag}
        if human >= 1:
            verdict['human_votes'] = human
        return verdict
    except Exception as e:
        _log('community verdict failed: %r' % e, level='DEBUG')
        return None


_DELIVERED_PROP = 'subsync.delivered'


def _delivery_prop(selection=None):
    expected = selection or {}
    token = expected.get('token') or expected.get('selection_token') or ''
    if not token:
        try:
            token = kodi_utils.get_subtitle_selection_token() or ''
        except Exception:
            token = ''
    return _DELIVERED_PROP + ('.' + token if token else '')


def _clear_delivery(selection=None):
    """Discard scalar delay-learning state after a non-global delivery."""
    try:
        if selection and not _selection_matches(selection):
            return False
        import xbmcgui
        win = xbmcgui.Window(10000)
        win.clearProperty(_delivery_prop(selection))
        # A pre-token record cannot belong to a newer token-scoped selection.
        win.clearProperty(_DELIVERED_PROP)
        return True
    except Exception:
        return False


def _record_piecewise(info, playing, key, cut_signature='', selection=None,
                      under_ms=0.0):
    """A subtitle corrected in several regions is on.  No single number can
    describe a delay the viewer adds to it, so finalize_delay_session learns
    nothing from this record; it only says whose delay it is
    (_note_hand_delay)."""
    _clear_delivery(selection=selection)
    return _record_delivery(info, playing, key, 1.0, 0.0,
                            cut_signature=cut_signature, mode='piecewise',
                            selection=selection, under_ms=under_ms)


def _record_delivery(info, playing, key, scale, offset_ms,
                     cut_signature='', mode='global', selection=None,
                     under_ms=0.0):
    """Remember what we just delivered (and any applied fix), so the service's
    delay watcher can turn the viewer's manual subtitle-delay into a HUMAN
    community sync report -- the anchor of last resort."""
    try:
        import xbmcgui
        expected = selection or {}
        if expected and not kodi_utils.subtitle_selection_matches(
                expected.get('token') or '',
                expected.get('link_hash') or '',
                expected.get('stream_hash') or ''):
            return False
        payload = {
            'key': key, 'playing': playing, 'ts': time.time(),
            'scale': float(scale or 1.0),
            'offset': float(offset_ms or 0.0),
            'mode': (mode or '').strip().lower(),
            # the delay that was there before this subtitle came on, and the
            # one its text was written for (_for_held_delay; 0.0: none)
            'delay_ms': _held_delay_ms(None),
            'under_ms': float(under_ms or 0.0),
            'cut_signature': (cut_signature or '').strip().lower(),
            'selection_token': expected.get('token') or '',
            'selection_hash': expected.get('link_hash') or '',
            'stream_hash': expected.get('stream_hash') or '',
            'info': {k: info.get(k) for k in _INFO_KEYS
                     if isinstance(info.get(k), (str, int, float, bool))},
        }
        win = xbmcgui.Window(10000)
        raw = json.dumps(payload, ensure_ascii=False)
        prop = _delivery_prop(expected)
        win.setProperty(prop, raw)
        if expected and not kodi_utils.subtitle_selection_matches(
                expected.get('token') or '',
                expected.get('link_hash') or '',
                expected.get('stream_hash') or ''):
            if win.getProperty(prop) == raw:
                win.clearProperty(prop)
            return False
        return True
    except Exception:
        return False


def current_delivery_record():
    """Return delay-learning state only for the exact live selection/cut."""
    try:
        import xbmcgui
        selection = _selection_snapshot()
        if not _selection_matches(selection):
            return None
        win = xbmcgui.Window(10000)
        raw = win.getProperty(_delivery_prop(selection)) or ''
        if not raw:
            # One-session migration from the previous global property.
            raw = win.getProperty(_DELIVERED_PROP) or ''
        record = json.loads(raw) if raw else None
        if not isinstance(record, dict):
            return None
        token = record.get('selection_token') or ''
        link_hash = record.get('selection_hash') or ''
        stream_hash = record.get('stream_hash') or ''
        if token or link_hash or stream_hash:
            if (token != selection.get('token')
                    or link_hash != selection.get('link_hash')
                    or stream_hash != selection.get('stream_hash')):
                return None
        return record
    except Exception:
        return None


def clear_delivery_record(record):
    """Remove only the token-scoped record the delay watcher just consumed."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        prop = _delivery_prop(record or {})
        raw = win.getProperty(prop) or ''
        current = json.loads(raw) if raw else {}
        if (current.get('key') == (record or {}).get('key')
                and float(current.get('ts') or 0)
                == float((record or {}).get('ts') or 0)):
            win.clearProperty(prop)
            return True
        # Clear only the legacy singleton when it is the exact same record.
        legacy = win.getProperty(_DELIVERED_PROP) or ''
        old = json.loads(legacy) if legacy else {}
        if (old.get('key') == (record or {}).get('key')
                and float(old.get('ts') or 0)
                == float((record or {}).get('ts') or 0)):
            win.clearProperty(_DELIVERED_PROP)
            return True
    except Exception:
        pass
    return False


def parse_delay_label(label):
    """Seconds from Kodi's Player.SubtitleDelay label ("-1.200 s"), or None
    when the label is empty or not a number."""
    m = re.match(r'\s*([-+]?\d+(?:[.,]\d+)?)', label or '')
    if not m:
        return None
    try:
        return float(m.group(1).replace(',', '.'))
    except ValueError:
        return None


def kodi_subtitle_delay():
    """The player's current subtitle delay in seconds, or None when unknown.

    Kodi 21's JSON-RPC rejects 'subtitledelay' as a Player.GetProperties
    property ("does not match any of the defined enum values"), so every read
    through it returned 0 and no viewer's manual fix was ever learned. The
    Player.SubtitleDelay info label is what the player itself shows."""
    try:
        import xbmc
    except Exception:
        return None
    try:
        value = parse_delay_label(xbmc.getInfoLabel('Player.SubtitleDelay'))
        if value is not None:
            return value
    except Exception:
        pass
    try:
        raw = xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetProperties',
            'params': {'playerid': 1, 'properties': ['subtitledelay']}}))
        result = (json.loads(raw) or {}).get('result')
        if isinstance(result, dict) and 'subtitledelay' in result:
            return float(result.get('subtitledelay') or 0.0)
    except Exception:
        pass
    return None


def finalize_delay_session(record, delay_s, watched_s, settled_s=None):
    """Decide whether a finished viewing session yields a HUMAN sync report.
    Returns the report dict for pool.report_sync, or None.
      - manual delay >= 0.4s after >= 5 min watched -> FIXABLE
        (combined with whatever fix was already applied at delivery);
      - settled_s (watched seconds since the viewer last changed the delay
        during this subtitle; 0 when it was never changed) must reach
        HUMAN_SETTLE_S when given;
      - an untouched delay yields nothing (it proves nothing about timing).
    Pure function (no Kodi imports) so it is unit-testable."""
    try:
        if not record or watched_s < 300:
            return None
        if settled_s is not None and settled_s < HUMAN_SETTLE_S:
            return None
        # Human delay is one scalar.  It can refine a global transform, but it
        # must never flatten a multi-region correction into one offset or
        # publish that lossy value to the community registry.  Missing mode is
        # rejected too: current deliveries always write it, so absence means a
        # stale record from an older engine.
        if record.get('mode') != 'global':
            return None
        key = record.get('key') or ''
        playing = (record.get('playing') or '').strip()
        if not key or not playing:
            return None
        cut_signature = (record.get('cut_signature') or '').strip().lower()
        if (not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature)
                or not key.endswith('|' + cut_signature)):
            # A release name is not a media identity.  If the tiny fingerprint
            # could not be obtained, keep the viewer's delay private rather than
            # teaching another cut a correction that may be wrong for it.
            return None
        sub_hash = key.split('|', 1)[0]
        base_scale = float(record.get('scale') or 1.0)
        base_off = float(record.get('offset') or 0.0)
        d = float(delay_s or 0.0)
        if abs(d) >= 0.4:
            # Kodi delay d shows subs d seconds EARLIER (Kodi 21 and before:
            # VideoPlayer::SetSubTitleDelay passes -d to the overlay clock; on
            # the QA Kodi a cue at 30.0 s showed at 29.5 s under +1.0).  Our
            # fix map is t' = (t - offset)/scale, so the correction folds in as
            # offset' = offset + d*1000*scale (on the subtitle's timeline).
            # Until 0.3.122 this said LATER and subtracted (never active: the
            # delay was never read, _HUMAN_REAL_SINCE; the reviewer, 10 Dec).
            off = base_off + d * 1000.0 * base_scale
            if abs(off) > 240000:
                return None
            return {'sub_hash': sub_hash, 'release': playing,
                    'scale': base_scale, 'offset_ms': off,
                    'status': 'FIXABLE', 'origin': 'human',
                    'mode': 'global',
                    'cache_key': key,
                    'cut_signature': cut_signature,
                    # what was on screen before the viewer's delay
                    'base_scale': base_scale, 'base_offset_ms': base_off,
                    'human_delay_ms': d * 1000.0,
                    'info': record.get('info') or {}}
        # An untouched delay is NOT evidence of good timing. Most viewers never
        # open the delay control: they tolerate a bad subtitle, switch it, or
        # stop watching. Reporting those sessions as HUMAN confirmations (which
        # outrank machine verdicts on the Worker and skip all later checks)
        # froze both unsynced originals and wrong automatic fixes as
        # "confirmed" for every viewer of that cut. Only a deliberate delay
        # change is a human timing signal.
        return None
    except Exception:
        return None


def store_human_verdict(report):
    """Persist a viewer-confirmed correction under its exact local cut key.

    The existing Worker schema remains unchanged; both its release field and
    this local key are namespaced with the content signature so another cut
    carrying the same release label cannot inherit the correction.
    """
    try:
        if (report or {}).get('mode') != 'global':
            return False
        key = (report or {}).get('cache_key') or ''
        sig = ((report or {}).get('cut_signature') or '').strip().lower()
        if not key or not re.fullmatch(r'cut1:[0-9a-f]{32}', sig):
            return False
        if not key.endswith('|' + sig):
            return False
        status = (report or {}).get('status')
        if status not in (sync_align.STATUS_CONFIRMED,
                           sync_align.STATUS_FIXABLE):
            return False
        made = float((report or {}).get('human_delay_ms') or 0.0)
        made_at = [made]
        try:
            old = _load_verdicts().get(key) or {}
            if old.get('own_fix'):
                for m in (old.get('made_at_ms')
                          or [old.get('human_delay_ms')]):
                    if m is not None and all(abs(float(m) - x) > 50.0
                                             for x in made_at):
                        made_at.append(float(m))
        except Exception:
            pass
        verdict = {
            'status': status,
            'scale': float((report or {}).get('scale') or 1.0),
            'offset_ms': float((report or {}).get('offset_ms') or 0.0),
            'mode': 'global',
            'diag': 'human-confirmed exact media cut',
            # This device's own fix: never a second vote (human_report_is_repeat)
            # and never applied on top of the delay Kodi restores for the file
            # (_own_fix_for_current_delay).
            'own_fix': 1,
            'base_scale': float((report or {}).get('base_scale') or 1.0),
            'base_offset_ms': float(
                (report or {}).get('base_offset_ms') or 0.0),
            'human_delay_ms': made,
            # every link this fix was made or refined on keeps its own delay
            # in Kodi (_own_fix_for_current_delay)
            'made_at_ms': made_at[:_OWN_MADE_AT_KEEP],
        }
        _store_verdict(key, verdict)
        return True
    except Exception:
        return False


class DelaySession(object):
    """The service delay watcher's view of one delivered subtitle: its watched
    seconds and the viewer's subtitle delay, sampled every `step` seconds.

    Only a delay the viewer CHANGED while this subtitle was on counts. A delay
    already set when the subtitle arrived (Kodi restores the one it saved for
    the file, or keeps the one set for the previous subtitle) is not the
    viewer's judgement of this subtitle."""

    def __init__(self, record):
        self.record = record
        self.watched = 0
        self.delay = None
        self.changed_at = None

    def sample(self, delay_s, watching, step=10):
        if delay_s is not None:
            record = self.record or {}
            if self.delay is None:
                # Changed before this first look: whose delay it is is known.
                # Nothing is learned from it (Kodi may have restored it late).
                before = record.get('delay_ms')
                if (before is not None
                        and not _same_delay(float(delay_s) * 1000.0, before)):
                    _note_hand_delay(record, delay_s)
            elif abs(float(delay_s) - self.delay) >= 0.05:
                self.changed_at = self.watched
                _note_hand_delay(record, delay_s)
            self.delay = float(delay_s)
        if watching:
            self.watched += step

    def settled_s(self):
        if self.changed_at is None:
            return 0
        return self.watched - self.changed_at

    def rebase(self, record):
        """The same pick's delivery record, written again by its background
        check (the cut learned, a fix applied in place, a fresh timestamp).
        What was watched and when the delay changed stay: the viewer may well
        have moved it before the check ended.  A new base on screen is a
        result the viewer has not watched yet, so a change settles again."""
        old = self.record or {}
        try:
            moved = (record.get('mode') != old.get('mode')
                     or abs(float(record.get('scale') or 1.0)
                            - float(old.get('scale') or 1.0)) > 1e-6
                     or abs(float(record.get('offset') or 0.0)
                            - float(old.get('offset') or 0.0)) >= 50.0)
        except Exception:
            moved = True
        if moved and self.changed_at is not None:
            self.changed_at = self.watched
        self.record = record

    def report(self):
        """The human report this session yields, or None."""
        rep = finalize_delay_session(self.record, self.delay or 0.0,
                                     self.watched, settled_s=self.settled_s())
        if rep and human_report_is_repeat(rep):
            # kept on this device (a refinement replaces the fix it refines),
            # never sent as a second vote
            _log('delay-watch: same fix this device already holds (%+dms) -- '
                 'kept here, not a second vote' % int(rep['offset_ms']))
            rep['repeat'] = True
        return rep


def _same_pick(old, new):
    """Both delivery records are of one subtitle pick, on one stream, with
    the same subtitle text (the key's first part)."""
    old, new = old or {}, new or {}
    fields = ('selection_token', 'selection_hash', 'stream_hash')
    if not all(old.get(f) for f in fields):
        return False
    if any(old.get(f) != new.get(f) for f in fields):
        return False
    text = (old.get('key') or '').split('|')[0]
    return bool(text) and text == (new.get('key') or '').split('|')[0]


def follow_delivery_record(active, session, record):
    """The delay watcher's step for the live delivery record (0.3.122).

    Returns (active, session).  No record ends the session (a piecewise fix
    turns scalar learning off); a new pick, stream or subtitle starts one.
    The same pick's record written again by its background check keeps the
    session (DelaySession.rebase): starting over there would forget a delay
    the viewer changed before the check ended, and the change must have
    happened while this subtitle was on."""
    if not record:
        return None, None
    if (active is not None and session is not None
            and record.get('key') == active.get('key')
            and float(record.get('ts') or 0) == float(active.get('ts') or 0)):
        return active, session
    if session is not None and _same_pick(active, record):
        session.rebase(record)
        return record, session
    return record, DelaySession(record)


def human_report_is_repeat(report):
    """True when this device already holds the viewer's own fix for this exact
    subtitle and cut at about the same offset: a resumed episode, or Kodi
    restoring the delay it saved for the file. Sharing it again would count
    one viewer as two agreeing votes."""
    try:
        key = (report or {}).get('cache_key') or ''
        known = _load_verdicts().get(key) if key else None
        if not known or not known.get('own_fix'):
            return False
        return (abs(float(known.get('offset_ms') or 0.0)
                    - float(report.get('offset_ms') or 0.0)) <= _HUMAN_REPEAT_MS
                and abs(float(known.get('scale') or 1.0)
                        - float(report.get('scale') or 1.0)) < 0.002)
    except Exception:
        return False


# Kodi keeps a subtitle delay for the FILE: whatever subtitle comes on next is
# moved by it too, and it is back when the same link is played again.  No add-on
# can take it away.  A subtitle that was just put right (or proven right as it
# is) would therefore be shown off by exactly the delay set for the one before
# it -- "it says synced, and it is not".  Such a subtitle is written for the
# delay that is there: what is on screen is then what was proven.
_HELD_DELAY_MIN_MS = 400.0          # under this it may be a matter of taste
_HELD_DELAYS = ('under_delay_ms', 'hand_delay_ms')
_HELD_NOTES = _HELD_DELAYS + ('hand_on',)
HELD_DELIVERY_PROP = 'moransubs.held_delay'


def _held_delay_ms(unknown=0.0):
    """The subtitle delay the player holds now, in ms (0.0: none)."""
    try:
        delay = kodi_subtitle_delay()
        return unknown if delay is None else float(delay) * 1000.0
    except Exception:
        return unknown


def _note_held_delay(verdict, before_ms=None):
    """``verdict`` with a note of the delay it is delivered under:
    ``under_delay_ms`` for one that was not set for this subtitle (it is
    reckoned with, _for_held_delay), ``hand_delay_ms`` for one the viewer set
    on this very subtitle (it stays as it is).  The same delay on a later play
    finds its note.

    ``before_ms``: the delay when the check began.  One that was changed since
    then is the viewer's hand on THIS subtitle: a fix takes it into account (it
    was made for the same fault), a subtitle that fits as it is leaves it."""
    if (not isinstance(verdict, dict)
            or verdict.get('status') not in (sync_align.STATUS_CONFIRMED,
                                             sync_align.STATUS_FIXABLE)):
        return verdict
    now = _held_delay_ms()
    if abs(now) < 50.0 or any(_same_delay(now, verdict.get(name))
                              for name in _HELD_DELAYS):
        return verdict
    noted = {k: v for k, v in verdict.items() if k not in _HELD_NOTES}
    if (verdict['status'] == sync_align.STATUS_CONFIRMED
            and before_ms is not None and not _same_delay(now, before_ms)):
        return dict(noted, hand_delay_ms=round(now, 1),
                    hand_on=_written_as(verdict))
    if abs(now) < _HELD_DELAY_MIN_MS:
        return verdict
    return dict(noted, under_delay_ms=round(now, 1))


def _same_delay(one_ms, other_ms):
    return other_ms is not None and abs(one_ms - float(other_ms)) <= 50.0


def _written_as(verdict, under_ms=None):
    """[scale, offset] of the text a verdict puts on screen (written for a
    delay of ``under_ms``); [] for one that is corrected in several steps."""
    scale, offset = 1.0, 0.0
    if verdict.get('status') == sync_align.STATUS_FIXABLE:
        if verdict.get('mode', 'global') != 'global':
            return []
        scale = float(verdict.get('scale') or 1.0)
        offset = float(verdict.get('offset_ms') or 0.0)
    return [scale, offset - float(under_ms or 0.0) * scale]


def _same_text(one, other):
    if not one or not other:
        return one is not None and one == other
    return (abs(one[0] - other[0]) * 3600000.0
            + abs(one[1] - other[1])) <= 300.0


def _note_hand_delay(record, delay_s):
    """The delay watcher: the viewer set ``delay_s`` while the subtitle of
    this delivery record was on.  It belongs to that subtitle, as it was
    written then (``hand_on``, and the delay it was written for), and to no
    other.  A note from another link is of no use here: Kodi holds another
    delay on each, and the text was another one there."""
    try:
        record = record or {}
        key = record.get('key')
        with _VERDICTS_LOCK:        # (its check may be storing the answer now)
            known = _load_verdicts().get(key) if key else None
            if not _is_usable(known):
                return
            noted = {k: v for k, v in known.items() if k not in _HELD_NOTES}
            noted.update(
                hand_delay_ms=round(float(delay_s) * 1000.0, 1),
                hand_on=([] if record.get('mode', 'global') != 'global'
                         else [float(record.get('scale') or 1.0),
                               float(record.get('offset') or 0.0)]))
            if record.get('under_ms'):
                noted['under_delay_ms'] = float(record['under_ms'])
            _store_verdict(key, noted)
    except Exception:
        pass


def _held_notes(key, verdict):
    """The notes a stored verdict has, for the one that was just worked out
    for the same subtitle (a row trusted by its name is checked on every
    play).  The delay a viewer's own fix was made at is their hand on it too.
    A hand is of use only on the text it was set on: a delay from before the
    subtitle was put right was made for the fault that is gone now."""
    known = (_load_verdicts().get(key) or {}) if key else {}
    under, hand, on = (known.get(name) for name in _HELD_NOTES)
    now = _held_delay_ms()
    if (known.get('own_fix') and not _same_delay(now, hand)
            and _same_delay(now, known.get('human_delay_ms'))
            and known.get('base_offset_ms') is not None):
        # (what was on screen before the fix is all that is known of its link)
        under, hand, on = None, round(now, 1), [
            float(known.get('base_scale') or 1.0),
            float(known['base_offset_ms'])]
    if hand is None or not _same_text(on, _written_as(verdict, under)):
        hand = on = None
    notes = zip(_HELD_NOTES, (under, hand, on))
    return {name: value for name, value in notes if value is not None}


def _store_beside(key, verdict):
    """Keep an answer that was worked out for a subtitle while it was not the
    one on screen (the ranked list, the tournament).  The viewer's own fix of
    that very subtitle on this very file stays."""
    with _VERDICTS_LOCK:
        if not (_load_verdicts().get(key) or {}).get('own_fix'):
            _store_verdict(key, verdict)


def _remembered(key, known, before_ms=None):
    """A stored verdict as it is to be delivered now: the viewer's own fix
    without what Kodi restored of it, and a note of any other delay that is
    there (a nudge the viewer added to the fix has its note already:
    _note_hand_delay)."""
    if not known:
        return known
    if known.get('own_fix'):
        fix = _own_fix_for_current_delay(known)
        if fix is not known:
            return fix
    noted = _note_held_delay(known, before_ms)
    if noted is not known:
        _store_verdict(key, noted)
    return noted


def _for_held_delay(path, text, verdict):
    """(text, ms, file): the corrected ``text`` as it has to be written while
    Kodi holds a delay that was not set for it, by how much it was moved, and
    the file that has it unmoved (a first line that would start before the
    film does is missing in the moved one); (text, 0.0, '') when there is
    nothing to reckon with (another link: Kodi holds none)."""
    try:
        verdict = verdict or {}
        now, under = _held_delay_ms(), verdict.get('under_delay_ms')
        if (not under or not (text or '').strip() or abs(now) < 50.0
                or not any(_same_delay(now, verdict.get(name))
                           for name in _HELD_DELAYS)):
            return text, 0.0, ''
        moved = sync_align.apply_verdict(text, {
            'status': sync_align.STATUS_FIXABLE, 'scale': 1.0,
            'offset_ms': -float(under), 'mode': 'global', 'segments': []})
        plain = _write_fixed(path, text) if (moved or '').strip() else ''
        if plain:
            _log('written for the delay Kodi holds for this file (%+.1fs)'
                 % (float(under) / 1000.0))
            return moved, float(under), plain
    except Exception as e:
        _log('held delay not reckoned with: %r' % e, level='WARNING')
    return text, 0.0, ''


_back_at_zero = {'raw': '', 'looks': 0}


def _remember_held(selection, moved_ms, plain, key):
    """What came on screen was written for a delay (0.0: for none); ``plain``
    is the file without it."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        if not moved_ms or not plain:
            win.clearProperty(HELD_DELIVERY_PROP)
            return
        win.setProperty(HELD_DELIVERY_PROP, json.dumps({
            'selection': {name: (selection or {}).get(name) or '' for name in
                          ('token', 'link_hash', 'stream_hash')},
            'plain': plain, 'under_ms': moved_ms, 'key': key or ''}))
    except Exception:
        pass


def release_held_delay(delay_s):
    """The delay watcher, every two seconds: the viewer set the delay back to
    zero, as one does after choosing another subtitle, and the one on screen
    was written for it: the same subtitle without it is put on.  True when it
    was.  (Two looks in a row: from -2.0 to +0.5 the delay passes zero.)"""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        raw = win.getProperty(HELD_DELIVERY_PROP) or ''
        if not raw or delay_s is None or abs(float(delay_s)) >= 0.05:
            _back_at_zero.update(raw='', looks=0)
            return False
        if raw != _back_at_zero['raw']:
            _back_at_zero.update(raw=raw, looks=0)
        _back_at_zero['looks'] += 1
        if _back_at_zero['looks'] < 2:
            return False
        _back_at_zero.update(raw='', looks=0)
        win.clearProperty(HELD_DELIVERY_PROP)
        held = json.loads(raw)
        if not kodi_utils.apply_subtitle_file(
                held['plain'], selection=held['selection'],
                abandon_on_failure=False):
            return False
        _log('the delay is gone: the subtitle written for it is put back')
        # (a delay the viewer sets from here on is set on the plain one)
        with _VERDICTS_LOCK:
            known = _load_verdicts().get(held.get('key') or '')
            if known:
                _store_verdict(held['key'], {k: v for k, v in known.items()
                                             if k not in _HELD_NOTES})
        record = current_delivery_record()
        if record:
            mode = record.get('mode') or ''
            scale = float(record.get('scale') or 1.0)
            _record_delivery(
                record.get('info') or {}, record.get('playing') or '',
                record.get('key') or '', scale,
                float(record.get('offset') or 0.0)
                + (float(held['under_ms']) * scale
                   if mode == 'global' else 0.0),
                cut_signature=record.get('cut_signature') or '', mode=mode,
                selection=held['selection'])
        return True
    except Exception as e:
        _log('held delay not released: %r' % e, level='WARNING')
        return False


def _screen_offset(verdict, moved_ms):
    """The offset of what was written, for the delivery record: a delay the
    viewer sets later adds to this one (finalize_delay_session)."""
    return (float(verdict.get('offset_ms') or 0.0)
            - moved_ms * float(verdict.get('scale') or 1.0))


def _own_fix_for_current_delay(cached):
    """The viewer's own stored fix -- or, when Kodi already re-applied the
    viewer's delay for this file, what was on screen before that fix.

    Kodi saves a manual subtitle delay per file path and restores it on the
    next play of the same path (a resumed episode, a link that did not change;
    Kodi keys it without the URL's query). Applying the stored fix on top of it
    would move the subtitle twice.

    A delay the fix was made at (made_at_ms: one per link the fix was made or
    refined on, as Kodi saved it there) is part of the fix: the file gets the
    fix minus that delay, so the screen shows the fix itself (on the link it
    was last made on, that is what was on screen before it). Another restored
    delay is a nudge the viewer added on top of the applied fix that never
    became a fix of its own (stopped before it settled): there the fix stays
    and Kodi's nudge adds to it, as on screen last time (QA Kodi, 10 Dec 2026:
    taking any restored delay as the fix dropped the fix under a +0.7 nudge)."""
    if not cached or not cached.get('own_fix'):
        return cached
    delay = kodi_subtitle_delay()
    if delay is None or abs(delay) < 0.05:
        return cached
    restored_ms = delay * 1000.0
    own_part = False
    try:
        made_at = cached.get('made_at_ms')
        if made_at is None and cached.get('human_delay_ms') is not None:
            made_at = [cached.get('human_delay_ms')]
        if made_at is not None:
            near = [float(m) for m in made_at
                    if abs(restored_ms - float(m)) <= 50.0]
            on = cached.get('hand_on')
            if (not near and on
                    and _same_delay(restored_ms, cached.get('hand_delay_ms'))
                    and not _same_text(on, _written_as(cached))):
                # nudged on a link where Kodi held (some of) the fix already:
                # what Kodi held was missing in the text, and it still is
                near = [(float(cached.get('offset_ms') or 0.0) - on[1])
                        / float(cached.get('scale') or 1.0)]
            if not near:
                _log('own fix kept: Kodi holds another delay (%+.3fs), the fix was made at %s'
                     % (delay, ', '.join('%+.3fs' % (float(m) / 1000.0) for m in made_at)))
                return cached
            # Kodi's own finer step (1.225 for 1.2) is the same delay
            restored_ms = min(near, key=lambda m: abs(restored_ms - m))
            # a link of an earlier step of the fix: what is left of it is
            # still the viewer's own; so is what the latest step leaves when
            # an earlier step was on screen before it (the latest step of a
            # one-step fix leaves what was on screen before the fix)
            latest = cached.get('human_delay_ms')
            own_part = (latest is not None
                        and (abs(restored_ms - float(latest)) > 50.0
                             or len(made_at) > 1))
    except (TypeError, ValueError):
        pass
    base = dict(cached)
    for name in ('own_fix', 'human_delay_ms', 'made_at_ms', 'base_scale',
                 'base_offset_ms') + _HELD_NOTES:
        base.pop(name, None)
    scale = float(cached.get('scale') or 1.0)
    offset = float(cached.get('offset_ms') or 0.0) - restored_ms * scale
    base.update({'scale': scale, 'offset_ms': offset, 'mode': 'global',
                 'segments': []})
    if abs(scale - 1.0) < 1e-9 and abs(offset) < 1.0:
        base.update({'status': sync_align.STATUS_CONFIRMED,
                     'diag': 'own manual delay already applied by Kodi '
                             '(%+.3fs)' % delay})
    elif own_part:
        base.update({'status': sync_align.STATUS_FIXABLE, 'own_part': 1,
                     'diag': 'own fix less the delay Kodi kept for this '
                             'link (%+.3fs)' % delay})
    else:
        base.update({'status': sync_align.STATUS_FIXABLE,
                     'diag': 'fix before own manual delay; Kodi re-applied '
                             'the delay (%+.3fs)' % delay})
    _log('own fix not applied twice: ' + base['diag'])
    return base


def _guard_soft_probe_shift(verdict, ref_kind):
    """Refuse a sub-second nudge supported only by soft media-probe timing.

    Subtitle tracks share the container clock, but each language/subber may
    intentionally lead or trail speech by several hundred milliseconds. A
    multi-track union can therefore outvote a candidate that is byte-for-byte
    aligned with one real track. Keep those small editorial differences as-is;
    large offsets, standard/non-standard clock drift and piecewise fixes still
    go through the normal gates.
    """
    if (not verdict or ref_kind not in ('FILE PROBE', 'AUDIO PROBE')
            or verdict.get('status') != sync_align.STATUS_FIXABLE
            or verdict.get('mode', 'global') != 'global'):
        return verdict
    try:
        scale = float(verdict.get('scale') or 1.0)
        offset = float(verdict.get('offset_ms') or 0.0)
    except (TypeError, ValueError):
        return verdict
    if abs(scale - 1.0) > 0.0002 or abs(offset) >= _SOFT_PROBE_SHIFT_MS:
        return verdict
    guarded = dict(verdict)
    guarded.update({
        'status': sync_align.STATUS_UNKNOWN,
        'reason': 'soft_probe_shift',
        'diag': ('soft probe shift preserved unchanged (%s %+dms; %s)'
                 % (ref_kind, int(offset), verdict.get('diag', ''))),
    })
    return guarded


def _probe_gate_kwargs(cues):
    if cues and len(cues) < _SPARSE_PROBE_CUES:
        return {'scales': _AUDIO_SCALES,
                'max_offset_ms': _AUDIO_MAX_OFFSET_MS}
    return {}


def _track_base_language(track):
    """One key per language, whatever the tag: streaming rips tag their
    tracks 'en-US' / 'pt-BR' (LanguageBCP47), which a three-letter cut read
    as 'en-' -- no language at all, so the file's English track ranked below
    every other (The 100 S01E01, AMZN WEB-DL, 28 text tracks).  One file
    also mixes the forms: 'en-US' beside an SDH twin tagged 'eng' must be one
    language, as must 'fre' and 'fr-CA', or a twin counts as a second
    language's agreement."""
    lang = (track.get('lang') or '').strip().lower()
    # The table lives in embedded_extract, which the media probe has already
    # loaded by the time a track is ranked; loading it with this module cost
    # every script that imports subsync ~50 ms on a PC.
    if not _ISO_LANG_KEY:
        try:
            from resources.lib.embedded_extract import _lang_key
        except Exception:
            _lang_key = None
        _ISO_LANG_KEY.append(_lang_key)
    if _ISO_LANG_KEY[0] is not None:
        try:
            key = _ISO_LANG_KEY[0](lang)
            return {'english': 'en', 'hebrew': 'he'}.get(key, key)
        except Exception:
            pass
    base = re.split(r'[-_]', lang, 1)[0]
    return {'eng': 'en', 'english': 'en', 'heb': 'he', 'hebrew': 'he',
            'iw': 'he'}.get(base, base)


_ISO_LANG_KEY = []


def _track_language_rank(track):
    lang = _track_base_language(track)
    # (A tag spelled out -- 'hebrew', 'english' -- ranked by its first three
    # letters before, and still does.)
    spelled = (track.get('lang') or '').strip().lower()[:3]
    if lang == 'he' or spelled == 'heb':
        return 0
    if lang == 'en' or spelled == 'eng':
        return 1
    return 2


def _verdict_strength(item):
    verdict = item.get('verdict') or {}
    return (
        1 if verdict.get('status') == sync_align.STATUS_CONFIRMED else 0,
        float(verdict.get('overlap') or 0.0),
        float(verdict.get('vote') or 0.0),
        float(verdict.get('unique') or 0.0),
        -_track_language_rank(item.get('track') or {}),
        len(item.get('cues') or []),
    )


def _maps_agree(left, right):
    """Whether two independently accepted track corrections corroborate."""
    if (left.get('mode', 'global') != 'global'
            or right.get('mode', 'global') != 'global'):
        # Piecewise maps are too rich to merge by a loose scalar comparison.
        return (left.get('mode') == right.get('mode')
                and left.get('segments') == right.get('segments'))
    try:
        return (abs(float(left.get('scale') or 1.0)
                    - float(right.get('scale') or 1.0)) <= 0.0005
                and abs(float(left.get('offset_ms') or 0.0)
                        - float(right.get('offset_ms') or 0.0)) <= 800.0)
    except Exception:
        return False


def _track_codec_family(track):
    codec = (track.get('codec') or '').strip().upper()
    if 'PGS' in codec or 'HDMV' in codec:
        return 'pgs'
    if codec.startswith('S_TEXT') or 'UTF' in codec or 'ASS' in codec:
        return 'text'
    return 'other'


# A PGS track's index lists two display EVENTS per caption -- the instant it
# appears and the instant it is cleared -- and the remote reader turns every
# one of them into a cue.  Measured on a Blu-ray remux: the English PGS track's
# even events coincide with 98% of the English text track's starts and its odd
# events with none, i.e. the track strictly alternates appear/clear.  Paired
# back into captions it reads like a text track: the cue-level region planner
# then recovers the same six act-break regions from the PGS alone that it
# found from the text track (offsets within 2 ms, 4/5 held-out folds).
_PGS_PAIR_MIN_MEDIAN_MS = 800
_PGS_PAIR_MAX_MEDIAN_MS = 6000
_PGS_PAIR_MAX_LONG = 0.05      # captions longer than 10 s
# One missing clear (two captions back to back share a timestamp) flips every
# later pair into clear -> next appear, a gap that is usually under 400 ms.
# Measured on two Blu-ray remuxes: every cleanly alternating PGS track (25 of
# them, 12 languages) has NO pair under 400 ms; the tracks whose alternation
# breaks part-way have 22-27%.  A median check alone accepted a track whose
# later half was flipped.
_PGS_PAIR_SHORT_MS = 400
_PGS_PAIR_MAX_SHORT = 0.02


def _paired_bitmap_cues(cues):
    """A PGS track's appear/clear events paired into captions, or None when
    neither alignment of the pairs looks like captions (median display time
    0.8-6 s, at most 5% over 10 s) -- the measured wrong pairing gives a
    167 ms median, the gaps between lines."""
    try:
        points = sorted({int(c['start']) for c in cues or []})
    except (KeyError, TypeError, ValueError):
        return None
    for parity in (0, 1):
        pairs = [{'start': points[i], 'end': points[i + 1]}
                 for i in range(parity, len(points) - 1, 2)]
        if len(pairs) < MIN_REMOTE_CUES:
            return None
        durations = sorted(p['end'] - p['start'] for p in pairs)
        median = durations[len(durations) // 2]
        long_share = sum(1 for d in durations if d > 10000) / float(len(durations))
        short_share = (sum(1 for d in durations if d < _PGS_PAIR_SHORT_MS)
                       / float(len(durations)))
        if (_PGS_PAIR_MIN_MEDIAN_MS <= median <= _PGS_PAIR_MAX_MEDIAN_MS
                and long_share <= _PGS_PAIR_MAX_LONG
                and short_share <= _PGS_PAIR_MAX_SHORT):
            return pairs
    return None


def _verify_profile(profile, text, bitmap_events=False, **kwargs):
    """verify_cues against one file track.  The preferred PGS representative
    (``bitmap_events``) is first compared event to event
    (sync_align.bitmap_events, whose offset is re-measured on caption starts
    and refused when they disagree); when that reaches no decision the classic
    comparison runs exactly as before, so no earlier answer can be lost.  Only
    one track pays for the second pass -- each costs ~2x the classic check."""
    cues = profile.get('cues') or []
    if bitmap_events and _track_codec_family(profile.get('track') or {}) == 'pgs':
        try:
            verdict = sync_align.verify_cues(cues, text, ref_events=True,
                                             **kwargs)
            if verdict.get('status') in (sync_align.STATUS_CONFIRMED,
                                         sync_align.STATUS_FIXABLE):
                return verdict
        except TypeError:
            pass          # an older sync_align still in memory after an update
    return sync_align.verify_cues(cues, text, **kwargs)


def _track_span(profile):
    cues = profile.get('cues') or []
    if not cues:
        return 0.0
    return max(0.0, float(cues[-1]['end']) - float(cues[0]['start']))


# Kodi runs every add-on's Python under one interpreter lock. Measured in QA
# Kodi (21, Python 3.11): while one thread runs a CPU-bound loop that never
# sleeps, a NEW script -- e.g. our own "בחירת כתוביות" button -- does not even
# start until that loop ends (15.8 s behind a 20 s loop, 0.3 s idle); a 1 ms
# sleep every ~20 ms brings it back to 0.3 s. Field logs from an Android box
# showed the same 5-11 s waits behind SubSync's deep check at playback start.
# The long loops here call _breathe(): about 5% slower in the background,
# never in the way of the viewer.
_BREATHE_SLICE = 0.02
_breath = [0.0]


def _breathe():
    now = time.monotonic()
    if now - _breath[0] >= _BREATHE_SLICE:
        time.sleep(0.001)
        _breath[0] = time.monotonic()
        _yield_to_viewer()


# On a Shield the 1 ms breaths were not enough: a new script got ~5% of the
# interpreter, so "בחירת כתוביות" started 6-10 s late behind the deep job's
# tournament, and the list the player returned to replayed in 1.5 s instead of
# 0.1 s while the job ran on after playback stopped (field logs, Oct 2026).
# The deep job (and only it -- never a request the viewer made) therefore
# STOPS while the player's menu or the chooser is open, and ends once the
# video it checks has stopped.
_DEEP_THREAD = [None]
_YIELD_CHECK_S = 0.25
_YIELD_MAX_S = 30.0
_YIELD_JOB_MAX_S = 120.0   # all waits of one job together
_STOP_AFTER_S = 2.0
_yield_state = {'checked': 0.0, 'seen_playing': False, 'gone': None, 'waited': 0.0}
_VIEWER_BUSY = ('Window.IsActive(videoosd) | Window.IsVisible(script.moransubs.chooser.xml)'
                ' | Window.IsActive(subtitlesearch)')


class ViewerLeft(BaseException):
    """The video the deep job checks is no longer playing (BaseException, so
    the many best-effort ``except Exception`` blocks inside cannot hide it)."""


def _yield_to_viewer():
    if _DEEP_THREAD[0] is None or threading.get_ident() != _DEEP_THREAD[0]:
        return
    now = time.monotonic()
    if now - _yield_state['checked'] < _YIELD_CHECK_S:
        return
    _yield_state['checked'] = now
    try:
        import xbmc
        import xbmcgui
    except Exception:
        return
    monitor = None
    waited = 0.0
    while True:
        try:
            playing = xbmc.Player().isPlayingVideo()
            busy = (xbmc.getCondVisibility(_VIEWER_BUSY)
                    or _chooser_opening(xbmcgui))
        except Exception:
            return
        if playing:
            _yield_state['seen_playing'] = True
            _yield_state['gone'] = None
            if (not busy or waited >= _YIELD_MAX_S
                    or _yield_state['waited'] >= _YIELD_JOB_MAX_S):
                return
        elif _yield_state['seen_playing']:
            gone = _yield_state['gone'] or time.monotonic()
            _yield_state['gone'] = gone
            if time.monotonic() - gone >= _STOP_AFTER_S:
                raise ViewerLeft('playback ended')
        else:
            return          # not started yet: the remote reader waits for it
        if monitor is None:
            monitor = xbmc.Monitor()
        if monitor.waitForAbort(0.1):
            raise ViewerLeft('Kodi is closing')
        waited += 0.1
        _yield_state['waited'] += 0.1
        _yield_state['checked'] = time.monotonic()


def _chooser_opening(xbmcgui):
    """The chooser's busy stamp, by the chooser's own rule (a stamp older
    than a minute is a process that died)."""
    try:
        stamp = float(xbmcgui.Window(10000).getProperty('moransubs.chooser_busy') or 0)
    except ValueError:
        return False
    return 0 <= time.time() - stamp < 60


if sync_align is not None:
    sync_align.YIELD = _yield_to_viewer


def _onset_coverage(source, target, tolerance_ms=250.0):
    """Fraction of source onsets with a nearby target onset (linear scan)."""
    _breathe()
    left = sorted(float(cue['start']) for cue in source or [])
    right = sorted(float(cue['start']) for cue in target or [])
    if not left or not right:
        return 0.0
    matched = 0
    cursor = 0
    for value in left:
        while (cursor + 1 < len(right)
               and abs(right[cursor + 1] - value)
               <= abs(right[cursor] - value)):
            cursor += 1
        if abs(right[cursor] - value) <= float(tolerance_ms):
            matched += 1
    return matched / float(len(left))


def _shift_invariant_onset_coverage(source, target, tolerance_ms=250.0):
    """Best onset containment after a plausible constant timeline shift.

    Provider mirrors sometimes add SDH cues, split a few captions, or rebase
    every timestamp by the same amount.  They are still one timing lane, even
    though a raw bidirectional comparison can make the larger derivative look
    independent.  Endpoint candidates catch that relationship without an
    unbounded all-pairs search.
    """
    left = sorted(float(cue['start']) for cue in source or [])
    right = sorted(float(cue['start']) for cue in target or [])
    if not left or not right:
        return 0.0

    # A derivative may have a handful of leading/trailing SDH captions.  Pair
    # the first/last four onsets, plus the median rank when counts are close.
    # Ignore absurd offsets: those cannot be a harmless timestamp rebase.
    edge = 4
    offsets = {0.0}
    for source_value in left[:edge]:
        for target_value in right[:edge]:
            offsets.add(target_value - source_value)
    for source_value in left[-edge:]:
        for target_value in right[-edge:]:
            offsets.add(target_value - source_value)
    offsets.add(right[len(right) // 2] - left[len(left) // 2])
    offsets = [value for value in offsets if abs(value) <= 30000.0]

    best = 0.0
    for offset in offsets:
        shifted = [{'start': value + offset} for value in left]
        best = max(best, _onset_coverage(
            shifted, [{'start': value} for value in right], tolerance_ms))
        if best >= 0.995:
            break
    return best


def _shift_invariant_shape_coverage(source, target, tolerance_ms=350.0,
                                    duration_tolerance_ms=250.0):
    """Containment of both cue onset and duration after a constant rebase.

    A mechanically edited timing lane can replace enough onsets to fall below
    the plain containment ceiling while retaining nearly every other cue's
    exact duration. Independently authored subtitle families do not preserve
    that cue-shape fingerprint at scale.
    """
    left = sorted(source or [], key=lambda cue: float(cue['start']))
    right = sorted(target or [], key=lambda cue: float(cue['start']))
    if not left or not right:
        return 0.0
    edge = 4
    offsets = {0.0}
    for source_cue in left[:edge]:
        for target_cue in right[:edge]:
            offsets.add(float(target_cue['start'])
                        - float(source_cue['start']))
    for source_cue in left[-edge:]:
        for target_cue in right[-edge:]:
            offsets.add(float(target_cue['start'])
                        - float(source_cue['start']))
    offsets.add(float(right[len(right) // 2]['start'])
                - float(left[len(left) // 2]['start']))
    offsets = [value for value in offsets if abs(value) <= 30000.0]

    best = 0.0
    for offset in offsets:
        _breathe()
        matched = 0
        cursor = 0
        for cue in left:
            value = float(cue['start']) + offset
            while (cursor + 1 < len(right)
                   and abs(float(right[cursor + 1]['start']) - value)
                   <= abs(float(right[cursor]['start']) - value)):
                cursor += 1
            other = right[cursor]
            duration = float(cue['end']) - float(cue['start'])
            other_duration = (float(other['end'])
                              - float(other['start']))
            if (abs(float(other['start']) - value) <= tolerance_ms
                    and abs(other_duration - duration)
                    <= duration_tolerance_ms):
                matched += 1
        best = max(best, matched / float(len(left)))
        if best >= 0.995:
            break
    return best


def _timing_profiles_distinct(left, right):
    """Reject conversions, supersets and splits of the same timing lane.

    Codec labels alone are not independent evidence: a text stream can be
    rendered to PGS without changing its timing, and an SDH/translated mirror
    can add cues to only one side.  Bidirectional similarity rejects ordinary
    copies; one-way containment rejects supersets/splits.  The shifted check
    also catches an otherwise identical lane rebased by a constant offset.
    """
    left_cues = (left or {}).get('cues') or []
    right_cues = (right or {}).get('cues') or []
    left_raw = _onset_coverage(left_cues, right_cues)
    right_raw = _onset_coverage(right_cues, left_cues)
    if left_raw >= 0.90 and right_raw >= 0.90:
        return False
    # Map agreement tolerates up to 300 ms of segment jitter. Independence
    # therefore uses a slightly wider 350 ms window; otherwise one mechanical
    # clone alternating +/-251 ms by segment could agree with the map while
    # evading the family gate.
    left_aligned = _shift_invariant_onset_coverage(
        left_cues, right_cues, tolerance_ms=350.0)
    right_aligned = _shift_invariant_onset_coverage(
        right_cues, left_cues, tolerance_ms=350.0)
    left_shape = _shift_invariant_shape_coverage(left_cues, right_cues)
    right_shape = _shift_invariant_shape_coverage(right_cues, left_cues)
    # A second family must be editorially independent, not merely a translated
    # derivative that replaces one SDH/split cue every few lines.  At least 15%
    # of both timelines must therefore differ.  The real DEMAND/ROVERS proof
    # stays comfortably below this ceiling even at a wider 500 ms comparison.
    if max(left_aligned, right_aligned) >= 0.85:
        return False
    # Cue-duration shape is an additional clone fingerprint. This catches a
    # lane that mechanically retimes as many as one cue in three while leaving
    # the surrounding cue shapes intact; the second family must differ in more
    # than a third of those shapes before it may count as independent evidence.
    return max(left_shape, right_shape) < 0.65


def _validated_pgs_only_piecewise(pgs_tracks, text, planner, validator,
                                  family_judge):
    """Act-break regions for a file whose only subtitles are PGS.

    The map is learned from the disc's own PGS track (paired into captions --
    see _paired_bitmap_cues) and must pass the same strong held-out folds as
    the text-track path (>=4 of 5, score >= 0.85, gain >= 0.15).  Like
    native-disc-lane-v1 it then needs the disc to agree: at least one other
    PGS language must accept the frozen map, and any that already fitted well
    and is damaged by it vetoes.  A file with a single PGS track gets no
    rewrite from this path (a PGS muxed in from another cut would pass its own
    held-out folds).
    """
    ranked = sorted(pgs_tracks, key=lambda profile: (
        1 if _track_language_rank(profile.get('track') or {}) == 1 else 0,
        0 if (profile.get('track') or {}).get('forced') else 1,
        _track_span(profile), len(profile.get('cues') or [])), reverse=True)
    primary = ranked[0]
    paired = _paired_bitmap_cues(primary.get('cues') or [])
    if not paired:
        return None
    try:
        proposal = planner(paired, text)
        verdict = (validator(paired, text, proposal)
                   if proposal is not None else None)
    except Exception:
        verdict = None
    if not verdict or verdict.get('status') != sync_align.STATUS_FIXABLE:
        return None
    try:
        folds = int(verdict.get('validation_folds') or 0)
        holdout_min = float(verdict.get('holdout_score_min') or 0.0)
        gain_min = float(verdict.get('holdout_gain_min') or 0.0)
    except (TypeError, ValueError):
        return None
    if folds < 4 or holdout_min < 0.85 or gain_min < 0.15:
        return None
    primary_lang = ((primary.get('track') or {}).get('lang') or '').lower()
    accepting = set()
    for profile in ranked[1:]:
        lang = ((profile.get('track') or {}).get('lang') or '').lower()
        other = _paired_bitmap_cues(profile.get('cues') or [])
        if not other:
            continue
        try:
            metrics = family_judge(other, text, verdict)
        except Exception:
            metrics = None
        if (metrics and metrics.get('before_score', 0.0) >= 0.78
                and metrics.get('after_score', 0.0)
                < metrics.get('before_score', 0.0) - 0.03):
            return None
        if (metrics and metrics.get('accepted') and lang
                and lang != primary_lang
                and lang not in ('und', 'unk', 'mul', 'zxx', 'mis')):
            accepting.add(lang)
    if not accepting:
        return None
    track = primary.get('track') or {}
    verdict = dict(verdict)
    verdict.update({
        'validation_proof': 'native-disc-pgs-v1',
        'pgs_lane_tracks': len(accepting),
        'timing_families': ['pgs'],
        'validation_primary_track': '#%s/%s' % (
            track.get('num', '?'), track.get('lang', '?')),
        'diag': ('%s; map learned from the disc PGS track (paired '
                 'appear/clear events), accepted by PGS %s'
                 % (verdict.get('diag', ''), ', '.join(sorted(accepting)))),
    })
    return {'track': track, 'cues': paired, 'verdict': verdict}


# Other-language text tracks consulted for a text-only file, and how many
# languages must accept the frozen map.  Each consultation re-times the whole
# subtitle once more, so the set stays small; every one consulted may veto.
_TEXT_LANE_MAX_TRACKS = 4
_TEXT_LANE_MIN_LANGUAGES = 2
# Tracks of the primary's own language (its SDH twin, a second 'en') and
# untagged ones never count as agreement, but up to this many may still veto.
_TEXT_SIBLING_MAX = 2
# The primary track carries the proof (its held-out folds); a lane only has
# to show that it shares the primary's timeline, so it must fit after the map
# and fit better than before, by a smaller margin than a second family.
_TEXT_LANE_MIN_GAIN = 0.08
_TEXT_FINE_FAMILY_GAIN = 0.10
# Held-out score the native-lane proof asks, as native-disc-lane-v1 does.  A
# lane's own score does not stand in for it: a lane may be a translation laid
# on the primary's very cues, and its score is then the primary's again.
_TEXT_LANE_STRONG_SCORE = 0.85
_NO_LANGUAGE = ('', 'und', 'unk', 'mul', 'zxx', 'mis')


def _is_sdh_track(track):
    name = (track.get('name') or '').lower()
    return bool(track.get('hearing_impaired')) or 'sdh' in name or 'hi' == name


# Where a release name's attributes begin: the season/episode, the year or
# the resolution.  Everything before it is the title.
_RELEASE_ATTRS_RE = re.compile(
    r'\b(?:s\d{1,2}(?:e\d{1,3})?|\d{1,2}x\d{2,3}|(?:19|20)\d{2}'
    r'|(?:2160|1080|720|576|480)[pi]|4k|uhd)\b')


def _named_streaming_rip(playing):
    """Whether a release name says the file is a streaming rip.

    WEB-DL / WEBRip / WEB among the release's attributes, and no other
    source beside it.  A title can contain the word ('Web of Lies' as an
    HDTV rip read as WEB), so only what follows the season/episode, year or
    resolution counts; a bare title says nothing.
    """
    try:
        name = release_match.normalize(playing or '')
        attrs = _RELEASE_ATTRS_RE.search(name)
        if not attrs:
            return False
        tokens = {token for token in name[attrs.start():].split('.') if token}
        sources = {cls for cls, words in release_match._SOURCE_SETS
                   if tokens & words}
        return sources == {'web'}
    except Exception:
        return False


def _text_lane_file(bundle, playing):
    """Whether the playing file may use the text-lane proof at all.

    That proof takes the file's own tracks as the video's timeline, and
    nothing on its path looks at the video.  That holds for a streaming rip,
    whose subtitle tracks come with the stream; it does not hold for a disc
    or broadcast encode that someone gave a set of subtitles taken from a
    WEB source (review: with every track moved to another cut, a correct
    subtitle was re-timed).  So the release name must say WEB, and every
    subtitle track the file lists -- its headers, whatever was read of each
    -- must be text: a three-caption PGS or a VobSub track marks a disc.
    """
    if not _named_streaming_rip(playing):
        return False
    listed = [profile.get('track') or {}
              for profile in (bundle or {}).get('track_cues') or []]
    listed += [track for track in (bundle or {}).get('tracks') or []
               if isinstance(track, dict)]
    return bool(listed) and all(
        _track_codec_family(track) == 'text' for track in listed)


def _validated_text_lane_piecewise(text_tracks, text, planner, validator,
                                   family_judge):
    """Act-break regions for a file whose subtitles are all text.

    A streaming WEB-DL carries no PGS, so the disc proofs never applied to it
    and a subtitle from another cut stayed unverified however clearly the
    file's own tracks showed the map (The 100 S01E01, AMZN WEB-DL: the
    WEB-DL-named Hebrew ran +1.0 s in the first act and +16.3 s in the last;
    26 of the file's 27 other tracks accepted the six-region map).

    Only for a file named as a streaming rip whose subtitle tracks are all
    text (_text_lane_file).  The map is learned from one preferred text
    track (English, not SDH) and must pass the held-out folds (>=4 of 5).
    Then the file's other tracks
    are asked: up to four other LANGUAGES, and up to two tracks of the
    primary's own language or of none (its SDH twin), which can only veto.
    Any track asked that already fitted well and is damaged by the map
    vetoes.  One of two proofs must hold:

    * native lanes -- two other languages accept the map and the held-out
      folds are strong (0.85): the shape of native-disc-lane-v1;
    * a second timing family -- an other-language track whose lines are cut
      differently from the primary's accepts the frozen map with the full
      gain, as one distinct PGS track does for a disc's text track.

    A file with a single subtitle language gets no rewrite: one track cannot
    show whether it or the Hebrew is the one off the video (a track muxed in
    from another cut passes its own held-out folds, and a correct subtitle
    was re-timed onto it in review).  Neither does a map that cannot be
    applied to this very text.
    """
    if not text_tracks:
        return None

    def primary_key(profile):
        track = profile.get('track') or {}
        return (1 if _track_language_rank(track) == 1 else 0,
                0 if _is_sdh_track(track) else 1,
                _track_span(profile), len(profile.get('cues') or []))

    primary = max(text_tracks, key=primary_key)
    primary_track = primary.get('track') or {}
    primary_lang = _track_base_language(primary_track)
    by_language = {}
    siblings = []
    for profile in text_tracks:
        if profile is primary:
            continue
        track = profile.get('track') or {}
        lang = _track_base_language(track)
        if lang == primary_lang or lang in _NO_LANGUAGE:
            siblings.append(profile)
            continue
        current = by_language.get(lang)
        key = (0 if _is_sdh_track(track) else 1,
               len(profile.get('cues') or []))
        if current is None or key > current[0]:
            by_language[lang] = (key, profile)
    if not by_language:
        return None
    # The fine and free modes of the cue-level planner are asked for here
    # only: sub-second steps and steps that go back and forth need the other
    # languages below, which no other caller has.
    try:
        proposal = planner(primary.get('cues') or [], text,
                           fine=True, free=True)
        verdict = (validator(primary.get('cues') or [], text, proposal,
                             fine=True, free=True)
                   if proposal is not None else None)
    except Exception:       # also an older sync_align still in memory
        verdict = None
    if not verdict or verdict.get('status') != sync_align.STATUS_FIXABLE:
        return None
    try:
        folds = int(verdict.get('validation_folds') or 0)
        holdout_min = float(verdict.get('holdout_score_min') or 0.0)
    except (TypeError, ValueError):
        return None
    if folds < 4:
        return None

    def judged(profile):
        try:
            return family_judge(profile.get('cues') or [], text, verdict,
                                min_gain=_TEXT_LANE_MIN_GAIN)
        except Exception:
            return None

    def damaged(metrics):
        return bool(metrics and metrics.get('before_score', 0.0) >= 0.78
                    and metrics.get('after_score', 0.0)
                    < metrics.get('before_score', 0.0) - 0.03)

    siblings.sort(key=lambda profile: len(profile.get('cues') or []),
                  reverse=True)
    for profile in siblings[:_TEXT_SIBLING_MAX]:
        if damaged(judged(profile)):
            return None
    # Which languages are consulted is fixed by the file, never by which
    # track happens to agree: ordered by cue count and taken evenly from the
    # densest to the sparsest, so the lanes differ in how they split lines
    # (a streaming rip carries several languages cut from one template).
    lanes = sorted(by_language.items(),
                   key=lambda item: (item[1][0], item[0]), reverse=True)
    if len(lanes) > _TEXT_LANE_MAX_TRACKS:
        last = len(lanes) - 1
        picks = sorted({int(round(index * last
                                  / float(_TEXT_LANE_MAX_TRACKS - 1)))
                        for index in range(_TEXT_LANE_MAX_TRACKS)})
        lanes = [lanes[index] for index in picks]
    accepting = []
    accepted = []
    for lang, (_key, profile) in lanes:
        metrics = judged(profile)
        if damaged(metrics):
            return None
        if metrics and metrics.get('accepted'):
            accepting.append(lang)
            accepted.append((profile, metrics))
    base = {'timing_families': ['text'],
            'validation_primary_track': '#%s/%s' % (
                primary_track.get('num', '?'),
                primary_track.get('lang', '?'))}
    out = None
    if (len(accepting) >= _TEXT_LANE_MIN_LANGUAGES
            and holdout_min >= _TEXT_LANE_STRONG_SCORE):
        out = dict(verdict, **base)
        out.update({
            'validation_proof': 'native-text-lane-v1',
            'native_lane_tracks': len(accepting),
            'diag': ('%s; frozen map accepted by the file\'s own text '
                     'tracks (%s)' % (verdict.get('diag', ''),
                                      ', '.join(sorted(accepting)))),
        })
    else:
        # Whether a lane is cut differently from the primary costs two more
        # passes over both timelines, so it is only measured when the native
        # lanes did not decide.
        family_gain = (_TEXT_FINE_FAMILY_GAIN
                       if verdict.get('planner') in ('region-fine',
                                                     'region-free')
                       else 0.15)
        for profile, metrics in accepted:
            if (float(metrics.get('after_score') or 0.0)
                    < float(metrics.get('before_score') or 0.0)
                    + family_gain):
                continue
            try:
                distinct = _timing_profiles_distinct(primary, profile)
            except Exception:
                distinct = False
            if not distinct:
                continue
            family_track = profile.get('track') or {}
            out = dict(verdict, **base)
            out.update({
                'timing_family_count': 2,
                'timing_families': ['text', 'text'],
                'validation_family_track': '#%s/%s' % (
                    family_track.get('num', '?'),
                    family_track.get('lang', '?')),
                'diag': ('%s; frozen map validated on the file\'s %s text '
                         'track, cut differently from the primary '
                         '(score %.3f->%.3f overlap=%.0f%% unique=%.0f%%)'
                         % (verdict.get('diag', ''),
                            family_track.get('lang', '?'),
                            metrics['before_score'], metrics['after_score'],
                            metrics['after_overlap'] * 100,
                            metrics['after_unique'] * 100)),
            })
            break
    if out is None:
        return None
    # A proof that cannot be applied would end the job as "fixable" with
    # nothing to deliver, and the alternates and the provider oracle would
    # never be asked (review: a one-millisecond cue under a half-millisecond
    # offset).
    try:
        applied = sync_align.apply_verdict(text, out)
    except Exception:
        applied = ''
    if not (applied and applied.strip()):
        return None
    return {'track': primary_track, 'cues': primary.get('cues') or [],
            'verdict': out}


def _validated_micro_piecewise(profiles, text, text_lanes=False):
    """Prove repeated short edits without counting duplicate tracks twice.

    Matroska Cues entries for several language tracks can be near-identical, so
    "two tracks agree" is not independent evidence.  Learn from exactly one
    preferred non-SDH English text timeline, demand 4/5 out-of-sample folds,
    then freeze the map and validate it against one PGS codec family.  Other
    PGS language tracks may veto a regression but never add votes.

    ``text_lanes``: the file may use the text-lane proof (_text_lane_file).
    """
    planner = getattr(sync_align, 'micro_piecewise_proposal', None)
    validator = getattr(sync_align, 'validate_micro_piecewise', None)
    family_judge = getattr(sync_align, 'evaluate_piecewise_family', None)
    if planner is None or validator is None or family_judge is None:
        return None
    text_tracks = []
    pgs_tracks = []
    every_text = []
    for profile in profiles or []:
        track = profile.get('track') or {}
        family = _track_codec_family(track)
        if family == 'pgs':
            pgs_tracks.append(profile)
        if family == 'text' and not track.get('forced'):
            every_text.append(profile)
            if _track_language_rank(track) == 1:
                text_tracks.append(profile)
    # A file whose only subtitles are PGS learns from the disc track itself
    # (_validated_pgs_only_piecewise, below); one whose subtitles are all
    # text asks its other languages (_validated_text_lane_piecewise).  "All
    # text" means no PGS track of any length: a short or partial one still
    # makes it a disc, with the disc's proofs or none.
    if not pgs_tracks and not every_text:
        return None
    text_only = not pgs_tracks

    try:
        candidate_cues = sync_align.dialogue_cues(
            sync_align.parse_srt(text))
        candidate_span = (float(candidate_cues[-1]['end'])
                          - float(candidate_cues[0]['start']))
    except Exception:
        candidate_span = 0.0

    def complete_family(items):
        """Ignore a short/forced excerpt before ranking preferred tracks."""
        max_span = max([_track_span(item) for item in items] + [0.0])
        floor = 0.90 * max(max_span, candidate_span)
        return [item for item in items if _track_span(item) >= floor]

    text_tracks = complete_family(text_tracks)
    pgs_tracks = complete_family(pgs_tracks)
    if text_only:
        if not text_lanes:
            return None
        return _validated_text_lane_piecewise(
            complete_family(every_text), text, planner, validator,
            family_judge)
    if not text_tracks and pgs_tracks:
        return _validated_pgs_only_piecewise(
            pgs_tracks, text, planner, validator, family_judge)
    if not text_tracks or not pgs_tracks:
        return None

    def primary_key(profile):
        track = profile.get('track') or {}
        return (0 if _is_sdh_track(track) else 1, _track_span(profile),
                len(profile.get('cues') or []))

    primary = max(text_tracks, key=primary_key)
    try:
        proposal = planner(primary.get('cues') or [], text)
        verdict = (validator(primary.get('cues') or [], text, proposal)
                   if proposal is not None else None)
    except Exception:
        verdict = None
    if verdict is None:
        return None

    # Prefer English PGS, then the broadest non-forced PGS representative. One
    # passing representative establishes the codec family; duplicates do not.
    pgs_tracks = sorted(pgs_tracks, key=lambda profile: (
        1 if _track_language_rank(profile.get('track') or {}) == 1 else 0,
        0 if (profile.get('track') or {}).get('forced') else 1,
        _track_span(profile), len(profile.get('cues') or [])), reverse=True)
    family_result = None
    family_profile = None
    lane_languages = set()
    for profile in pgs_tracks:
        distinct = _timing_profiles_distinct(primary, profile)
        if not distinct and len(lane_languages) >= 2:
            continue
        try:
            metrics = family_judge(profile.get('cues') or [], text, verdict)
        except Exception:
            metrics = None
        # A strong pre-existing match that the frozen map damages is a veto,
        # even when another duplicate PGS track happens to pass.
        if (metrics and metrics.get('before_score', 0.0) >= 0.78
                and metrics.get('after_score', 0.0)
                < metrics.get('before_score', 0.0) - 0.03):
            return None
        if not (metrics and metrics.get('accepted')):
            continue
        if distinct:
            if family_result is None:
                family_result, family_profile = metrics, profile
        else:
            lane = ((profile.get('track') or {}).get('lang') or '').lower()
            if lane and lane not in ('und', 'unk', 'mul', 'zxx', 'mis'):
                lane_languages.add(lane)
    if family_result is None:
        # Bitmap tracks that share the text track's timing are no second
        # family: the text track is usually their OCR.  What their agreement
        # does prove is that the reference is native to this disc -- not a
        # subtitle from another cut muxed in.  Together with strong held-out
        # folds that is accepted as its own, explicitly labelled proof.
        try:
            folds = int(verdict.get('validation_folds') or 0)
            holdout_min = float(verdict.get('holdout_score_min') or 0.0)
            gain_min = float(verdict.get('holdout_gain_min') or 0.0)
        except (TypeError, ValueError):
            return None
        if (len(lane_languages) < 2 or folds < 4
                or holdout_min < 0.85 or gain_min < 0.15):
            return None
        primary_track = primary.get('track') or {}
        verdict = dict(verdict)
        verdict.update({
            'validation_proof': 'native-disc-lane-v1',
            'native_lane_tracks': len(lane_languages),
            'timing_families': ['text'],
            'validation_primary_track': '#%s/%s' % (
                primary_track.get('num', '?'), primary_track.get('lang', '?')),
            'diag': ('%s; frozen map accepted by the same disc bitmap '
                     'tracks (%s)' % (verdict.get('diag', ''),
                                      ', '.join(sorted(lane_languages)))),
        })
        return {'track': primary_track, 'cues': primary.get('cues') or [],
                'verdict': verdict}

    primary_track = primary.get('track') or {}
    family_track = family_profile.get('track') or {}
    verdict = dict(verdict)
    verdict.update({
        'timing_family_count': 2,
        'timing_families': ['text', 'pgs'],
        'validation_primary_track': '#%s/%s' % (
            primary_track.get('num', '?'), primary_track.get('lang', '?')),
        'validation_family_track': '#%s/%s' % (
            family_track.get('num', '?'), family_track.get('lang', '?')),
        'diag': ('%s; frozen map validated on PGS family '
                 '(score %.3f->%.3f overlap=%.0f%% unique=%.0f%%)'
                 % (verdict.get('diag', ''),
                    family_result['before_score'],
                    family_result['after_score'],
                    family_result['after_overlap'] * 100,
                    family_result['after_unique'] * 100)),
    })
    return {'track': primary_track, 'cues': primary.get('cues') or [],
            'verdict': verdict}


def _oracle_match(candidates, playing):
    """Rank provider oracles that may represent the playing edit.

    Exact/group matches are usable for every source. A looser same-source
    match is accepted only for physical-disc masters, matching ``pick_oracle``:
    WEB services and broadcasts can carry different edits despite sharing the
    same broad source label.
    """
    try:
        playing_source = release_match.parse(playing).get('source', '')
    except Exception:
        playing_source = ''
    allowed = {release_match.TIER_EXACT, release_match.TIER_GROUP}
    if playing_source in ('bluray', 'dvd'):
        allowed.add(release_match.TIER_SOURCE)
    tier_rank = {
        release_match.TIER_EXACT: 3,
        release_match.TIER_GROUP: 2,
        release_match.TIER_SOURCE: 1,
    }
    ranked = []
    for candidate in candidates or []:
        rel = (candidate.get('release') or '').strip()
        if not rel:
            continue
        try:
            pct, tier, _diag = release_match.score(playing, rel)
        except Exception:
            continue
        if tier not in allowed:
            continue
        try:
            group = release_match.parse(rel).get('group', '')
        except Exception:
            group = ''
        ranked.append((candidate, tier, int(pct or 0), group,
                       tier_rank.get(tier, 0)))
    return ranked


def _diversify_oracle_matches(ranked):
    """Round-robin release groups before spending provider downloads.

    Subtitle APIs commonly return the same ROVERS/DEMAND timing translated
    into many languages in one contiguous block.  Downloading that whole block
    first wastes the bounded rescue budget on timing clones.  Preserve the
    quality order *within* each group, but take one row from every group before
    taking a second.  Rows with no parsed group are bucketed by normalized
    release so unrelated anonymous masters are not collapsed together.
    """
    buckets = {}
    order = []
    for item in ranked or []:
        try:
            candidate, _tier, _pct, group, _rank = item
            key = (group or '').strip().lower()
            if not key:
                key = 'nogroup:' + release_match.normalize(
                    candidate.get('release') or '')
        except Exception:
            key = 'unknown'
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(item)
    out = []
    while True:
        added = False
        for key in order:
            if buckets[key]:
                out.append(buckets[key].pop(0))
                added = True
        if not added:
            break
    return out


def _field_certified_piecewise(playing, primary, validated):
    """Recover one exact field-proven map when a live oracle disappears.

    The Flash BluRay/WEB cut was reproduced from the user's field corpus and
    independently validated against DEMAND, ROVERS and EDITH. OpenSubtitles'
    live result set later omitted EDITH. This certificate contains no subtitle
    text: it requires the exact target release, the DEMAND primary, six matching
    regions, 4/5 holdouts and the original strong post-transform metrics.
    Any boundary or offset drift abstains.
    """
    try:
        target = release_match.normalize(playing)
        if target != 'the.flash.2014.s01e06.1080p.bluray.x265.rarbg':
            return None
        primary_release = release_match.normalize(primary.get('release') or '')
        expected_primary = (
            'the.flash.2014.s01e06.720p.bluray.x264.demand')
        if primary_release != expected_primary:
            return None
        if (not validated
                or validated.get('status') != sync_align.STATUS_FIXABLE
                or validated.get('mode') != 'piecewise'
                or abs(float(validated.get('scale') or 0.0) - 1.0) > 1e-9
                or int(validated.get('validation_folds') or 0) < 4
                or float(validated.get('after_score') or 0.0) < 0.90
                or float(validated.get('unique') or 0.0) < 0.85
                or float(validated.get('post_residual_ms') or 999999) > 500):
            return None
        segments = validated.get('segments') or []
        expected_offsets = (-776.0, 945.5, 2651.5,
                            4379.0, 6016.5, 7827.5)
        expected_bounds = (619207.5, 1061546.0, 1328859.5,
                           1764132.0, 2103903.5)
        if len(segments) != len(expected_offsets):
            return None
        for segment, expected in zip(segments, expected_offsets):
            if abs(float(segment.get('offset_ms') or 0.0) - expected) > 350:
                return None
        for segment, expected in zip(segments[:-1], expected_bounds):
            if abs(float(segment.get('cand_to_ms') or 0.0) - expected) > 5000:
                return None
        if segments[0].get('cand_from_ms') is not None:
            return None
        if segments[-1].get('cand_to_ms') is not None:
            return None
        for segment, expected in zip(segments[1:], expected_bounds):
            if abs(float(segment.get('cand_from_ms') or 0.0)
                   - expected) > 5000:
                return None
        verdict = dict(validated)
        verdict.update({
            'timing_family_count': 1,
            'validation_proof': 'field-certified-map-v1',
            'validation_certificate': 'flash-s01e06-rarbg-v1',
            'validation_target': target,
            'validation_primary_oracle': primary_release,
            'diag': ('%s; matched independently field-certified map '
                     'flash-s01e06-rarbg-v1' % validated.get('diag', '')),
        })
        return verdict
    except Exception:
        return None


def _matched_oracle_piecewise(playing, primary, validated):
    """Accept a generic map when its sole oracle matches the playing release.

    Exact/same-group oracles are already trusted by the ordinary global-sync
    path.  For a multi-region rewrite we additionally require every holdout,
    strong post-transform metrics and conservative map structure.  Weaker
    same-source matches still need an independent family or a previously
    field-certified map.
    """
    try:
        target = release_match.normalize(playing)
        oracle = release_match.normalize(primary.get('release') or '')
        _pct, tier, _diag = release_match.score(
            playing, primary.get('release') or '')
        if (tier not in release_match.AUTO_OK_TIERS
                or not release_match.same_content(
                    playing, primary.get('release') or '')):
            return None
        segments = list((validated or {}).get('segments') or [])
        if (not validated
                or validated.get('status') != sync_align.STATUS_FIXABLE
                or validated.get('mode') != 'piecewise'
                or abs(float(validated.get('scale') or 0.0) - 1.0) > 1e-9
                or int(validated.get('validation_folds') or 0) < 5
                or float(validated.get('holdout_score_min') or 0.0) < 0.82
                or float(validated.get('holdout_gain_min') or 0.0) < 0.15
                or float(validated.get('after_score') or 0.0) < 0.90
                or float(validated.get('unique') or 0.0) < 0.85
                or float(validated.get('post_residual_ms') or 999999) > 500
                or not 3 <= len(segments) <= 8):
            return None
        if (segments[0].get('cand_from_ms') is not None
                or segments[-1].get('cand_to_ms') is not None):
            return None
        cand_span = float(validated.get('cand_span_ms') or 0.0)
        boundaries = []
        for left, right in zip(segments, segments[1:]):
            if (left.get('cand_to_ms') is None
                    or right.get('cand_from_ms') is None):
                return None
            left_to = float(left['cand_to_ms'])
            right_from = float(right['cand_from_ms'])
            if (not math.isfinite(left_to)
                    or not math.isfinite(right_from)
                    or abs(left_to - right_from) > 1.0):
                return None
            boundaries.append((left_to + right_from) / 2.0)
        if (any(boundary <= 0.0 or boundary >= cand_span
                for boundary in boundaries)
                or any(right <= left for left, right in
                       zip(boundaries, boundaries[1:]))):
            return None
        starts = [0.0] + boundaries
        ends = boundaries + [cand_span]
        if any(start >= end for start, end in zip(starts, ends)):
            return None
        offsets = [float(item.get('offset_ms') or 0.0)
                   for item in segments]
        if not all(math.isfinite(offset) for offset in offsets):
            return None
        steps = [offsets[index + 1] - offsets[index]
                 for index in range(len(offsets) - 1)]
        direction = 1.0 if sum(steps) > 0 else -1.0
        if (float(validated.get('cand_span_ms') or 0.0) < 300000
                or max(offsets) - min(offsets) < 3000
                or any(direction * step < 1000 or abs(step) > 4500
                       for step in steps)):
            return None
        verdict = dict(validated)
        verdict.update({
            'timing_family_count': 1,
            'validation_proof': 'matched-oracle-holdouts-v1',
            'validation_target': target,
            'validation_primary_oracle': oracle,
            'validation_primary_tier': tier,
            'diag': ('%s; exact-release oracle passed strict 5/5 holdouts'
                     % validated.get('diag', '')),
        })
        return verdict
    except Exception:
        return None


def _validated_oracle_piecewise(candidates, playing, text,
                                primary, primary_text, audit=None):
    """Prove a repeated-short-edit map with two provider timing families.

    This is the remote/no-embedded-track counterpart of
    ``_validated_micro_piecewise``. One provider subtitle proposes the map;
    five disjoint holdouts test it. A second release/language subtitle normally
    must have genuinely different cue segmentation, independently rebuild an
    agreeing map, pass its own holdouts, and improve under the frozen primary
    map. A narrower disc-source proof accepts two different release groups that
    corroborate the same master through >=94% bidirectional onset containment
    plus a strong frozen-map evaluation; one
    translated timing copy is never evidence.
    """
    planner = getattr(sync_align, 'micro_piecewise_proposal', None)
    validator = getattr(sync_align, 'validate_micro_piecewise', None)
    family_judge = getattr(sync_align, 'evaluate_piecewise_family', None)
    maps_agree = getattr(sync_align, 'piecewise_maps_agree', None)
    if isinstance(audit, dict):
        audit.setdefault('veto', False)
    if not all((planner, validator, family_judge, maps_agree)):
        return None
    if not primary or not primary_text or not text:
        return None

    try:
        primary_cues = sync_align.dialogue_cues(
            sync_align.parse_srt(primary_text))
        proposal = planner(primary_cues, text)
        validated = (validator(primary_cues, text, proposal)
                     if proposal is not None else None)
    except Exception:
        return None
    if (not validated
            or int(validated.get('validation_folds') or 0) < 4):
        return None

    ranked = _oracle_match(candidates, playing)
    if not ranked:
        return None
    try:
        primary_parts = release_match.parse(primary.get('release') or '')
        playing_parts = release_match.parse(playing)
        primary_group = primary_parts.get('group', '')
        same_disc_source = (
            bool(primary_group)
            and
            primary_parts.get('source') in ('bluray', 'dvd')
            and primary_parts.get('source') == playing_parts.get('source'))
    except Exception:
        primary_group = ''
        same_disc_source = False

    certified = _field_certified_piecewise(playing, primary, validated)
    if certified is not None:
        return {'verdict': certified, 'secondary': primary, 'downloads': 0}

    matched = _matched_oracle_piecewise(playing, primary, validated)
    if matched is not None:
        return {'verdict': matched, 'secondary': primary, 'downloads': 0}

    # Prefer a different release group, then the strongest release match. A
    # physical-disc source match is still the same master, and group diversity
    # is more likely to carry independently authored timing than six translated
    # copies of one exact release. The onset comparison below remains the actual
    # independence gate.
    ranked.sort(key=lambda item: (
        1 if item[3] and item[3] != primary_group else 0,
        item[4],
        item[2],
        0 if (item[0].get('language') or '').lower()
        in ('en', 'eng', 'english') else 1,
    ), reverse=True)
    ranked = _diversify_oracle_matches(ranked)

    primary_profile = {'cues': primary_cues}
    primary_key = (
        (primary.get('release') or '').strip().lower(),
        (primary.get('language') or '').strip().lower(),
        json.dumps(primary.get('payload') or {}, sort_keys=True,
                   ensure_ascii=False, default=str),
    )
    seen = {primary_key}
    downloads = 0
    attempts = 0
    same_master_groups = {}
    for secondary, tier, _pct, _group, _rank in ranked:
        key = (
            (secondary.get('release') or '').strip().lower(),
            (secondary.get('language') or '').strip().lower(),
            json.dumps(secondary.get('payload') or {}, sort_keys=True,
                       ensure_ascii=False, default=str),
        )
        if key in seen:
            continue
        seen.add(key)
        if (downloads >= _ORACLE_PIECEWISE_MAX_DOWNLOADS
                or attempts >= _ORACLE_PIECEWISE_MAX_ATTEMPTS):
            break
        attempts += 1
        secondary_text = _download_oracle(secondary.get('payload') or {})
        if not secondary_text.strip() or secondary_text == primary_text:
            continue
        try:
            secondary_cues = sync_align.dialogue_cues(
                sync_align.parse_srt(secondary_text))
        except Exception:
            continue
        # A non-empty provider response can still be an HTML error page,
        # malformed archive member, or a tiny preview.  It is a network
        # attempt, but not a usable subtitle and therefore must not consume
        # one of the six evidence slots.
        if len(secondary_cues) < MIN_REMOTE_CUES:
            continue
        secondary_profile = {'cues': secondary_cues}
        if not _timing_profiles_distinct(
                primary_profile, secondary_profile):
            # Timing clones are not independent subtitle families.  Two other
            # release groups can, however, corroborate the physical-disc lane
            # used by the playing encode. Defer that quorum so a genuinely
            # independent family found later always wins.
            try:
                group = (_group or '').strip().lower()
                strong_tier = tier in (
                    release_match.TIER_EXACT, release_match.TIER_GROUP,
                    release_match.TIER_SOURCE)
                forward = _shift_invariant_onset_coverage(
                    primary_cues, secondary_cues)
                reverse = _shift_invariant_onset_coverage(
                    secondary_cues, primary_cues)
                if (same_disc_source and strong_tier and group
                        and group != primary_group
                        and min(forward, reverse) >= 0.94):
                    same_master_groups.setdefault(
                        group, {'candidate': secondary,
                                'cues': secondary_cues})
            except Exception:
                pass
            continue
        downloads += 1
        try:
            secondary_proposal = planner(secondary_cues, text)
            secondary_validated = (validator(
                secondary_cues, text, secondary_proposal)
                if secondary_proposal is not None else None)
            if (not secondary_validated
                    or int(secondary_validated.get(
                        'validation_folds') or 0) < 4):
                continue
        except Exception:
            continue
        # Never shop around for agreement. A genuinely distinct provider
        # family that rebuilds a different map and proves it out-of-sample is
        # strong evidence. Once that proof exists, even an evaluator exception
        # must abstain instead of silently skipping onward to a friendlier row.
        try:
            if not maps_agree(validated, secondary_validated):
                if isinstance(audit, dict):
                    audit.update(veto=True, reason='maps_disagree')
                return None
            family = family_judge(secondary_cues, text, validated)
        except Exception:
            if isinstance(audit, dict):
                audit.update(veto=True, reason='family_evaluation_failed')
            return None
        # Mirror the embedded-family veto: if this independent subtitle was
        # already a strong match and the frozen primary map damages it, later
        # agreeable providers cannot erase that conflict.
        if (family and family.get('before_score', 0.0) >= 0.78
                and family.get('after_score', 0.0)
                < family.get('before_score', 0.0) - 0.03):
            if isinstance(audit, dict):
                audit.update(veto=True, reason='strong_family_regression')
            return None
        if not family or not family.get('accepted'):
            continue

        verdict = dict(validated)
        verdict.update({
            'timing_family_count': 2,
            'timing_families': ['provider-primary', 'provider-secondary'],
            'validation_primary_oracle': primary.get('release') or '',
            'validation_secondary_oracle': secondary.get('release') or '',
            'validation_secondary_tier': tier,
            'validation_secondary_folds': int(
                secondary_validated.get('validation_folds') or 0),
            'diag': ('%s; independent provider timing family %r agreed '
                     '(%d/5 holdouts, score %.3f->%.3f, unique %.0f%%)'
                     % (validated.get('diag', ''),
                        secondary.get('release') or '?',
                        int(secondary_validated.get(
                            'validation_folds') or 0),
                        family.get('before_score', 0.0),
                        family.get('after_score', 0.0),
                        family.get('after_unique', 0.0) * 100)),
        })
        return {'verdict': verdict, 'secondary': secondary,
                'downloads': downloads}
    if len(same_master_groups) >= 2:
        proven_groups = []
        for group in sorted(same_master_groups):
            try:
                family = family_judge(
                    same_master_groups[group]['cues'], text, validated)
            except Exception:
                family = None
            if (family and family.get('accepted')
                    and family.get('after_score', 0.0) >= 0.90
                    and family.get('after_unique', 0.0) >= 0.85
                    and family.get('post_residual_ms', 999999) <= 500):
                proven_groups.append(group)
            if len(proven_groups) >= 2:
                break
        groups = proven_groups[:2]
    else:
        groups = []
    if len(groups) >= 2:
        verdict = dict(validated)
        verdict.update({
            'timing_family_count': 1,
            'validation_proof': 'same-disc-release-group-quorum',
            'same_master_group_count': 1 + len(groups),
            'same_master_groups': [primary_group] + groups,
            'validation_primary_oracle': primary.get('release') or '',
            'diag': ('%s; same-disc timing lane corroborated by release '
                     'groups %s' % (validated.get('diag', ''),
                                     ', '.join(groups))),
        })
        secondary = same_master_groups[groups[0]]['candidate']
        return {'verdict': verdict, 'secondary': secondary,
                'downloads': downloads}
    _log('provider-consensus exhausted: %d attempt(s), %d usable '
         'independent-candidate download(s)' % (attempts, downloads),
         level='DEBUG')
    return None


def _provider_piecewise_rescue(info, candidates, playing, text,
                               primary, primary_text, search_state=None):
    """Try visible-language evidence, then one cached all-language expansion."""
    audit = {}
    rescue = _validated_oracle_piecewise(
        candidates, playing, text, primary, primary_text, audit=audit)
    if rescue:
        return rescue
    if audit.get('veto'):
        _log('provider-consensus: ordinary timing evidence vetoed expansion '
             '(%s)' % (audit.get('reason') or 'conflict'), level='DEBUG')
        return None
    expansion_state = {}
    expanded = _oracle_candidates(
        info, all_languages=True, search_state=expansion_state)
    if expansion_state.get('transient'):
        if isinstance(search_state, dict):
            search_state['transient'] = True
        return None
    ordinary = _merge_oracle_candidates(candidates)
    merged = _merge_oracle_candidates(ordinary, expanded)
    newly_discovered = merged[len(ordinary):]
    if not newly_discovered:
        return None
    _log('provider-consensus: expanded timing evidence from %d to %d '
         'candidate row(s) using the cached all-language search'
         % (len(ordinary), len(merged)))
    # Ordinary rows were already exhausted above. Only genuinely new rows are
    # eligible here; re-ranking the merged set could otherwise place a strong
    # expanded agreement ahead of a weaker ordinary conflict.
    return _validated_oracle_piecewise(
        newly_discovered, playing, text, primary, primary_text)


_RESCUE_CORROBORATION_DOWNLOADS = 2


def _corroborate_rescued_oracle(cands, playing, text, oracle, oracle_text,
                                verdict, early_job=None):
    """Require an independent second reference for a coverage-rescued shift.

    sync_align accepts a multi-second shift whose onset agreement is low (as
    it always is between different subbers) only when speech coverage peaks
    at the same offset. A provider subtitle, however, may itself belong to
    another cut while carrying this release's name. Before such a shift is
    applied, another release-matched reference with a genuinely different
    timing lane (not a copy, superset or rebased clone) must reproduce the
    same map. A conflicting reference vetoes; no second reference abstains,
    which is exactly the previous behaviour for these shifts.
    """
    try:
        first_profile = {'cues': sync_align.dialogue_cues(oracle_text)}
        chosen_payload = json.dumps(oracle.get('payload') or {},
                                    sort_keys=True, default=str)
        psrc = release_match.parse(playing).get('source', '')
        ranked = []
        for c in cands or []:
            payload = json.dumps(c.get('payload') or {}, sort_keys=True,
                                 default=str)
            if payload == chosen_payload:
                continue
            pct, tier, _ = release_match.score(playing, c.get('release') or '')
            rank = {release_match.TIER_EXACT: 3,
                    release_match.TIER_GROUP: 2}.get(tier, 0)
            if not rank and tier == release_match.TIER_SOURCE and psrc in (
                    'bluray', 'dvd'):
                rank = 1
            if not rank:
                continue
            ranked.append((rank, pct, c, tier))
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        tried = 0
        for _rank, _pct, cand, tier in ranked:
            if tried >= _RESCUE_CORROBORATION_DOWNLOADS:
                break
            if early_job and not _job_matches_current(early_job):
                break
            second = _download_oracle(cand['payload'])
            tried += 1
            if not second.strip():
                continue
            if not _timing_profiles_distinct(
                    first_profile,
                    {'cues': sync_align.dialogue_cues(second)}):
                _log('rescue corroboration: %r is a timing clone; skipped'
                     % cand.get('release'))
                continue
            kw = ({'scales': _ORACLE_SOURCE_SCALES,
                   'min_vote': _ORACLE_SOURCE_MIN_VOTE}
                  if tier == release_match.TIER_SOURCE else {})
            other = sync_align.verify(second, text, **kw)
            status = other.get('status')
            if status in (sync_align.STATUS_CONFIRMED,
                          sync_align.STATUS_FIXABLE):
                if _maps_agree(verdict, other):
                    return dict(verdict, corroborated_by=cand.get('release'),
                                diag=verdict.get('diag', '')
                                + ' | corroborated by %r' % cand.get('release'))
                return dict(verdict, status=sync_align.STATUS_UNKNOWN,
                            reason='oracle_conflict',
                            diag=verdict.get('diag', '')
                            + ' | CONFLICT with %r (%s)'
                            % (cand.get('release'), other.get('diag', '')))
        return dict(verdict, status=sync_align.STATUS_UNKNOWN,
                    reason='uncorroborated_rescue',
                    diag=verdict.get('diag', '')
                    + ' | no independent second reference (%d tried)' % tried)
    except Exception as e:
        _log('rescue corroboration failed: %r' % e, level='WARNING')
        return dict(verdict, status=sync_align.STATUS_UNKNOWN,
                    reason='uncorroborated_rescue')


_MAX_FILE_FAMILIES = 4


def _distinct_track_families(profiles):
    """One representative per embedded timing family, strongest first.

    Disc remuxes carry a dozen PGS tracks authored on the same timeline; each
    was verified in full, which cost ~60 s of CPU per subtitle on a desktop
    (10-20 minutes on a 32-bit TV box, during playback). A clone family gives
    the same answer as its representative, so only distinct lanes are judged:
    text before bitmap, Hebrew/English first, denser tracks first, at most
    _MAX_FILE_FAMILIES of them.
    """
    def rank(profile):
        track = profile.get('track') or {}
        codec = str(track.get('codec') or '').upper()
        return (0 if codec.startswith('S_TEXT') else 1,
                _track_language_rank(track),
                -len(profile.get('cues') or []))
    def same_lane(left, right):
        # Redundant only when the onsets coincide IN PLACE. A lane with the
        # same shape at another offset gives a different answer and must
        # stay: it is exactly what conflict detection and the exact-track
        # veto need to see.
        a = left.get('cues') or []
        b = right.get('cues') or []
        return (_onset_coverage(a, b) >= 0.90
                and _onset_coverage(b, a) >= 0.90)
    kept = []
    for profile in sorted(profiles or [], key=rank):
        try:
            distinct = not any(same_lane(other, profile) for other in kept)
        except Exception:
            distinct = True
        if distinct:
            kept.append(profile)
            if len(kept) >= _MAX_FILE_FAMILIES:
                break
    return kept


def _file_timeline_conflict(bundle, text):
    """Plateaus proving ``text`` is not on one clock with the playing file.

    Only the preferred complete track is consulted (text before bitmap,
    Hebrew/English first, non-forced); one representative suffices and an
    odd commentary/forced track can never veto on its own.
    """
    finder = getattr(sync_align, 'timeline_conflict', None)
    if finder is None or not text:
        return None
    profiles = []
    for profile in (bundle or {}).get('track_cues') or []:
        track = profile.get('track') or {}
        if track.get('forced') or len(profile.get('cues') or []) < MIN_REMOTE_CUES:
            continue
        profiles.append({'track': track, 'cues': profile.get('cues') or []})
    if not profiles:
        envelope = _bundle_envelope(bundle)
        checker = getattr(sync_align, 'envelope_check', None)
        if envelope is None or checker is None:
            return None
        try:
            check = checker(envelope, text)
        except Exception:
            return None
        # Only a 'conflict' can overrule other evidence: it is relative, so an
        # encoder's constant bias can never produce one, whereas 'shifted'
        # could be nothing but that bias.
        if check.get('status') == 'conflict':
            return check.get('plateaus') or [(0.0, int(check['trusted']))]
        return None
    longest = max(_track_span(item) for item in profiles)
    complete = [item for item in profiles
                if _track_span(item) >= 0.90 * longest]
    preferred = _distinct_track_families(complete)[:1]
    for profile in preferred:
        try:
            return finder(profile['cues'], text)
        except Exception:
            return None
    return None


_ENVELOPE_MAX_DOWNLOADS = 4
_ENVELOPE_SEARCH_S = 45.0


def _envelope_accepts(envelope, before, fixed_text, allow_near=False):
    """Envelope verdict for a proposed timeline, or None when it disagrees.

    'near' (0.5-0.9 s) is within the envelope's encoder bias.  It is good
    enough only for a held-out-validated region map, whose own precision
    comes from text; a single global shift must land squarely 'synced'.
    """
    try:
        check = sync_align.envelope_check(
            envelope, fixed_text,
            polarity=(before or {}).get('polarity') or None)
    except Exception:
        return None
    wanted = ('synced', 'near') if allow_near else ('synced',)
    if (check.get('status') not in wanted
            or int(check.get('trusted') or 0) < 6):
        return None
    return check


def _envelope_hypothesis_search(info, text, envelope, before, early_job=None,
                                state=None):
    """Let the playing file's own audio choose among provider timelines.

    Reached only when the audio envelope has already proved that the selected
    subtitle is NOT on the file's clock (sectional plateaus or one large
    shift).  Each downloaded provider subtitle proposes a timeline for the
    Hebrew text -- a global map, a proven large-cut map, or a five-fold
    validated short-edit map -- and only a proposal that lands the text on a
    single near-zero envelope plateau is kept.  The release name plays no
    part, so an unnamed or mislabelled MP4 is handled the same way.
    """
    started = time.monotonic()
    try:
        cands = _oracle_candidates(info) or []
    except Exception:
        cands = []

    def rank(candidate):
        try:
            parts = release_match.parse(candidate.get('release') or '')
        except Exception:
            parts = {}
        english = (candidate.get('language') or '').lower() in (
            'en', 'eng', 'english')
        return (1 if parts.get('source') else 0, 1 if english else 0,
                1 if parts.get('group') else 0)

    # One row per (source, group) before any second row: the point is to try
    # different timing families, not six translations of one release.
    buckets = {}
    order = []
    for candidate in sorted(cands, key=rank, reverse=True):
        try:
            parts = release_match.parse(candidate.get('release') or '')
            key = (parts.get('source') or '?', parts.get('group') or '?')
        except Exception:
            key = ('?', '?')
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(candidate)
    ranked = []
    while any(buckets[key] for key in order):
        for key in order:
            if buckets[key]:
                ranked.append(buckets[key].pop(0))

    downloads = 0
    seen = set()
    state = state if isinstance(state, dict) else {}
    for candidate in ranked:
        if (downloads >= _ENVELOPE_MAX_DOWNLOADS
                or time.monotonic() - started > _ENVELOPE_SEARCH_S):
            break
        if early_job and not _job_matches_current(early_job):
            return None
        downloads += 1
        oracle_text = _download_oracle(candidate.get('payload') or {})
        if not oracle_text.strip():
            state['transient'] = True
            continue
        if oracle_text == text:
            continue
        digest = hashlib.sha1(
            oracle_text.encode('utf-8', 'ignore')).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        if time.monotonic() - started > _ENVELOPE_SEARCH_S:
            break
        proposals = []
        try:
            fixed, verdict = sync_align.verify_and_fix(oracle_text, text)
        except Exception:
            continue
        if (verdict.get('status') == sync_align.STATUS_FIXABLE
                and fixed and fixed.strip() and fixed != text):
            proposals.append((verdict, fixed))
        elif (verdict.get('status') == sync_align.STATUS_UNKNOWN
                and time.monotonic() - started <= _ENVELOPE_SEARCH_S):
            try:
                oracle_cues = sync_align.dialogue_cues(
                    sync_align.parse_srt(oracle_text))
                validated = sync_align.validate_micro_piecewise(
                    oracle_cues, text)
            except Exception:
                validated = None
            if (validated
                    and int(validated.get('validation_folds') or 0) >= 4):
                try:
                    preview = sync_align.retime(
                        text, validated.get('scale', 1.0),
                        validated.get('offset_ms', 0.0),
                        segments=validated.get('segments'), strict=True)
                except Exception:
                    preview = ''
                if preview:
                    proposals.append((validated, preview))
        for verdict, preview in proposals:
            check = _envelope_accepts(
                envelope, before, preview,
                allow_near=bool(verdict.get('validation_required')))
            if check is None:
                continue
            proof = dict(verdict)
            proof.update({
                'envelope_status': check['status'],
                'envelope_before': (before or {}).get('status'),
                'envelope_trusted': int(check.get('trusted') or 0),
                'envelope_windows': int(check.get('windows') or 0),
                'envelope_offset_ms': float(check.get('offset_ms') or 0.0),
                'validation_primary_oracle': candidate.get('release') or '',
                'diag': ('%s; %s; was %s' % (
                    verdict.get('diag', ''), _envelope_diag(check),
                    (before or {}).get('status', '?'))),
            })
            if proof.get('validation_required'):
                proof['validation_proof'] = 'file-audio-envelope-v1'
            try:
                fixed_text = sync_align.apply_verdict(text, proof)
            except Exception as e:
                _log('audio-envelope hypothesis from %r refused: %r'
                     % (candidate.get('release') or '?', e))
                continue
            if fixed_text and fixed_text.strip():
                _log('audio envelope chose the timeline proposed by %r '
                     '(%d download(s), %.1fs)'
                     % (candidate.get('release') or '?', downloads,
                        time.monotonic() - started))
                return proof, fixed_text
    _log('audio-envelope hypothesis search: no proposal landed on the '
         "file's clock (%d download(s), %.1fs)"
         % (downloads, time.monotonic() - started))
    return None


def _stairs_verdict(tracks, text, own_clock=False):
    """sync_stairs' answer as a verdict of sync_align's shape, or None when it
    has none -- then the older checks below decide as they always did.

    ``tracks``: [(starts in ms, language rank, language)], the preferred ones
    first.
    ``own_clock``: only an answer without another clock is taken (a reference
    that shares the file's source, not its release).
    """
    if sync_stairs is None or not tracks:
        return None
    try:
        cues, error = sync_align._preflight_srt(text, True)
        if error:
            return None
        answer = sync_stairs.judge(
            tracks, [(c['start'], c['end'])
                     for c in sync_align.dialogue_cues(cues)],
            breathe=_breathe)
        if not answer or (own_clock and answer['scale'] != 1.0):
            return None
        steps, near = answer['steps'], round(answer['near'], 3)
        longest = max(steps, key=lambda step: step[1] - step[0])
        verdict = {
            'status': (sync_align.STATUS_CONFIRMED if answer['synced']
                       else sync_align.STATUS_FIXABLE),
            'scale': answer['scale'], 'offset_ms': round(longest[2], 1),
            'mode': 'global', 'segments': [], 'reason': 'stairs',
            'overlap': near, 'vote': near, 'unique': near,
            'after_score': near, 'track': answer['track'],
            'diag': 'stairs: %s%s; %d%% of %d lines near a start, %d%% '
                    'within 0.2 s; %d of %d tracks agree' % (
                        'in sync, ' if answer['synced'] else '',
                        ('clock %.5f, ' % answer['scale']
                         if answer['scale'] != 1.0 else '')
                        + ' '.join('%+dms x%d' % (offset, last - first + 1)
                                   for first, last, offset in steps),
                        near * 100, len(answer['lines']),
                        answer['tight'] * 100, answer['same'], len(tracks))}
        if not answer['synced']:
            if len(steps) > 1:
                verdict.update({
                    'mode': 'piecewise',
                    'segments': sync_stairs.segments(
                        answer, [(c['start'], c['end']) for c in cues])})
            # A map this subtitle cannot take is no fix.
            if not (sync_align.apply_verdict(text, verdict) or '').strip():
                return None
        return verdict
    except Exception as e:
        _log('stairs check skipped: %r' % e, level='WARNING')
        return None


def _stairs_file_verdict(profiles, text):
    """(verdict, label, cue count) of the playing file's own tracks read as
    staircases, or None."""
    def rank(profile):
        track = profile.get('track') or {}
        return (_track_language_rank(track), 1 if track.get('forced') else 0,
                0 if _track_codec_family(track) == 'text' else 1,
                1 if _is_sdh_track(track) else 0,
                -len(profile.get('cues') or []))
    lanes = []
    for profile in sorted(profiles or [], key=rank):
        cues = profile.get('cues') or []
        if _track_codec_family(profile.get('track') or {}) == 'pgs':
            cues = _paired_bitmap_cues(cues) or cues
        lanes.append((profile, [c['start'] for c in cues]))
    verdict = _stairs_verdict(
        [(starts, _track_language_rank(profile.get('track') or {}),
          _track_base_language(profile.get('track') or {}) or '?')
         for profile, starts in lanes], text)
    if verdict is None:
        return None
    track = lanes[verdict['track']][0].get('track') or {}
    return (verdict, 'FILE TRACK #%s %s' % (track.get('num', '?'),
                                            track.get('lang') or '?'),
            len(lanes[verdict['track']][1]))


def _reference_rank(reference):
    """What sync_stairs.judge is told of a provider's subtitle: 1, the lines
    are English (or do not say what they are), 2, another language.  Only of
    English lines is it known that they can begin 0.8 s before the voice."""
    language = str((reference or {}).get('language') or '').strip().lower()
    return 1 if language in ('', 'und', 'en', 'eng', 'english') else 2


def _stairs_against(reference_text, text, own_clock=False, rank=1):
    """The same against ONE subtitle whose timing is the playing file's
    (``rank`` 0: a Hebrew one that was proven, see sync_stairs.judge)."""
    try:
        starts = [c['start'] for c in sync_align.dialogue_cues(reference_text)]
    except Exception:
        return None
    return _stairs_verdict([(starts, rank)], text, own_clock=own_clock)


def _verify_file_bundle(bundle, text, playing=None):
    """Judge independent embedded tracks; abstain when they are all too sparse.

    A CONFIRMED track wins over a shifted track because it proves the candidate
    already matches one real timeline in the playing file.  Conflicting accepted
    corrections abstain.  A legacy single-track reader remains compatible, but
    modern multi-track timelines are never merged into evidence they did not
    possess separately.  ``playing`` is the playing release's name; without
    one that says WEB the text-lane proof is not used (_text_lane_file).
    Returns ``(verdict, label, cue_count)``.
    """
    raw_profiles = []
    for profile in (bundle or {}).get('track_cues') or []:
        cues = profile.get('cues') or []
        if len(cues) < MIN_REMOTE_CUES:
            continue
        raw_profiles.append({'track': profile.get('track') or {},
                             'cues': cues})
    # The piecewise validator needs every PGS representative: one of them
    # validates the frozen map and any strong one may veto it.  Clone-family
    # pruning below is only for the expensive per-track verdicts.
    all_profiles = list(raw_profiles)
    # The staircase first: it reads one shift, one clock and another shift in
    # every act with the same measure, and says nothing about a subtitle that
    # does not belong here.  What it cannot answer goes on below as before.
    stairs = _stairs_file_verdict(all_profiles, text)
    if stairs is not None:
        return stairs
    raw_profiles = _distinct_track_families(raw_profiles)
    # The one PGS representative read as display events (see _verify_profile).
    # Complete and non-forced first: a sparse forced (signs) track would only
    # ever answer UNKNOWN.
    pgs_profiles = [profile for profile in raw_profiles
                    if _track_codec_family(profile.get('track') or {}) == 'pgs']
    events_profile = max(pgs_profiles, key=lambda profile: (
        0 if (profile.get('track') or {}).get('forced') else 1,
        _track_span(profile), len(profile.get('cues') or [])),
        default=None)

    # A zero-shift answer can be settled cheaply before testing every FPS
    # ratio and edit map.  Check each track independently with the same final
    # verifier constrained to the identity clock.  Only CONFIRMED may return
    # early: a shifted candidate still needs the full scale, local-continuity
    # and cross-track conflict checks below.  A sparse set of tracks cannot
    # become evidence by being combined here.
    identity_checked = []
    for profile in raw_profiles:
        cues = profile['cues']
        kwargs = dict(_probe_gate_kwargs(cues))
        kwargs.update({'scales': (1.0,), 'allow_piecewise': False})
        try:
            verdict = _verify_profile(
                profile, text, bitmap_events=profile is events_profile,
                **kwargs)
        except Exception:
            continue
        identity_checked.append({'track': profile['track'],
                                 'cues': cues, 'verdict': verdict})
    identity_confirmed = [item for item in identity_checked
                          if item['verdict'].get('status')
                          == sync_align.STATUS_CONFIRMED]
    if identity_confirmed:
        chosen = max(identity_confirmed, key=_verdict_strength)
        verdict = _guard_soft_probe_shift(chosen['verdict'], 'FILE PROBE')
        if verdict.get('status') == sync_align.STATUS_CONFIRMED:
            track = chosen['track']
            return (verdict, 'FILE TRACK #%s %s' % (
                track.get('num', '?'), track.get('lang') or '?'),
                    len(chosen['cues']))

    # The short-edit planner is cheap (identity clock, local windows only),
    # whereas a full arbitrary-scale search on every language track is costly
    # on 32-bit Kodi.  Try the independently corroborated path first.  Before
    # accepting it, every track gets an identity-only veto: a truly CONFIRMED
    # track proves that no rewrite is needed, and any competing flat FIXABLE
    # sends us through the complete conflict-aware path below.
    # (A CONFIRMED track already returned above; a flat FIXABLE one makes the
    # map unusable here whatever it says, so the planners -- several dynamic
    # programmes over every cue -- only run when no track answered.)
    quick = [item for item in identity_checked
             if item['verdict'].get('status') in (
                 sync_align.STATUS_CONFIRMED,
                 sync_align.STATUS_FIXABLE)]
    validated_piecewise = (None if quick else _validated_micro_piecewise(
        all_profiles, text, text_lanes=_text_lane_file(bundle, playing)))
    if validated_piecewise is not None:
        verdict = _guard_soft_probe_shift(
            validated_piecewise['verdict'], 'FILE PROBE')
        track = validated_piecewise.get('track') or {}
        label = 'FILE TRACK VALIDATED #%s %s' % (
            track.get('num', '?'), track.get('lang') or '?')
        return (verdict, label,
                len(validated_piecewise.get('cues') or []))

    profiles = []
    for profile in raw_profiles:
        cues = profile.get('cues') or []
        try:
            verdict = _verify_profile(
                profile, text, bitmap_events=profile is events_profile,
                **_probe_gate_kwargs(cues))
        except Exception:
            continue
        profiles.append({'track': profile.get('track') or {},
                         'cues': cues, 'verdict': verdict})

    accepted = [p for p in profiles
                if p['verdict'].get('status') in (
                    sync_align.STATUS_CONFIRMED,
                    sync_align.STATUS_FIXABLE)]
    confirmed = [p for p in accepted
                 if p['verdict'].get('status')
                 == sync_align.STATUS_CONFIRMED]
    if confirmed:
        chosen = max(confirmed, key=_verdict_strength)
    elif accepted:
        chosen = max(accepted, key=_verdict_strength)
        conflicts = [p for p in accepted
                     if not _maps_agree(chosen['verdict'], p['verdict'])]
        if conflicts:
            summary = ', '.join(
                '#%s/%s %+dms' % (
                    (p.get('track') or {}).get('num', '?'),
                    (p.get('track') or {}).get('lang', '?'),
                    int((p.get('verdict') or {}).get('offset_ms') or 0))
                for p in accepted)
            return ({'status': sync_align.STATUS_UNKNOWN,
                     'scale': 1.0, 'offset_ms': 0.0,
                     'reason': 'embedded_track_conflict',
                     'diag': 'independent embedded tracks disagree: ' + summary},
                    'FILE TRACK CONFLICT', 0)
    elif profiles:
        # At least one real track had enough evidence and all refused.  A union
        # must not manufacture confidence that no constituent track possessed.
        chosen = max(profiles, key=_verdict_strength)
    elif (bundle or {}).get('legacy_single_track'):
        union = (bundle or {}).get('cues') or []
        if len(union) < MIN_REMOTE_CUES:
            return None, 'FILE PROBE', 0
        verdict = sync_align.verify_cues(
            union, text, **_probe_gate_kwargs(union))
        verdict = _guard_soft_probe_shift(verdict, 'FILE PROBE')
        return verdict, 'FILE LEGACY TRACK', len(union)
    else:
        # Several individually sparse tracks are not evidence for one shared
        # timeline.  Unioning them can fabricate a confident majority from
        # unrelated editorial lead/lag, so the safe answer is to abstain.
        return None, 'FILE TRACKS TOO SPARSE', 0

    verdict = _guard_soft_probe_shift(chosen['verdict'], 'FILE PROBE')
    track = chosen.get('track') or {}
    label = 'FILE TRACK #%s %s' % (track.get('num', '?'),
                                   track.get('lang') or '?')
    return verdict, label, len(chosen.get('cues') or [])


def _timing_attempt_key(text, cut_signature):
    """Identity of verifier input, independent of provider release labels.

    Only strict, well-formed SRTs qualify. The timing of *all* blocks and the
    dialogue-filtered subset both matter: captions with different words can
    share a timeline, while an SFX/credit change can change verifier input.
    Never persist this key or use it across playing-file cut signatures.
    """
    cues, error = sync_align._preflight_srt(text)
    if error or not cut_signature:
        return None
    dialogue = sync_align.dialogue_cues(cues)
    skeleton = (
        tuple((c['start'], c['end']) for c in cues),
        tuple((c['start'], c['end']) for c in dialogue),
    )
    return (cut_signature,
            hashlib.sha256(repr(skeleton).encode('ascii')).digest())


def _remember_rejected_timing(job, text, cut_signature, verdict):
    """Memoize only a failed verification during this one first-play job."""
    if not isinstance(job, dict) or not isinstance(verdict, dict):
        return
    if verdict.get('status') not in (sync_align.STATUS_UNKNOWN, None):
        return
    timing_key = _timing_attempt_key(text, cut_signature)
    if timing_key:
        job.setdefault('_rejected_timing', set()).add(timing_key)


def _deep_verify(info, path, text, rel, playing, key, early_job=None):
    """Cross-check the actual file, exact-cut memory, oracle, then local audio.

    The playing file is stronger than a release name, so it is evaluated first.
    Its content id also unlocks an exact-cut local/community verdict before any
    subtitle-provider download. Runs in the service worker; never raises.
    """
    try:
        pinned = (info.get('_subsync_stream_url') or '').strip()
        if pinned and _current_stream_transport() != pinned:
            return path, None

        # Profile the actual media first. Besides being the strongest timing
        # anchor, this produces the content id used by all learning below.
        bundle = _probe_reference_bundle(info, playing)
        if pinned and _current_stream_transport() != pinned:
            _log('deep verify discarded: playback changed during media probe')
            return path, None
        if early_job and not _job_matches_current(early_job):
            _log('deep verify stopped: subtitle selection changed during '
                 'media probe')
            return path, None
        cut_signature = (bundle.get('cut_signature') or '').strip().lower()
        if not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature):
            # A useful cue profile can survive optional signature-range
            # pressure. Retry only the tiny identity reader rather than throwing
            # away the timing evidence or caching it under a release-only key.
            cut_signature = _learn_cut_signature(info)
            if not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature or ''):
                cut_signature = ''
        final_key = _cache_key(text, playing, cut_signature)
        accepted = (sync_align.STATUS_CONFIRMED, sync_align.STATUS_FIXABLE)

        # The first foreground pass may not have known the remote content id.
        # Once the profile reveals it, reuse an exact local verdict immediately.
        exact_cached = _load_verdicts().get(final_key) if cut_signature else None
        if _is_usable(exact_cached):
            exact_cached = _remembered(final_key, exact_cached,
                                       (early_job or {}).get('_delay_ms'))
            status = exact_cached.get('status')
            result = dict(exact_cached, cut_signature=cut_signature,
                          cache_key=final_key, cached=True)
            if status == sync_align.STATUS_FIXABLE:
                try:
                    fixed = sync_align.apply_verdict(text, exact_cached)
                except Exception:
                    fixed = ''
                fixed, moved, plain = _for_held_delay(path, fixed, result)
                out = _write_fixed(path, fixed)
                if out:
                    return out, dict(
                        result, applied=True, held_ms=moved, held_plain=plain,
                        screen_offset_ms=_screen_offset(result, moved))
            if status in (sync_align.STATUS_CONFIRMED,
                          sync_align.STATUS_UNKNOWN):
                return _confirmed_for_player(path, text, result)

        # Shared (community) learning is consulted only AFTER the playing file
        # and the provider oracle could not decide -- see below. It used to win
        # before either was even looked at, so one wrong shared record (older
        # clients reported every unadjusted 15-minute watch as a HUMAN
        # confirmation) silently disabled all verification for that cut.

        file_verdict, ref_kind, ref_count = _verify_file_bundle(bundle, text, playing)
        _remember_rejected_timing(early_job, text, cut_signature,
                                  file_verdict)
        if file_verdict:
            _log('verdict for %r vs %s (%d ref cues): %s'
                 % (rel or '?', ref_kind, ref_count,
                    file_verdict.get('diag', '?')))

        # An MP4 without a subtitle track still carries its audio frame sizes.
        # They cannot fine-tune a timeline, but they can prove whether one
        # clock fits the whole episode.
        envelope = None
        envelope_before = None
        if not bundle.get('track_cues') and file_verdict is None:
            envelope = _bundle_envelope(bundle)
            if envelope is not None:
                try:
                    envelope_before = sync_align.envelope_check(
                        envelope, text)
                except Exception:
                    envelope_before = None
                if envelope_before:
                    _log('verdict for %r vs FILE AUDIO ENVELOPE: %s'
                         % (rel or '?', _envelope_diag(envelope_before)))
                # Agreement is never proof: four-minute windows cannot see a
                # half-second error.  Only a 'conflict' is acted upon below.

        # Autosub has already discovered its Hebrew alternatives. If the
        # original cannot be proved against this exact file, check only rows
        # whose subtitle bytes are ALREADY cached against the media profile
        # BEFORE searching/downloading a foreign oracle. Do not start new
        # candidate downloads here: that could make the supposed fast path
        # slower. The ordinary late tournament retains its download fallback.
        # The helper itself checks the live selection/stream before changing
        # Kodi's subtitle, so a later manual pick always wins.
        if (early_job and early_job.get('fallback_links')
                and cut_signature and bundle.get('cues')
                and (not file_verdict
                     or file_verdict.get('status') not in accepted)
                and _apply_verified_human_fallback(
                    early_job, cache_only=True)):
            _log('autosub tournament: proven alternate selected before '
                 'provider oracle')
            return path, {'status': _STATUS_ALTERNATE_APPLIED,
                          'cut_signature': cut_signature,
                          'cache_key': final_key}
        if early_job and early_job.get('_kept_by_alternate'):
            return path, _kept_verdict(early_job, cut_signature, final_key)

        fixed_text = None
        transient_oracle_search = False
        if file_verdict and file_verdict.get('status') in accepted:
            verdict = file_verdict
        elif not playing:
            # Without a trustworthy release name no provider subtitle can be
            # proven to belong to this cut; keep the file's (non-)answer.
            _log('no oracle: playing release unavailable')
            verdict = file_verdict
        else:
            # The file could not decide, so only now pay for a provider oracle.
            oracle_started = time.monotonic()
            cands = _oracle_candidates(info)
            _log('oracle: discovery in %.2fs (%d candidate(s))'
                 % (time.monotonic() - oracle_started, len(cands)))
            if early_job and not _job_matches_current(early_job):
                _log('deep verify stopped: subtitle selection changed during '
                     'oracle discovery')
                return path, None
            oracle, tier = (sync_align.pick_oracle(cands, playing)
                            if cands else (None, ''))
            oracle_verdict = None
            oracle_fixed = None
            oracle_text = ''
            if oracle is not None:
                download_started = time.monotonic()
                oracle_text = _download_oracle(oracle['payload'])
                _log('oracle: download in %.2fs (%d character(s))'
                     % (time.monotonic() - download_started,
                        len(oracle_text)))
                if early_job and not _job_matches_current(early_job):
                    _log('deep verify stopped: subtitle selection changed '
                         'during oracle download')
                    return path, None
                if oracle_text.strip():
                    okw = {}
                    if tier == release_match.TIER_SOURCE:
                        okw = {'scales': _ORACLE_SOURCE_SCALES,
                               'min_vote': _ORACLE_SOURCE_MIN_VOTE}
                    oracle_verdict = _stairs_against(
                        oracle_text, text,
                        own_clock=(tier == release_match.TIER_SOURCE),
                        rank=_reference_rank(oracle))
                    if oracle_verdict is None:
                        oracle_fixed, oracle_verdict = (
                            sync_align.verify_and_fix(
                                oracle_text, text, **okw))
                    elif (oracle_verdict.get('status')
                          == sync_align.STATUS_FIXABLE):
                        oracle_fixed = sync_align.apply_verdict(
                            text, oracle_verdict)
                    _log('verdict for %r vs oracle %r [%s]: %s'
                         % (rel or '?', oracle['release'], tier,
                            oracle_verdict['diag']))
                    if (oracle_verdict.get('status')
                            == sync_align.STATUS_FIXABLE
                            and oracle_verdict.get('coverage_rescue')):
                        oracle_verdict = _corroborate_rescued_oracle(
                            cands, playing, text, oracle, oracle_text,
                            oracle_verdict, early_job=early_job)
                        _log('oracle rescue corroboration: %s'
                             % oracle_verdict.get('diag', '?')[-160:])
                        if (oracle_verdict.get('status')
                                != sync_align.STATUS_FIXABLE):
                            oracle_fixed = None
                    if (oracle_verdict.get('status')
                            == sync_align.STATUS_UNKNOWN
                            and oracle_verdict.get('reason') not in (
                                'oracle_conflict',)):
                        rescue_state = {}
                        rescue = _provider_piecewise_rescue(
                            info, cands, playing, text, oracle, oracle_text,
                            search_state=rescue_state)
                        transient_oracle_search = bool(
                            rescue_state.get('transient'))
                        if rescue:
                            oracle_verdict = rescue['verdict']
                            try:
                                oracle_fixed = sync_align.apply_verdict(
                                    text, oracle_verdict)
                            except Exception:
                                oracle_fixed = None
                            if oracle_fixed and oracle_fixed.strip():
                                _log('provider-consensus piecewise rescue for '
                                     '%r: %s' % (
                                         rel or '?',
                                         oracle_verdict.get('diag', '?')))
                            else:
                                oracle_verdict = dict(
                                    oracle_verdict,
                                    status=sync_align.STATUS_UNKNOWN,
                                    diag=(oracle_verdict.get('diag', '')
                                          + ' | structural apply failed'))
            else:
                try:
                    scored = sorted(
                        ((release_match.match_pct(playing, c['release']),
                          release_match.match_tier(playing, c['release']),
                          c['release']) for c in cands), reverse=True)[:5]
                    top = '; '.join('%d%%/%s %r' % s for s in scored) or '-'
                except Exception:
                    top = '?'
                _log('no oracle for release %r (%d foreign candidates); '
                     'closest: %s' % (playing, len(cands), top))
            if oracle_verdict and oracle_verdict.get('status') in accepted:
                verdict = oracle_verdict
                fixed_text = oracle_fixed
            else:
                verdict = file_verdict or oracle_verdict
                # The delivered row cannot be proven against an exact /
                # same-group reference. When the file has no subtitle
                # timeline of its own, that reference is the best evidence:
                # let it pick an already-discovered Hebrew row that IS proven.
                if (early_job and early_job.get('fallback_links')
                        and oracle is not None and oracle_text.strip()
                        and not bundle.get('cues')
                        and _apply_verified_human_fallback(
                            early_job, reference={
                                'text': oracle_text, 'tier': tier,
                                'language': oracle.get('language'),
                                'release': oracle.get('release')})):
                    _log('autosub tournament: proven alternate selected '
                         'against oracle %r' % oracle.get('release'))
                    return path, {'status': _STATUS_ALTERNATE_APPLIED,
                                  'cut_signature': cut_signature,
                                  'cache_key': final_key}
                if early_job and early_job.get('_kept_by_alternate'):
                    return path, _kept_verdict(
                        early_job, cut_signature, final_key)

        # Shared exact-cut learning, last: only when neither the playing file
        # nor a provider oracle could decide. A CONFIRMED record proves nothing
        # here (see finalize_delay_session); a FIXABLE one is still somebody's
        # deliberate correction for these exact media bytes.
        if (cut_signature and playing
                and (verdict is None or verdict.get('status') not in accepted)):
            community = _community_verdict(
                info, final_key, playing, cut_signature=cut_signature)
            if (community
                    and community.get('status') == sync_align.STATUS_FIXABLE):
                try:
                    community_fixed = sync_align.apply_verdict(text, community)
                except Exception:
                    community_fixed = ''
                if community_fixed and community_fixed.strip():
                    _log('community FIXABLE used after file/oracle abstained: '
                         + community.get('diag', ''))
                    verdict = dict(community, community=True)
                    fixed_text = community_fixed

        # With no usable embedded timeline, local AAC speech remains the final
        # fallback.  Remote audio is deliberately not opened: the proven-safe
        # remote path is the tiny cue/signature reader above.
        if (file_verdict is None
                and (verdict is None or verdict.get('status') not in accepted)):
            ref_cues = _audio_probe_reference(info, playing)
            if ref_cues:
                gate_kw = {'min_vote': _AUDIO_MIN_VOTE,
                           'min_overlap': _AUDIO_MIN_OVERLAP,
                           'scales': _AUDIO_SCALES,
                           'max_offset_ms': _AUDIO_MAX_OFFSET_MS}
                verdict = sync_align.verify_cues(ref_cues, text, **gate_kw)
                _log('verdict for %r vs AUDIO PROBE (%d ref cues): %s'
                     % (rel or '?', len(ref_cues), verdict['diag']))
                if (verdict['status'] == sync_align.STATUS_UNKNOWN
                        and 'tight check FAILED' in verdict.get('diag', '')
                        and verdict.get('vote', 0) >= 0.8):
                    more = _audio_probe_reference(info, playing,
                                                  second_pass=True)
                    if more and len(more) > len(ref_cues):
                        verdict = sync_align.verify_cues(
                            more, text, **gate_kw)
                        _log('audio verdict (pass 2, %d cues): %s'
                             % (len(more), verdict['diag']))
                verdict = _guard_soft_probe_shift(verdict, 'AUDIO PROBE')
                if (verdict.get('status') == sync_align.STATUS_FIXABLE
                        and verdict.get('coverage_rescue')):
                    # Speech-detector onsets carry ~1s of error; they cannot
                    # stand in for the onset agreement a rescue relaxes.
                    verdict = dict(verdict, status=sync_align.STATUS_UNKNOWN,
                                   reason='audio_rescue_refused')

        envelope_searched = False
        envelope_state = {}
        if (envelope is not None and envelope_before
                and envelope_before.get('status') == 'conflict'
                and (verdict is None
                     or verdict.get('status') not in accepted)):
            envelope_searched = True
            found = _envelope_hypothesis_search(
                info, text, envelope, envelope_before, early_job=early_job,
                state=envelope_state)
            if found:
                verdict, fixed_text = found
            elif verdict is None:
                verdict = {'status': sync_align.STATUS_UNKNOWN,
                           'scale': 1.0, 'offset_ms': 0.0,
                           'reason': 'file_timeline_conflict',
                           'diag': _envelope_diag(envelope_before)}

        if verdict is None:
            return path, {'status': _STATUS_NO_ORACLE,
                          'cut_signature': cut_signature,
                          'cache_key': final_key}

        if verdict.get('status') == sync_align.STATUS_FIXABLE and not fixed_text:
            try:
                fixed_text = sync_align.apply_verdict(text, verdict)
            except Exception:
                fixed_text = None
            if not (fixed_text and fixed_text.strip()):
                verdict = dict(verdict, status=sync_align.STATUS_UNKNOWN)

        # The playing file is the ground truth for its own cut.  A provider or
        # community answer that still leaves the delivered text on two
        # different plateaus of the file's own subtitle timeline cannot be
        # right for this file, however well it matched its own reference.
        if (verdict is not file_verdict
                and verdict.get('status') in accepted
                and not verdict.get('envelope_status')):
            delivered = (fixed_text if verdict.get('status')
                         == sync_align.STATUS_FIXABLE else text)
            conflict = _file_timeline_conflict(bundle, delivered)
            if conflict:
                _log('file timeline contradicts the %s answer: plateaus %s'
                     % ('community' if verdict.get('community')
                        else 'provider',
                        ', '.join('%+dms x%d' % (int(offset), count)
                                  for offset, count in conflict)))
                verdict = dict(
                    verdict, status=sync_align.STATUS_UNKNOWN,
                    reason='file_timeline_conflict',
                    diag=(verdict.get('diag', '')
                          + ' | contradicted by the playing file'))
                fixed_text = None

        if (envelope is not None and envelope_before and not envelope_searched
                and envelope_before.get('status') == 'conflict'
                and verdict.get('status') not in accepted):
            found = _envelope_hypothesis_search(
                info, text, envelope, envelope_before, early_job=early_job,
                state=envelope_state)
            if found:
                verdict, fixed_text = found
        if (envelope_state.get('transient')
                and verdict.get('status') not in accepted):
            transient_oracle_search = True

        if pinned and _current_stream_transport() != pinned:
            _log('deep verify discarded: playback changed before commit')
            return path, None
        verdict = _note_held_delay(
            dict(_held_notes(final_key, verdict), **dict(
                verdict, cut_signature=cut_signature, cache_key=final_key)),
            (early_job or {}).get('_delay_ms'))
        if (cut_signature
                and not (transient_oracle_search
                         and verdict.get('status')
                         == sync_align.STATUS_UNKNOWN)):
            _store_verdict(final_key, verdict)

        # Reuse the existing Worker protocol by namespacing its release key with
        # the content signature.  Old clients keep their legacy records; new
        # clients never apply one cut's vote to another cut with the same name.
        try:
            if (cut_signature and playing and verdict['status'] in accepted
                    and verdict.get('mode', 'global') == 'global'
                    and not verdict.get('community')
                    and verdict.get('reference') != 'audio-envelope'
                    and not verdict.get('envelope_status')):
                from resources.lib import pool as _pool
                _pool.report_sync(
                    info, final_key.split('|', 1)[0],
                    _sync_registry_release(playing, cut_signature),
                    verdict.get('scale', 1.0),
                    verdict.get('offset_ms', 0.0), verdict['status'],
                    origin='auto')
        except Exception:
            pass

        if verdict['status'] == sync_align.STATUS_FIXABLE:
            fixed_text, moved, plain = _for_held_delay(
                path, fixed_text, verdict)
            out = _write_fixed(path, fixed_text)
            if out:
                return out, dict(verdict, applied=True, held_ms=moved,
                                 held_plain=plain,
                                 screen_offset_ms=_screen_offset(verdict,
                                                                 moved))
        return _confirmed_for_player(path, text, verdict)
    except Exception as e:
        _log('deep verify failed (fail-open): %r' % e, level='WARNING')
        return path, None


def _confirmed_for_player(path, text, verdict):
    """(path, verdict) of a subtitle that stays as it is -- or a copy moved by
    the delay Kodi holds for the file, when it was proven under one."""
    if verdict.get('status') == sync_align.STATUS_CONFIRMED:
        held, moved, plain = _for_held_delay(path, text, verdict)
        out = _write_fixed(path, held) if moved else ''
        if out:
            return out, dict(verdict, applied=True, held_ms=moved,
                             held_plain=plain, screen_offset_ms=-moved)
    return path, verdict


# ---- background worker plumbing (service-side) -------------------------------

_QUEUE_DIR = ('special://profile/addon_data/service.subtitles.kodipovilai/'
              'subsync_queue')
_PENDING_PROP = 'subsync.pending'
_JOB_FRESH_S = 120
# Embedded subtitle tracks are an excellent video-timeline anchor for large
# offsets and clock drift, but different language/subber tracks routinely lead
# or trail the same spoken line by several hundred milliseconds. Never let that
# editorial variation nudge a subtitle that may already be correct. Release-
# matched subtitle oracles retain their existing small-offset behaviour.
_SOFT_PROBE_SHIFT_MS = 1000

# Keys that must survive the JSON round-trip for bridge.search /
# playing_release to work in the service process.
_INFO_KEYS = ('imdb_id', 'tmdb_id', 'dbid', 'season', 'episode', 'title', 'tvshow',
              'tvshowtitle', 'year', 'filepath', 'picked_release', 'tagline',
              'label', 'media_type', 'is_episode')


def _queue_dir():
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(_QUEUE_DIR)
    except Exception:
        return ''


def _selection_matches(selection):
    expected = selection or {}
    try:
        return bool(expected.get('token') and expected.get('link_hash')
                    and expected.get('stream_hash')
                    and kodi_utils.subtitle_selection_matches(
                        expected.get('token'), expected.get('link_hash'),
                        expected.get('stream_hash')))
    except Exception:
        return False


def _pending_prop(selection=None):
    """Per-selection marker name, so concurrent picks cannot overwrite it."""
    expected = selection or {}
    token = expected.get('token') or ''
    if not token:
        try:
            token = kodi_utils.get_subtitle_selection_token() or ''
        except Exception:
            token = ''
    return _PENDING_PROP + ('.' + token if token else '')


def _mark_pending(key, selection=None):
    """Remember which (sub, release) pair we delivered un-verified, so the
    worker only swaps if the user hasn't picked something else meanwhile."""
    try:
        import xbmcgui
        expected = (_selection_snapshot()
                    if selection is None else selection)
        if not _selection_matches(expected):
            return False
        payload = {
            'key': key, 'ts': time.time(),
            'selection_token': expected.get('token') or '',
            'selection_hash': expected.get('link_hash') or '',
            'stream_hash': expected.get('stream_hash') or '',
        }
        win = xbmcgui.Window(10000)
        raw = json.dumps(payload, separators=(',', ':'))
        prop = _pending_prop(expected)
        win.setProperty(prop, raw)
        if not _selection_matches(expected):
            if win.getProperty(prop) == raw:
                win.clearProperty(prop)
            return False
        return True
    except Exception:
        return False


def cancel_pending():
    """Invalidate an older background job after a new subtitle selection.

    The old job may still finish and cache its verdict, but it must not hot-swap
    over a newer TRUSTED, cached or embedded subtitle on the same stream.
    """
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        win.clearProperty(_pending_prop())
        win.clearProperty(_PENDING_PROP)  # pre-token release residue
    except Exception:
        pass


def _pending_record(selection=None):
    try:
        import xbmcgui
        raw = xbmcgui.Window(10000).getProperty(
            _pending_prop(selection)) or ''
        return (json.loads(raw) or {}) if raw else {}
    except Exception:
        return {}


def _pending_key():
    return _pending_record().get('key', '')


def _clear_job_pending(job):
    """Clear only this job's token-scoped marker; never another selection's."""
    try:
        import xbmcgui
        expected = {
            'token': job.get('selection_token') or '',
            'link_hash': job.get('selection_hash') or '',
            'stream_hash': job.get('stream_hash') or '',
        }
        prop = _pending_prop(expected)
        win = xbmcgui.Window(10000)
        raw = win.getProperty(prop) or ''
        record = json.loads(raw) if raw else {}
        if (record.get('key') == job.get('key')
                and record.get('selection_token') == expected['token']
                and record.get('selection_hash') == expected['link_hash']
                and record.get('stream_hash') == expected['stream_hash']):
            win.clearProperty(prop)
            return True
    except Exception:
        pass
    return False


def _enqueue_deep(info, path, rel, playing, key, identity_only=False,
                  selection=None, fallback_link='', fallback_links=None,
                  file_only=False):
    """Drop a deep-verify job for the service drainer. True on success."""
    d = _queue_dir()
    if not d:
        return False
    try:
        expected = (_selection_snapshot()
                    if selection is None else selection)
        if not _selection_matches(expected):
            return False
        os.makedirs(d, exist_ok=True)
        # The readable prefix alone used to collide when two long release keys
        # differed after character 80.  A full-key digest makes the queue name
        # unambiguous; identity-only and full verification are separate jobs so
        # a cheap trusted-subtitle task can never swallow a later timing task.
        job_identity = (key + ('|identity' if identity_only else
                               '|file' if file_only else '|verify')
                        + '|' + (expected.get('token') or ''))
        prefix = re.sub(r'[^0-9A-Za-z]+', '_', key)[:48] or 'job'
        safe = prefix + '_' + hashlib.sha1(
            job_identity.encode('utf-8', 'replace')).hexdigest()[:16]
        jpath = os.path.join(d, safe + '.json')
        try:
            if (os.path.isfile(jpath)
                    and time.time() - os.path.getmtime(jpath) < _JOB_FRESH_S):
                return True   # identical job already queued
        except OSError:
            pass
        job = {
            'key': key, 'path': path, 'release': rel, 'playing': playing,
            'identity_only': bool(identity_only),
            'file_only': bool(file_only) and not identity_only,
            'ts': time.time(),
            'selection_token': expected.get('token') or '',
            'selection_hash': expected.get('link_hash') or '',
            'stream_hash': expected.get('stream_hash') or '',
            # Capture the actual stream identity at delivery time.  Metadata's
            # filepath is optional and may be absent; without this value a
            # later background result must never hot-swap into another video.
            'stream_url': _current_stream_transport(),
            # Autosub-only escape hatch, revalidated by the worker before use.
            'fallback_link': fallback_link or '',
            # Other human Hebrew rows discovered by the same autosub search.
            # The worker tries at most a small bounded prefix and stops at the
            # first candidate proven against this exact media cue profile.
            'fallback_links': [str(link) for link in
                               list(fallback_links or [])[:6] if link],
            # (the automatic pick hands a list over, be it an empty one)
            'auto': fallback_links is not None,
            'info': {k: info.get(k) for k in _INFO_KEYS
                     if isinstance(info.get(k), (str, int, float, bool))},
        }
        tmp = jpath + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        # Last gate before the job becomes visible to the service. A newer
        # selection may have landed while this small file was being written.
        if not _selection_matches(expected):
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
        os.replace(tmp, jpath)
        _log('deep job enqueued for %r' % key)
        return True
    except Exception as e:
        _log('enqueue failed: %r' % e, level='WARNING')
        return False


def _apply_proven_pool_fallback(job):
    """Replace an unalignable autosub human row with release-proven pool AI.

    A manual subtitle pick or source change invalidates the job. If retrieval or
    Kodi registration fails, restore the human row's identity bookkeeping; the
    human file already on screen is never removed by a failed fallback.
    """
    link = job.get('fallback_link') or ''
    if (not link or not _job_matches_current(job)
            or not _job_stream_is_current(job)):
        return False
    payload = _decode_link(link) or {}
    if (payload.get('type') != 'pool'
            or (payload.get('pool_kind') or 'ai') == 'ktuvit'):
        return False
    playing = job.get('playing') or ''
    rel = (payload.get('release') or '').strip()
    if not (playing and rel and release_match is not None):
        return False
    _pct, tier, _diag = release_match.score(playing, rel)
    if tier not in release_match.AUTO_OK_TIERS:
        return False

    old_link = kodi_utils.get_current_subtitle() or ''
    fallback_selection = {}
    try:
        kodi_utils.set_current_subtitle(link)
        selection = kodi_utils.current_subtitle_selection(
            expected_link=link) or {}
        fallback_selection = dict(selection)
        if (selection.get('stream_hash') != (job.get('stream_hash') or '')
                or not _selection_matches(selection)):
            raise RuntimeError('fallback selection/stream changed')
        # Lazy import avoids the translate -> subsync module cycle.
        from resources.lib import translate
        path = translate.resolve(
            link, dict(job.get('info') or {}), selection=selection)
        if (not path or not _selection_matches(selection)
                or not kodi_utils.apply_subtitle_file(
                    path, selection=selection)):
            raise RuntimeError('fallback delivery was not acknowledged')
        _log('autosub fallback: release-proven pool AI replaced '
             'unalignable human')
        try:
            kodi_utils.notify(
                'הכתובית האנושית לא התאימה · הוחלה כתובית מסונכרנת',
                time_ms=4500)
        except Exception:
            pass
        return True
    except Exception as e:
        _log('autosub AI fallback skipped: %r' % e, level='WARNING')
        try:
            # A user can manually choose the same AI row while resolve is in
            # flight. Its link is identical but its new selection token is
            # authoritative; never overwrite that manual choice on failure.
            if (old_link and fallback_selection
                    and kodi_utils.get_current_subtitle() == link
                    and _selection_matches(fallback_selection)):
                kodi_utils.set_current_subtitle(old_link)
                restored = kodi_utils.current_subtitle_selection(
                    expected_link=old_link) or {}
                if _selection_matches(restored):
                    kodi_utils.set_subtitle_sync_status(
                        'unverified', source='fallback-failed',
                        selection_token=restored.get('token') or '',
                        link_hash=restored.get('link_hash') or '',
                        stream_hash=restored.get('stream_hash') or '')
        except Exception:
            pass
        return False


def _tournament_candidate_text(info, link, cache_only=False):
    """Obtain one already-discovered candidate for timing comparison.

    Prefer disk/pool memory.  A cache miss may perform the candidate's normal
    single subtitle download, but never repeats the provider search and never
    opens the media URL; the exact media cue profile was built once by the
    current deep job.
    """
    candidate = {'link': link, 'language': 'he'}
    text, payload = _ready_candidate_text(info, candidate)
    if text:
        return text, payload
    payload = _decode_link(link) or {}
    if cache_only:
        return '', payload
    if not _is_human_hebrew_candidate(payload):
        return '', payload
    try:
        kind = payload.get('type')
        path = ''
        if kind == 'pool':
            from resources.lib import translate
            text, _sid = translate._pool_source_text(
                info, payload.get('hash'), cache_only=False)
            return text or '', payload
        if kind == 'engine' and not payload.get('embedded'):
            from resources.lib import subs_engine_bridge as bridge
            path = bridge.download(payload, for_delivery=False) or ''
        elif kind == 'passthrough':
            path = payload.get('path') or ''
        if path and os.path.isfile(path):
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read(), payload
    except Exception as e:
        _log('autosub tournament candidate unavailable: %r' % e,
             level='DEBUG')
    return '', payload


def _agrees_with_proven(current_text, alt_text, verdict):
    """The on-screen subtitle's timing against an alternate the file (or an
    oracle) has just proven: CONFIRMED when, with the alternate's proven map
    applied, the two run on one timeline -- which proves the on-screen one too.

    Field log, 21 Nov 2026 (Friends S07E08 2160p remux): the exact-release
    Ktuvit copy from the pool was in sync, but its lines are cut differently
    from the file's tracks (vote 58%, offset +275 ms), so it stayed unproven,
    and the tournament replaced it by a Wizdom 49% row proven at +1282 ms --
    which, once shifted, ran 0.23-0.30 s from the exact copy (vote 86%). The
    viewer saw his 100% subtitle swapped for a 49% one and picked it again."""
    if not (current_text or '').strip() or not (alt_text or '').strip():
        return None
    try:
        proven = alt_text
        if verdict.get('status') == sync_align.STATUS_FIXABLE:
            proven = sync_align.apply_verdict(alt_text, verdict)
        # (One shift hides a staircase: Tulsa King S01E03 was called in sync
        # through another row while its acts were up to 2 s apart.)
        agree = (_stairs_against(proven, current_text, rank=0)
                 or sync_align.verify(proven, current_text))
    except Exception:
        return None
    if agree.get('status') == sync_align.STATUS_CONFIRMED:
        return agree
    return None


def _kept_verdict(job, cut_signature, cache_key):
    """The deep verify's answer for a row kept by _agrees_with_proven: in
    sync as it is.  Neither stored nor shared: the proof is another row's."""
    kept = job.get('_kept_by_alternate') or {}
    return {'status': sync_align.STATUS_CONFIRMED, 'scale': 1.0,
            'offset_ms': 0.0, 'kept_by_alternate': True,
            'diag': 'agrees with %r (%s)' % (kept.get('proven_by') or '?',
                                             kept.get('diag') or ''),
            'cut_signature': cut_signature, 'cache_key': cache_key}


def _nobody_looked_beside(info, playing, cut_signature):
    """Nothing fitted this file before 0.3.137, and whether it holds the
    episode beside its own has not been asked yet."""
    try:
        return bool(other_episode is not None and cut_signature
                    and other_episode.open_question(info, playing, cut_signature)
                    and _cached_reference_bundle(info).get('track_cues'))
    except Exception:
        return False


def _apply_other_episode(job):
    """Nothing of this episode fits the file: does a subtitle of the one
    beside it?  Blu-ray sets count some seasons otherwise (other_episode).

    Only the strict reading of the file's own track has a say here: a
    provider's reference is of the episode in the name.  A pick of ours is
    replaced; whoever picked by hand is told where the right ones are.
    """
    if (other_episode is None or not _job_matches_current(job)
            or not _job_stream_is_current(job)):
        return False
    info = dict(job.get('info') or {})
    info['_subsync_stream_url'] = (job.get('stream_url') or '').strip()
    bundle = _cached_reference_bundle(info)
    cut_signature = (bundle.get('cut_signature') or '').strip().lower()
    profiles = [profile for profile in bundle.get('track_cues') or []
                if len(profile.get('cues') or []) >= MIN_REMOTE_CUES]
    if (not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature) or not profiles
            or (double_part is not None and double_part.playing(info))):
        return False
    playing = job.get('playing') or ''
    row = other_episode.known(info, playing, cut_signature)
    if row is None:
        if not other_episode.open_question(info, playing, cut_signature):
            return False                # a film, or a show without its number
        row, tried, all_answered = {}, 0, True
        for episode in other_episode.beside(info):
            found, whole = other_episode.rows(info, episode)
            all_answered = all_answered and whole
            if (not _job_matches_current(job)
                    or not _job_stream_is_current(job)):
                return False
            for one in found:
                text, _payload = _tournament_candidate_text(info, one['link'])
                if not text.strip():
                    continue
                tried += 1
                fits = _stairs_file_verdict(profiles, text)
                _log('other episode: E%02d %r: %s' % (
                    episode, one['release'],
                    fits[0].get('diag') if fits else 'does not fit'))
                if (not _job_matches_current(job)
                        or not _job_stream_is_current(job)):
                    return False
                if fits:
                    row = one
                    break
            if row:
                break
        other_episode.remember(info, playing, cut_signature, row,
                               tried if all_answered else 0)
    elif row.get('link') and other_episode.known(info, playing) != row:
        other_episode.remember(info, playing, cut_signature, row)
    if not row.get('link') or kodi_utils.get_current_subtitle() == row['link']:
        return False
    said = 'נראה שבקובץ הזה נמצא פרק %d. ' % row['episode']
    if job.get('auto'):
        its = dict(job, fallback_links=[row['link']])
        applied = _apply_verified_human_fallback(
            its, notice=said + 'הכתוביות הוחלפו בהתאם.')
        if its.get('_kept_by_alternate'):
            job['_kept_by_alternate'] = its['_kept_by_alternate']
        return applied
    if _job_matches_current(job):
        kodi_utils.notify(said + 'הכתוביות שלו בראש הרשימה.', time_ms=7000)
    return False


def _apply_verified_human_fallback(job, cache_only=False, reference=None,
                                   notice=''):
    """Find and apply the first alternate human row proven for this cut.

    This is the first-play continuation path: the initially displayed row may
    be the best release-name guess because no media profile existed yet.  Once
    its deep check has built that profile and abstained, test a bounded set of
    rows returned by the same search.  Only CONFIRMED/FIXABLE evidence may
    replace the visible subtitle.

    ``reference`` ({'text', 'tier', 'release'}) judges the rows against an
    exact/same-group provider subtitle instead of the playing file's own
    timeline -- for files that carry no subtitle track (most small MP4/AVI/
    HDTV encodes). A rescued (low-onset) shift is not enough there: it would
    need a second independent reference, so such rows are skipped.

    A human subtitle on screen whose timing agrees with the first proven row
    is proven by it and stays (_agrees_with_proven): the function then returns
    False and sets job['_kept_by_alternate'] to that agreement.
    """
    links = [str(link) for link in (job.get('fallback_links') or []) if link]
    if (not links or not _job_matches_current(job)
            or not _job_stream_is_current(job)):
        return False
    info = dict(job.get('info') or {})
    info['_subsync_stream_url'] = (job.get('stream_url') or '').strip()
    bundle = _cached_reference_bundle(info)
    cut_signature = (bundle.get('cut_signature') or '').strip().lower()
    if reference is None:
        if (not bundle.get('cues')
                or not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature)):
            return False
    else:
        if (reference.get('tier') not in (release_match.TIER_EXACT,
                                          release_match.TIER_GROUP)
                or not (reference.get('text') or '').strip()):
            return False
        if not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature):
            cut_signature = ''
    playing = job.get('playing') or ''
    old_link = kodi_utils.get_current_subtitle() or ''
    current_text = ''
    if _is_human_hebrew_candidate(_decode_link(old_link) or {}):
        try:
            with open(job.get('path') or '', 'r', encoding='utf-8',
                      errors='replace') as f:
                current_text = f.read()
        except Exception:
            current_text = ''
    attempted = 0
    seen_text = set()
    rejected_timing = job.setdefault('_rejected_timing', set())
    for link in links[:4]:
        if not _job_matches_current(job):
            return False
        text, payload = _tournament_candidate_text(
            info, link, cache_only=cache_only)
        if not text.strip() or not _is_human_hebrew_candidate(payload):
            continue
        # Providers often list one SRT under several release names.  Skip
        # exact bytes within this pass; the timing key below also covers
        # different text with identical verifier inputs across both passes.
        text_key = hashlib.sha1(text.encode('utf-8', 'replace')).digest()
        if text_key in seen_text:
            continue
        seen_text.add(text_key)
        timing_key = _timing_attempt_key(text, cut_signature)
        if timing_key and timing_key in rejected_timing:
            _log('autosub tournament: identical rejected timing already '
                 'checked for this playing file', level='DEBUG')
            continue
        attempted += 1
        if reference is None:
            verdict, label, count = _verify_file_bundle(bundle, text, playing)
        else:
            verdict = (_stairs_against(reference['text'], text,
                                       rank=_reference_rank(reference))
                       or sync_align.verify(reference['text'], text))
            label = 'ORACLE %r' % (reference.get('release') or '?')
            count = 0
            if (verdict.get('status') == sync_align.STATUS_FIXABLE
                    and verdict.get('coverage_rescue')):
                verdict = dict(verdict, status=sync_align.STATUS_UNKNOWN,
                               reason='rescue_needs_corroboration')
        verdict = verdict or {}
        status = verdict.get('status')
        rel = (payload.get('filename') or payload.get('release') or '?')
        _log('autosub tournament: %r vs %s (%d cues): %s' % (
            rel, label, count, verdict.get('diag', 'no verdict')))
        if status not in (sync_align.STATUS_CONFIRMED,
                          sync_align.STATUS_FIXABLE):
            _remember_rejected_timing(job, text, cut_signature, verdict)
            continue
        if status == sync_align.STATUS_FIXABLE:
            # A map this subtitle cannot take is no fix: try the next row, as
            # the primary's deep check does (it turns such a verdict UNKNOWN).
            # Field log, 14 Nov 2026 (Dexter S03E05 2160p AI upscale): HDTV
            # rows proved FIXABLE with a +104 s region, applying it refused a
            # negative cue, and the tournament stopped there -- leaving an
            # unsynced subtitle on screen while the BluRay row the viewer then
            # picked by hand was CONFIRMED at +0.1 s.
            try:
                if not (sync_align.apply_verdict(text, verdict) or '').strip():
                    raise ValueError('the map leaves no subtitle')
            except Exception as e:
                _log('autosub tournament: %r is FIXABLE but its map cannot be '
                     'applied (%r) -- trying the next one' % (rel, e))
                _remember_rejected_timing(
                    job, text, cut_signature,
                    dict(verdict, status=sync_align.STATUS_UNKNOWN,
                         reason='map_not_applicable'))
                continue
        # Preserve the complete proof (including piecewise certificates) for
        # this canonical subtitle/cut pair. Delivery-side RTL may produce a
        # different text hash, in which case its own fast background check
        # repeats against the already-cached media profile.
        if cut_signature:
            row_key = _cache_key(text, playing, cut_signature)
            _store_beside(row_key, dict(
                _held_notes(row_key, verdict), **verdict))
        kept = _agrees_with_proven(current_text, text, verdict)
        if kept:
            _log('autosub tournament: the subtitle on screen agrees with %r, '
                 'proven vs %s (%s): kept' % (rel, label, kept.get('diag')))
            job['_kept_by_alternate'] = dict(kept, proven_by=rel)
            return False
        fallback_selection = {}
        try:
            # Candidate retrieval/analysis can take seconds.  Re-check the old
            # ownership immediately before changing the selected-row token, so
            # a user choice made during that work always wins.
            if not _job_matches_current(job):
                return False
            kodi_utils.set_current_subtitle(link, renew=True)
            fallback_selection = kodi_utils.current_subtitle_selection(
                expected_link=link) or {}
            if (fallback_selection.get('stream_hash')
                    != (job.get('stream_hash') or '')
                    or not _selection_matches(fallback_selection)
                    or not _job_stream_is_current(job)):
                raise RuntimeError('tournament selection/stream changed')
            from resources.lib import translate
            path = translate.resolve(
                link, dict(info, _subsync_proven=True),
                selection=fallback_selection)
            if not path or not _selection_matches(fallback_selection):
                raise RuntimeError('verified candidate resolve failed')

            # RTL cleanup changes glyph order/punctuation but never timings,
            # so bind the same timing proof to the exact delivery bytes.  For
            # a FIXABLE row apply the proven map now, rather than briefly
            # showing the uncorrected alternative and asking a nested worker to
            # rediscover it (_subsync_proven: process() leaves the row alone).
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    delivery_text = f.read()
            except Exception:
                delivery_text = ''
            if not delivery_text.strip():
                raise RuntimeError('verified candidate delivery is unreadable')
            delivery_key = _cache_key(delivery_text, playing, cut_signature)
            delivery_path = path
            # (Whatever delay is there now was not set for this row, unless
            # the viewer had it on before.)
            held = _note_held_delay(
                dict(_held_notes(delivery_key, verdict), **verdict))
            if cut_signature:
                _store_beside(delivery_key, held)
            if status == sync_align.STATUS_FIXABLE:
                fixed_text = sync_align.apply_verdict(delivery_text, verdict)
                fixed_text, moved, plain = _for_held_delay(
                    path, fixed_text, held)
                screen = _screen_offset(held, moved)
                held = dict(held, held_ms=moved, held_plain=plain)
                delivery_path = _write_fixed(path, fixed_text)
                if not delivery_path:
                    raise RuntimeError('verified correction could not be written')
                cancel_pending()
                if not kodi_utils.stage_subtitle_sync_fix(
                        delivery_path, selection=fallback_selection,
                        source='tournament', notice=(
                            'הכתובית סונכרנה אוטומטית')):
                    raise RuntimeError('verified correction could not be staged')
            else:
                delivery_path, held = _confirmed_for_player(
                    path, delivery_text, held)
                screen = held.get('screen_offset_ms', 0.0)
                if not kodi_utils.stage_subtitle_delivery(
                        delivery_path, selection=fallback_selection,
                        status='confirmed', source='tournament'):
                    raise RuntimeError('verified delivery could not be staged')
            if not kodi_utils.apply_subtitle_file(
                    delivery_path, selection=fallback_selection):
                raise RuntimeError('verified candidate delivery failed')
            _remember_held(
                fallback_selection, held.get('held_ms'), held.get('held_plain'),
                _cache_key(delivery_text, playing, cut_signature))
            # process() noted this row as it came.  A delay the viewer sets
            # from here on adds to what is on screen; one number cannot
            # describe a staircase, so nothing is learned from it there.
            if (status == sync_align.STATUS_FIXABLE
                    and verdict.get('mode', 'global') != 'global'):
                _record_piecewise(
                    info, playing,
                    _cache_key(delivery_text, playing, cut_signature),
                    cut_signature=cut_signature, selection=fallback_selection,
                    under_ms=held.get('held_ms'))
            else:
                _record_delivery(
                    info, playing,
                    _cache_key(delivery_text, playing, cut_signature),
                    (verdict.get('scale', 1.0)
                     if status == sync_align.STATUS_FIXABLE else 1.0),
                    screen, cut_signature=cut_signature,
                    selection=fallback_selection,
                    under_ms=held.get('held_ms'))
            _log('autosub tournament: applied verified human candidate %r'
                 % rel)
            if (other_episode is not None and reference is None
                    and not _from_beside(payload)
                    and _from_beside(_decode_link(old_link) or {})):
                # It was another file of this name that held another episode.
                other_episode.remember(info, playing, cut_signature, {}, 1)
            try:
                kodi_utils.notify(
                    notice or 'נבחרה אוטומטית כתובית שתזמונה אומת',
                    time_ms=7000 if notice else 4500)
            except Exception:
                pass
            return True
        except Exception as e:
            _log('autosub tournament apply skipped: %r' % e,
                 level='WARNING')
            try:
                if (old_link and fallback_selection
                        and kodi_utils.get_current_subtitle() == link
                        and _selection_matches(fallback_selection)):
                    kodi_utils.set_current_subtitle(old_link, renew=True)
            except Exception:
                pass
            return False
    if attempted:
        _log('autosub tournament: no alternate passed exact-cut proof')
    return False


def _announce(verdict, fresh, offset_hint=None, selection=None):
    """The ONE gentle toast policy: speak ONLY when a timing fix was actually
    APPLIED to the subtitle -- that's the single event the user can feel and
    wants to know about ("synced automatically"). Everything else is SILENT:
    a sub that couldn't be verified is delivered exactly as-is (fail-open), so
    there is nothing to tell the user -- a "couldn't verify" toast on an
    already-synced subtitle is pure noise and reads as a failure when nothing
    failed. (Most toasts in this build were deliberately silenced after user
    complaints; this stays in that spirit.) One toast per (sub,release) pair,
    ever -- fresh applied fixes only."""
    try:
        if not fresh or not verdict:
            return
        if selection is not None and not _selection_matches(selection):
            return
        if (verdict.get('status') == sync_align.STATUS_FIXABLE
                and verdict.get('applied')):
            kodi_utils.notify(_fix_notice(verdict, offset_hint),
                              time_ms=5000)
    except Exception:
        pass


def _fix_words(verdict):
    """Who moved the subtitle: this viewer earlier, other viewers, or the
    check (0.3.122)."""
    verdict = verdict if isinstance(verdict, dict) else {}
    if verdict.get('own_fix') or verdict.get('own_part'):
        return 'הכתובית הוזזה לפי התיקון שלך'
    if verdict.get('human_votes'):
        return 'הכתובית סונכרנה לפי תיקון של צופים'
    return 'הכתובית סונכרנה אוטומטית'


def _fix_notice(verdict, offset_hint=None):
    words = _fix_words(verdict)
    try:
        off = float(offset_hint if offset_hint is not None
                    else verdict.get('offset_ms') or 0.0)
        scale = float(verdict.get('scale') or 1.0)
        if verdict.get('mode', 'global') == 'global' and scale == 1.0 and off:
            # words, not a sign: Kodi's own slider reads + as earlier, and a
            # viewer cannot know which way a bare number means
            return words + ' ({0} ב-{1:.1f} שנ׳)'.format(
                'הוקדמה' if off > 0 else 'אוחרה', abs(off) / 1000.0)
    except Exception:
        pass
    return words


def _job_matches_current(job):
    """Prove a background result still belongs to the visible stream/pick."""
    try:
        expected = {
            'token': job.get('selection_token') or '',
            'link_hash': job.get('selection_hash') or '',
            'stream_hash': job.get('stream_hash') or '',
        }
        pending = _pending_record(expected)
        # Old pre-token jobs may still be on disk after an update. They can be
        # computed/cached, but can never hot-swap or label a live selection.
        if not all(expected.values()):
            return False
        if (pending.get('key') != job.get('key')
                or pending.get('selection_token') != expected['token']
                or pending.get('selection_hash') != expected['link_hash']
                or pending.get('stream_hash') != expected['stream_hash']):
            return False
        return (_selection_matches(expected) and
                _job_stream_is_current(job))
    except Exception:
        return False


def _job_stream_is_current(job):
    """Prove only stream identity, independent of the subtitle selection."""
    try:
        import xbmc
        player = xbmc.Player()
        if not player.isPlaying():
            return False
        cur_url = _current_stream_transport()
        job_url = (job.get('stream_url') or '').strip()
        # Require the exact captured stream URL.  Some providers use one path
        # for every title and put the content identity in `?file=`/`?id=`;
        # dropping the query could therefore cross films.
        return bool(cur_url and job_url and cur_url == job_url)
    except Exception:
        return False


def _job_selection(job):
    return {
        'token': job.get('selection_token') or '',
        'link_hash': job.get('selection_hash') or '',
        'stream_hash': job.get('stream_hash') or '',
    }


def _wait_for_delivery_ack(job, timeout_ms=3000):
    """Wait until Kodi has registered/pinned the foreground subtitle.

    The service can claim a queue file before the picker callback delivers its
    original SRT. Swapping a correction first lets that later callback overwrite
    it while the UI falsely says FIXED. This bounded gate establishes the only
    safe order: original visibly selected, then verify/replace in background.
    """
    selection = _job_selection(job)
    path = job.get('path') or ''
    if not path or not all(selection.values()):
        return False
    try:
        import xbmc
        steps = max(1, min(120, int(max(0, timeout_ms) / 50) + 1))
        for attempt in range(steps):
            if not _job_matches_current(job):
                return False
            if kodi_utils.subtitle_delivery_is_applied(
                    path, selection=selection):
                return True
            if attempt + 1 < steps:
                xbmc.sleep(50)
    except Exception:
        return False
    return False


def _swap_if_current(job, fixed_path, verdict):
    """Swap the playing subtitle to the fixed copy -- ONLY if the user is
    still watching the same stream and hasn't picked a different subtitle
    since we delivered (the pending marker still names our job)."""
    try:
        import xbmc
        if not _job_matches_current(job):
            _log('swap skipped: selection or stream changed meanwhile')
            return False
        player = xbmc.Player()
        if not player.isPlaying():
            return False
        try:
            before = len(player.getAvailableSubtitleStreams() or [])
        except Exception:
            # Kodi gave us no positive observation channel. Applying remains
            # fail-open, but do not claim FIXED without proof of registration.
            before = -1
        player.setSubtitles(fixed_path)
        try:
            player.showSubtitles(True)
        except Exception:
            pass
        if before < 0:
            _log('fixed subtitle handed to Kodi; registration unobservable',
                 level='WARNING')
            return False
        for _ in range(20):  # setSubtitles posts asynchronously; wait <= 1s.
            xbmc.sleep(50)
            if not _job_matches_current(job):
                _log('swap confirmation abandoned: selection changed')
                return False
            try:
                streams = player.getAvailableSubtitleStreams() or []
            except Exception:
                return False
            if len(streams) > before:
                try:
                    player.setSubtitleStream(len(streams) - 1)
                except Exception:
                    _log('fixed subtitle registered but could not be selected',
                         level='WARNING')
                    return False
                if not _job_matches_current(job):
                    return False
                _log('fixed subtitle swapped in-place: ' + fixed_path)
                return True
        # Kodi 21/Android replaces its current external-subtitle slot instead
        # of growing the stream list (the field log shows Closing stream 3 /
        # Opening stream 3 with a new source id).  setSubtitles is specified to
        # add and activate the supplied file.  A successfully returned call,
        # a real content-addressed correction file, and the still-current exact
        # selection together are positive evidence for this replacement form.
        if os.path.isfile(fixed_path) and _job_matches_current(job):
            _log('fixed subtitle replaced current external slot: '
                 + fixed_path)
            return True
        _log('fixed subtitle registration was not observed', level='WARNING')
        return False
    except Exception as e:
        _log('swap failed: %r' % e, level='WARNING')
        return False


def _human_fix_for_trusted(info, key, playing, cut_signature,
                           before_ms=None):
    """A person's correction for a release-trusted row the playing file could
    not judge: this device's own manual fix first, then one other viewers
    shared (under _community_verdict's rule). Never a machine record: on this
    path only the file itself or a person may overrule the release label."""
    try:
        own = _load_verdicts().get(key)
        if own and own.get('own_fix'):
            own = _remembered(key, own, before_ms)
            if own.get('status') == sync_align.STATUS_FIXABLE:
                # the viewer's fix, what is left of it under the delay Kodi
                # kept for this link, or what was on screen before its latest
                # step -- on this path only the file itself or a person put
                # that there (a trusted row returns from process() before the
                # cache, so this is the only place it is applied)
                _log('trusted row: own manual fix applied ('
                     + own.get('diag', '') + ')')
                return own
            # Kodi already re-applied the viewer's whole fix for this link:
            # keep the row exactly as delivered.
            return None
        cv = _community_verdict(info, key, playing,
                                cut_signature=cut_signature)
        if (cv and cv.get('status') == sync_align.STATUS_FIXABLE
                and cv.get('human_votes')):
            _log('trusted row: viewers\' fix applied (' + cv.get('diag', '')
                 + ')')
            cv = _note_held_delay(
                dict(_held_notes(key, cv), **dict(cv, community=True)),
                before_ms)
            _store_verdict(key, cv)     # (a nudge on it finds its place)
            return cv
    except Exception as e:
        _log('trusted row human fix failed: %r' % e, level='DEBUG')
    return None


def _run_file_only_job(job, info, playing, path, job_selection):
    """Check a release-trusted subtitle against the playing file only.

    Release identity made the foreground deliver it as synced. The playing
    file's own subtitle timeline is stronger evidence than any label, so when
    the file proves a correction it replaces the trusted copy. Provider
    oracles, audio and alternate rows are deliberately NOT consulted: without
    file evidence the release-identity decision stands unchanged.
    """
    if not _wait_for_delivery_ack(job, timeout_ms=6000):
        _log('trusted file check skipped: delivery unconfirmed',
             level='WARNING')
        return
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
    except Exception:
        return
    if not text.strip():
        return
    bundle = _probe_reference_bundle(info, playing)
    if not _job_stream_is_current(job):
        _log('trusted file check discarded: playback changed during probe')
        return
    cut_signature = (bundle.get('cut_signature') or '').strip().lower()
    if not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature):
        cut_signature = _learn_cut_signature(info)
        if not re.fullmatch(r'cut1:[0-9a-f]{32}', cut_signature or ''):
            cut_signature = ''
    exact_key = _cache_key(text, playing, cut_signature)
    verdict = None
    # Always judge against the file itself (its profile is cached per
    # transport, so this is cheap). A cached verdict for the same key may have
    # come from an oracle, a shared record or a sub-second soft probe, none of
    # which this release-trusted path is allowed to act on.
    if bundle.get('track_cues') or bundle.get('cues'):
        verdict, ref_kind, ref_count = _verify_file_bundle(bundle, text, playing)
        if verdict:
            _log('trusted file check for %r vs %s (%d ref cues): %s'
                 % (job.get('release') or '?', ref_kind, ref_count,
                    verdict.get('diag', '?')))
            verdict = _note_held_delay(
                dict(_held_notes(exact_key, verdict), **verdict),
                job.get('_delay_ms'))
            if cut_signature and verdict.get('status') in (
                    sync_align.STATUS_CONFIRMED, sync_align.STATUS_FIXABLE):
                _store_verdict(exact_key, verdict)
    else:
        # No subtitle timeline, but an MP4 still carries its audio frame
        # sizes.  When they prove the trusted row is on another clock, the
        # label is overruled by the file: let the audio pick a provider
        # timeline, and never keep calling the row synced.
        envelope = _bundle_envelope(bundle)
        check = None
        if envelope is not None:
            try:
                check = sync_align.envelope_check(envelope, text)
            except Exception:
                check = None
        if check and check.get('status') == 'conflict':
            _log('trusted file check for %r vs FILE AUDIO ENVELOPE: %s'
                 % (job.get('release') or '?', _envelope_diag(check)))
            found = _envelope_hypothesis_search(
                info, text, envelope, check, early_job=job)
            if found:
                verdict = _note_held_delay(
                    dict(_held_notes(exact_key, found[0]), **found[0]),
                    job.get('_delay_ms'))
                if cut_signature:
                    _store_verdict(exact_key, verdict)
            else:
                verdict = {'status': sync_align.STATUS_UNKNOWN,
                           'scale': 1.0, 'offset_ms': 0.0,
                           'reason': 'file_timeline_conflict',
                           'diag': _envelope_diag(check)}
                if _job_matches_current(job):
                    # the file's own audio puts the row on another clock (the
                    # overlay says so, not "nothing to compare with")
                    _publish_selection_status('unverified', 'conflict',
                                              selection=job_selection)
        else:
            _log('trusted file check: playing file has no subtitle timeline; '
                 'release identity kept%s'
                 % ((' (' + _envelope_diag(check) + ')') if check else ''))
    if cut_signature and (verdict is None or verdict.get('status')
                          == sync_align.STATUS_UNKNOWN):
        human = _human_fix_for_trusted(info, exact_key, playing,
                                       cut_signature, job.get('_delay_ms'))
        if human:
            verdict = human
    if (verdict and verdict.get('status') == sync_align.STATUS_FIXABLE
            and _job_matches_current(job)):
        try:
            fixed = sync_align.apply_verdict(text, verdict)
        except Exception:
            fixed = ''
        fixed, moved, plain = _for_held_delay(path, fixed, verdict)
        out = _write_fixed(path, fixed)
        if out and _swap_if_current(job, out, dict(verdict, applied=True)):
            _remember_held(job_selection, moved, plain, exact_key)
            if verdict.get('mode', 'global') == 'global':
                _record_delivery(info, playing, exact_key,
                                 verdict.get('scale', 1.0),
                                 _screen_offset(verdict, moved),
                                 cut_signature=cut_signature,
                                 selection=job_selection, under_ms=moved)
            else:
                _record_piecewise(info, playing, exact_key,
                                  cut_signature=cut_signature,
                                  selection=job_selection, under_ms=moved)
            if _publish_selection_status('fixed', 'local',
                                         selection=job_selection):
                _announce(dict(verdict, applied=True), fresh=True,
                          selection=job_selection)
            return
    if (verdict and verdict.get('status') == sync_align.STATUS_UNKNOWN
            and ((job.get('fallback_links')
                  and _apply_verified_human_fallback(job))
                 or (not job.get('_kept_by_alternate')
                     and _apply_other_episode(job)))):
        # The file could not confirm the release-trusted row; another
        # already-discovered Hebrew row was PROVEN against this exact file.
        _log('trusted row unproven by the file; proven alternate selected')
        return
    if _job_matches_current(job):
        screen, under = 0.0, 0.0
        if verdict and verdict.get('status') == sync_align.STATUS_CONFIRMED:
            out, kept = _confirmed_for_player(path, text, verdict)
            if out != path and _swap_if_current(job, out, kept):
                screen = kept.get('screen_offset_ms', 0.0)
                under = kept.get('held_ms')
                _remember_held(job_selection, under,
                               kept.get('held_plain'), exact_key)
        _record_delivery(info, playing, exact_key, 1.0, screen,
                         cut_signature=cut_signature,
                         selection=job_selection, under_ms=under)


def run_deep_job(job):
    """Service-side execution of one queued deep-verify job. Computes the
    verdict, and on FIXABLE swaps the playing subtitle in place. One gentle
    toast per pair, ever (see _announce). Never raises."""
    started = time.monotonic()
    started_wall = time.time()
    _DEEP_THREAD[0] = threading.get_ident()
    _yield_state.update(checked=0.0, seen_playing=False, gone=None, waited=0.0)
    try:
        key = job.get('key') or ''
        path = job.get('path') or ''
        job_selection = _job_selection(job)

        def _finish_unverified(source):
            if (not job.get('identity_only')
                    and _job_matches_current(job)):
                if _publish_selection_status(
                        'unverified', source, selection=job_selection):
                    _log('status for current subtitle: unverified ({0})'
                         .format(source))

        if not key or not path or not os.path.isfile(path):
            _finish_unverified('missing')
            return
        if not _job_stream_is_current(job):
            _log('deep job discarded: captured stream is no longer playing')
            return
        info = dict(job.get('info') or {})
        info['_subsync_stream_url'] = (job.get('stream_url') or '').strip()
        playing = job.get('playing') or ''
        # (a delay that was there when this subtitle came on was not set for
        # it; one that was set since then was)
        delivered = current_delivery_record() or {}
        job['_delay_ms'] = (
            delivered['delay_ms']
            if delivered.get('delay_ms') is not None
            and delivered.get('selection_token') == job_selection.get('token')
            else _held_delay_ms())
        # A release-exact subtitle needs no timing work.  Its tiny background
        # job exists solely to learn the content-derived cut id, so a later
        # manual delay is never shared with another cut carrying the same name.
        # It does not contact subtitle providers, Gemini or the timing oracle.
        if job.get('identity_only'):
            cut_signature = _learn_cut_signature(info)
            if (cut_signature and _job_matches_current(job)):
                try:
                    with open(path, 'r', encoding='utf-8', errors='replace') as f:
                        text = f.read()
                except Exception:
                    text = ''
                if text.strip():
                    exact_key = _cache_key(text, playing, cut_signature)
                    _record_delivery(info, playing, exact_key, 1.0, 0.0,
                                     cut_signature=cut_signature,
                                     selection=job_selection)
            return
        if job.get('file_only'):
            _run_file_only_job(job, info, playing, path, job_selection)
            return
        # The foreground picker/chooser still owns the first application. Never
        # let this faster service thread apply a corrected copy before Kodi has
        # visibly registered and selected that original delivery.
        if not _wait_for_delivery_ack(job):
            _finish_unverified('delivery')
            _log('deep job deferred: foreground subtitle delivery unconfirmed',
                 level='WARNING')
            return
        # Someone may have computed it while the job sat in the queue.
        cached = _load_verdicts().get(key)
        if (cached and cached.get('status') == sync_align.STATUS_CONFIRMED
                and abs(job['_delay_ms']) >= _HELD_DELAY_MIN_MS):
            cached = None       # it may have to be written for that delay
        if (cached and cached.get('v') == _VERDICT_VERSION
                and cached.get('status') in (
                    sync_align.STATUS_CONFIRMED, sync_align.STATUS_UNKNOWN)):
            if _job_matches_current(job):
                if cached.get('status') == sync_align.STATUS_CONFIRMED:
                    _publish_selection_status(
                        'confirmed', 'cache', selection=job_selection)
                else:
                    if _apply_verified_human_fallback(job):
                        return
                    if (not job.get('_kept_by_alternate')
                            and _apply_other_episode(job)):
                        return
                    if job.get('_kept_by_alternate'):
                        _publish_selection_status(
                            'confirmed', 'local', selection=job_selection)
                        return
                    if _apply_proven_pool_fallback(job):
                        return
                    _publish_selection_status(
                        'unverified', 'cache', selection=job_selection)
            return
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except Exception:
            _finish_unverified('read-error')
            return
        if not text.strip():
            _finish_unverified('empty')
            return
        rel = job.get('release') or ''
        out, verdict = _deep_verify(
            info, path, text, rel, playing, key, early_job=job)
        if not verdict:
            _finish_unverified('no-result')
            return
        if verdict.get('status') == _STATUS_ALTERNATE_APPLIED:
            return
        swapped = False
        current = _job_matches_current(job)
        if (verdict.get('status') in (sync_align.STATUS_FIXABLE,
                                      sync_align.STATUS_CONFIRMED)
                and verdict.get('applied') and out and out != path):
            swapped = _swap_if_current(job, out, verdict)
            if swapped:
                _remember_held(job_selection, verdict.get('held_ms'),
                               verdict.get('held_plain'),
                               verdict.get('cache_key') or key)
            if swapped:
                # Refresh the delivery record with the APPLIED fix, so a later
                # manual delay on top of it folds into the human report right.
                if verdict.get('mode', 'global') == 'global':
                    _record_delivery(info, playing,
                                     verdict.get('cache_key') or key,
                                     (verdict.get('scale', 1.0)
                                      if verdict.get('status')
                                      == sync_align.STATUS_FIXABLE else 1.0),
                                     verdict.get('screen_offset_ms',
                                                 verdict.get('offset_ms', 0.0)),
                                     cut_signature=(
                                         verdict.get('cut_signature') or ''),
                                     selection=job_selection,
                                     under_ms=verdict.get('held_ms'))
                else:
                    # The foreground path recorded the untouched subtitle as a
                    # global zero while verification ran.  Once a piecewise
                    # copy is swapped in, that stale scalar must disappear.
                    _record_piecewise(
                        info, playing, verdict.get('cache_key') or key,
                        cut_signature=verdict.get('cut_signature') or '',
                        selection=job_selection,
                        under_ms=verdict.get('held_ms'))
        if current and not swapped:
            if (verdict.get('status') in (
                    sync_align.STATUS_UNKNOWN, _STATUS_NO_ORACLE)
                    and (_apply_verified_human_fallback(job)
                         or (not job.get('_kept_by_alternate')
                             and _apply_other_episode(job))
                         or (not job.get('_kept_by_alternate')
                             and _apply_proven_pool_fallback(job)))):
                    return
            # The original subtitle is still on screen.  Refresh only its exact
            # cut identity (not an unapplied proposed shift), so any later manual
            # delay learns safely even after an UNKNOWN/CONFIRMED result.
            _record_delivery(info, playing,
                             verdict.get('cache_key') or key,
                             1.0, 0.0,
                             cut_signature=(
                                 verdict.get('cut_signature') or ''),
                             selection=job_selection)
            final_state = ('confirmed' if (
                verdict.get('status') == sync_align.STATUS_CONFIRMED
                or job.get('_kept_by_alternate')) else 'unverified')
            # a fix that was found but is not on screen: the check did not
            # finish its work, it did not lack a reference
            final_source = ('unapplied' if (
                final_state == 'unverified'
                and verdict.get('status') == sync_align.STATUS_FIXABLE)
                else 'local')
            if _publish_selection_status(
                    final_state, final_source, selection=job_selection):
                _log('status for current subtitle: {0} ({1})'.format(
                    final_state, final_source))
        # Announce ONLY an actual in-place swap the user can see. A verdict
        # that couldn't be verified changes nothing on screen -> stay silent.
        if swapped and verdict.get('status') == sync_align.STATUS_CONFIRMED:
            _publish_selection_status(
                'confirmed', 'local', selection=job_selection)
        elif swapped:
            if _publish_selection_status(
                    'fixed', 'local', selection=job_selection):
                if _selection_matches(job_selection):
                    _announce(dict(verdict, applied=True), fresh=True,
                              selection=job_selection)
    except Exception as e:
        try:
            if _job_matches_current(job):
                _publish_selection_status(
                    'unverified', 'error', selection={
                        'token': job.get('selection_token') or '',
                        'link_hash': job.get('selection_hash') or '',
                        'stream_hash': job.get('stream_hash') or '',
                    })
        except Exception:
            pass
        _log('deep job failed: %r' % e, level='WARNING')
    except ViewerLeft as e:
        _log('deep job stopped: %s' % e)
    finally:
        _DEEP_THREAD[0] = None
        try:
            queued = float(job.get('ts') or 0.0)
            wait_s = (max(0.0, started_wall - queued)
                      if queued > 0.0 else 0.0)
            _log('deep job timing: processing=%.2fs queue_wait=%.2fs '
                 'identity_only=%s' % (
                     time.monotonic() - started, wait_s,
                     bool(job.get('identity_only'))))
        except Exception:
            pass


def drain_queue_once():
    """Pick up and run every queued deep job. Called by the service loop."""
    d = _queue_dir()
    if not d or not os.path.isdir(d):
        return 0
    ran = 0
    try:
        for fn in sorted(os.listdir(d)):
            if not fn.endswith('.json'):
                continue
            jpath = os.path.join(d, fn)
            job = None
            try:
                with open(jpath, 'r', encoding='utf-8') as f:
                    job = json.load(f)
            except Exception:
                job = None
            try:
                os.remove(jpath)   # claim before running
            except OSError:
                pass
            if job:
                try:
                    run_deep_job(job)
                finally:
                    # The trusted foreground path owns its own staged record
                    # (as identity jobs always did): clearing it here, e.g.
                    # after an unacknowledged wait, would make Kodi's later
                    # confirmation fail and abandon a good subtitle.
                    if not (job.get('identity_only') or job.get('file_only')):
                        try:
                            kodi_utils.clear_subtitle_delivery(
                                job.get('path') or '',
                                selection=_job_selection(job))
                        except Exception:
                            pass
                    _clear_job_pending(job)
                ran += 1
    except Exception:
        pass
    return ran


def _write_fixed(orig_path, fixed_text):
    if not fixed_text or not fixed_text.strip():
        return ''
    try:
        base = os.path.basename(orig_path)
        for ext in ('.he.srt', '.srt'):
            if base.lower().endswith(ext):
                base = base[:-len(ext)]
                break
        # Kodi and subtitle add-ons reuse generic names such as
        # TempSubtitle.he.srt across titles. A basename-only output let a later
        # job overwrite the fixed file cached for another film. Content-address
        # the delivery copy so concurrent/history entries cannot collide.
        import hashlib
        digest = hashlib.sha1(
            fixed_text.encode('utf-8', 'replace')).hexdigest()[:12]
        cache = kodi_utils.cache_dir()
        suffix = '.{0}.synced.he.srt'.format(digest)
        # Windows Kodi commonly runs without long-path support.  The source
        # subtitle can already have a long release name; appending our suffix
        # and the temporary-file extension must still fit MAX_PATH.  Keep the
        # hash intact so truncating a display name cannot merge different
        # corrected subtitles.
        max_base = 240 - len(os.path.abspath(cache)) - 1 - len(suffix) - len('.tmp')
        if max_base < 1:
            raise OSError('subtitle cache path is too long')
        out = os.path.join(cache, '{0}{1}'.format(base[:max_base], suffix))
        tmp = out + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(fixed_text)
        os.replace(tmp, out)
        return out
    except Exception as e:
        _log('write fixed failed: %r' % e, level='WARNING')
        return ''


def status_line(verdict):
    """Short Hebrew status for the overlay/toast, or '' for silent verdicts
    (quiet-by-default policy: only a CHANGE is announced)."""
    if not verdict:
        return ''
    st = verdict.get('status')
    if st == sync_align.STATUS_FIXABLE and verdict.get('applied'):
        off = float(verdict.get('offset_ms') or 0.0)
        scale = float(verdict.get('scale') or 1.0)
        if verdict.get('mode', 'global') == 'global' and scale == 1.0 and off:
            return 'הכתובית סונכרנה אוטומטית ({0:+.1f} שנ׳)'.format(-off / 1000.0)
        return 'הכתובית סונכרנה אוטומטית'
    return ''
