# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# File: service.subtitles.kodipovilai/default.py

# Kodi subtitle service entry point.
#
# Kodi launches this with action=search or action=download in the
# query string. For search, we hand back a list of available subs
# via ListItem objects. For download, we return the path of an SRT
# file on disk via a single ListItem with the file path.
#
# Everything we do here is wrapped in try/except: a crash in this
# script is invisible to the user except as "no subtitles found",
# but it would leak stack traces into kodi.log. We catch and log
# gracefully so the rest of Kodi keeps running.

import os
import shutil
import sys
import urllib.parse

try:
    import xbmc
    import xbmcaddon
    import xbmcgui
    import xbmcplugin
    import xbmcvfs
except ImportError:
    # Allow `python -m default --action=search` for local debug.
    xbmc = xbmcaddon = xbmcgui = xbmcplugin = xbmcvfs = None

# We import lazily inside handlers so a bad import path doesn't
# prevent the plugin from registering at all.

ADDON_ID = 'service.subtitles.kodipovilai'


def _parse_query():
    """Pull params from the query string Kodi handed us.

    Two invocation styles share this script:
      plugin: sys.argv = [url, handle, '?action=download&link=...']
      runscript: sys.argv = [path, 'action=test_connection', ...]

    We sniff which one we're in by looking at argv[0] -- plugin
    invocations start with 'plugin://'. For runscript we fold each
    'key=value' arg into the params dict.
    """
    out = {}
    if not sys.argv:
        return out

    argv0 = sys.argv[0] or ''
    if argv0.startswith('plugin://'):
        if len(sys.argv) >= 3:
            q = sys.argv[2] or ''
            if q.startswith('?'):
                q = q[1:]
            for k, v in urllib.parse.parse_qsl(q, keep_blank_values=True):
                out[k] = v
        return out

    # RunScript: each remaining arg is "key=value" (or just "key").
    for a in sys.argv[1:]:
        if not a:
            continue
        if '=' in a:
            k, v = a.split('=', 1)
            out[k.strip()] = v.strip()
        else:
            out[a.strip()] = '1'
    return out


def _safe_log(msg, level='INFO'):
    try:
        from resources.lib import kodi_utils
        kodi_utils.log(msg, level=level)
    except Exception:
        try:
            if xbmc:
                xbmc.log('[{0}] {1}'.format(ADDON_ID, msg), xbmc.LOGINFO)
        except Exception:
            pass


def _encode_selection_b64(selection):
    """Serialize only opaque selection hashes/tokens for a RunScript baton."""
    try:
        import base64
        import json
        safe = {k: (selection or {}).get(k, '')
                for k in ('token', 'link_hash', 'stream_hash')}
        raw = json.dumps(safe, separators=(',', ':')).encode('utf-8')
        return base64.b64encode(raw).decode('ascii')
    except Exception:
        return ''


def _decode_selection_b64(value):
    try:
        import base64
        import json
        raw = base64.b64decode((value or '').encode('ascii')).decode('utf-8')
        data = json.loads(raw)
        return {k: (data.get(k) or '')
                for k in ('token', 'link_hash', 'stream_hash')}
    except Exception:
        return {}


def _handle_own_hebrew(params):
    """The film's own Hebrew track was picked by hand (own_hebrew.launch)."""
    from resources.lib import kodi_utils, own_hebrew
    own_hebrew.run(kodi_utils.current_video_info(),
                   int(params.get('stream') or 0),
                   _decode_selection_b64(params.get('sel')))


def _handle_search(handle, params):
    """List available subtitles. Kodi calls this when the user opens
    the subtitle search dialog."""
    # A playback source can opt out of automatic subtitle search by setting the
    # 'skip_autosub' window property (e.g. content already in the target
    # language). One-shot, honoured only when fresh (this playback), then cleared.
    try:
        import xbmcgui, xbmcplugin, time
        _ts = xbmcgui.Window(10000).getProperty('skip_autosub')
        if _ts and (time.time() - float(_ts)) < 90:
            xbmcgui.Window(10000).clearProperty('skip_autosub')
            xbmcplugin.endOfDirectory(handle)
            return
    except Exception:
        pass
    from resources.lib import kodi_utils, translate

    # Make sure DarkSubs's machine-translate hook is in place. The
    # service runs this on Kodi startup too, but doing it here as
    # well catches the case where DarkSubs was installed (or
    # updated) AFTER Kodi started -- the patch goes in immediately,
    # without needing a reboot. Idempotent.
    # SKIPPED when the built-in engine is on: DarkSubs is deliberately
    # DISABLED then, and touching it here made Kodi log
    # "EXCEPTION: Unknown addon id 'service.subtitles.All_Subs'" on
    # every search (field log, standalone install).
    try:
        from resources.lib import subs_engine_bridge as _seb_gate
        if not _seb_gate.enabled():
            from resources.lib import dark_subs_integration
            dark_subs_integration.maybe_patch_darksubs()
    except Exception as e:
        _safe_log('darksubs patch skipped: {0}'.format(e),
                  level='DEBUG')

    info = kodi_utils.current_video_info()
    # Right after an auto-advance to the next episode the player metadata is
    # still transitioning, so the release name (used for the sync-%) is briefly
    # empty -- searching now would show 0% until the user exits and re-enters.
    # Wait briefly (bounded, only when the engine is on and the release isn't
    # ready yet) so the FIRST open already shows correct percentages.
    try:
        from resources.lib import subs_engine_bridge as _seb
        if _seb.enabled():
            for _ in range(15):  # up to ~3s
                if _seb._release_ready(info):
                    break
                import xbmc as _xbmc
                _xbmc.sleep(200)
                info = kodi_utils.current_video_info()
    except Exception:
        pass
    _safe_log('search: ' + repr({k: v for k, v in info.items() if v}))

    try:
        candidates = translate.list_candidates(info)
    except Exception as e:
        _safe_log('list_candidates crashed: {0}'.format(e), level='ERROR')
        candidates = []

    import re as _re_rating
    for c in candidates:
        try:
            label = c.get('filename', 'AI Hebrew')
            # Star rating (0-5) reflects the match % so Tal's DialogSubtitles
            # shows a meaningful star count (101%/100% -> 5 stars, 60% -> 3...).
            # No % in the label (e.g. an AI-translate-from-foreign action) -> use
            # the candidate's own rating, defaulting high (it's a good option).
            _m = _re_rating.search(r'(\d{1,3})%', label)
            if _m:
                _stars = int(round(min(100, int(_m.group(1))) / 20.0))
                _stars = max(1, min(5, _stars))
                _rating = str(_stars)
            else:
                _rating = str(c.get('rating', '4'))
            sync_label = (c.get('_subsync_label') or '').strip()
            if sync_label:
                label = '{0} · {1}'.format(label, sync_label)
            listitem = xbmcgui.ListItem(label=c.get('language', 'he'),
                                        label2=label)
            listitem.setArt({'icon': _rating,
                             'thumb': c.get('language', 'he')})
            listitem.setProperty('sync', c.get('sync', 'false'))
            listitem.setProperty('hearing_imp',
                                 'true' if c.get('is_hi') else 'false')
            url = ('plugin://{0}/?action=download&link={1}'
                   .format(ADDON_ID,
                           urllib.parse.quote(c.get('link', ''), safe='')))
            xbmcplugin.addDirectoryItem(handle=handle, url=url,
                                        listitem=listitem,
                                        isFolder=False)
        except Exception as e:
            _safe_log('addDirectoryItem failed: {0}'.format(e),
                      level='WARNING')

    xbmcplugin.endOfDirectory(handle)


def _handle_download(handle, params):
    """User picked one of our entries -- deliver the SRT path."""
    from resources.lib import kodi_utils, translate

    # Invalidate any older background timing job immediately, before handling
    # file-less embedded branches. Otherwise an old worker on this same movie
    # could finish after the click and replace the user's newer choice.
    try:
        from resources.lib import subsync as _subsync
        _subsync.cancel_pending()
    except Exception:
        pass

    link = params.get('link', '')
    info = kodi_utils.current_video_info()

    # Remember this as the currently-applied subtitle so the picker marks it
    # '» נוכחית' next time it opens.
    try:
        kodi_utils.set_current_subtitle(link)
    except Exception:
        pass
    try:
        _timing_selection = kodi_utils.current_subtitle_selection(
            expected_link=link)
    except Exception:
        _timing_selection = {}

    def _timing_selection_current():
        try:
            return bool(kodi_utils.subtitle_selection_matches(
                _timing_selection.get('token') or '',
                _timing_selection.get('link_hash') or '',
                _timing_selection.get('stream_hash') or ''))
        except Exception:
            return False

    # If the user picked an engine "translate from <lang>" entry, download the
    # source sub NOW, then continue as a local 'ai' link. This lets the fast
    # path below deliver the source immediately (dialog closes) and translate
    # in the background -- instead of blocking the dialog open for the whole
    # 1-2 minute translation.
    try:
        _p = translate._decode_link(link)
    except Exception:
        _p = None

    # Embedded Hebrew pick: there is no file to hand back. Switch Kodi's
    # subtitle stream and CLOSE the dialog, then end with no item -- copied
    # EXACTLY from DarkSubs (main.py): Dialog.Close(all,true) -> empty
    # addDirectoryItems -> xbmc.sleep(100) -> endOfDirectory(updateListing=True,
    # cacheToDisc=True). The sleep(100) is essential: it lets the dialog finish
    # closing BEFORE endOfDirectory, otherwise Kodi shows "download failed".
    if _p and _p.get('type') == 'engine' and _p.get('embedded'):
        _embedded_selected = False
        try:
            from resources.lib import subs_engine_bridge
            # Pass the picked language through. It was being dropped here and
            # only here, which left the out-of-range fallback inside
            # select_embedded re-finding a HEBREW stream for a '[מובנה] EN'
            # pick.
            if (_timing_selection_current()
                    and subs_engine_bridge.select_embedded(
                        _p.get('stream_index'), lang=_p.get('lang'))
                    and _timing_selection_current()):
                _embedded_selected = True
                kodi_utils.set_subtitle_sync_status(
                    'confirmed', source='embedded',
                    selection_token=_timing_selection.get('token') or '',
                    link_hash=_timing_selection.get('link_hash') or '',
                    stream_hash=_timing_selection.get('stream_hash') or '')
                kodi_utils.notify('כתובית עברית מובנה הופעלה', time_ms=3000)
                from resources.lib import own_hebrew
                own_hebrew.launch(_p.get('stream_index'), _p.get('lang'),
                                  _timing_selection)
        except Exception as _e:
            _safe_log('embedded select failed: {0}'.format(_e), level='WARNING')
        if not _embedded_selected:
            kodi_utils.abandon_subtitle_selection(_timing_selection)
        try:
            xbmc.executebuiltin('Dialog.Close(all,true)')
            xbmcplugin.addDirectoryItems(handle, [], 0)
            xbmc.sleep(100)
            xbmcplugin.endOfDirectory(handle, updateListing=True,
                                      cacheToDisc=True)
        except Exception:
            try:
                xbmcplugin.endOfDirectory(handle)
            except Exception:
                pass
        return

    if _p and _p.get('type') == 'engine_ai':
        eng_path = None
        try:
            from resources.lib import subs_engine_bridge
            kodi_utils.notify('AI: מוריד את כתובית המקור...', time_ms=2500)
            eng_path = subs_engine_bridge.download(_p)
        except Exception as _e:
            _safe_log('engine_ai source download failed: {0}'.format(_e),
                      level='ERROR')
        if eng_path and os.path.isfile(eng_path):
            link = translate._encode_link({
                'type': 'ai',
                'source_lang': _p.get('src_lang') or 'en',
                'local_path': eng_path,
                'force_ai': True,
            })
        else:
            kodi_utils.notify('AI: לא ניתן היה להוריד את כתובית המקור',
                              time_ms=4000)
            xbmcplugin.endOfDirectory(handle)
            return

    if _p and _p.get('type') == 'embedded_ai':
        # Extraction of a scattered debrid remux takes minutes, so run the WHOLE
        # embedded->Hebrew job in the BACKGROUND (like an 'ai' pick) instead of
        # freezing Kodi's download dialog: close the dialog now and fire
        # bg_translate_picker with the embedded_ai link -- its resolve() extracts
        # (showing a corner progress bar) THEN translates, swapping the Hebrew in
        # when ready. No pre-extracted source id yet, so pass an empty one (the
        # bg handler adopts the id resolve() computes). Fail-open: if extraction
        # yields nothing the bg job just delivers nothing (external path remains).
        # Show the embedded SOURCE track now (native, instant + already synced to
        # the video) so the user sees it while the Hebrew cooks -- instead of
        # leaving the stale sub they picked embedded to replace. Best-effort.
        try:
            from resources.lib import subs_engine_bridge as _seb
            _si = _p.get('stream_index')
            if _si is not None and _timing_selection_current():
                _seb.select_embedded(_si, lang=_p.get('src_lang') or 'en')
        except Exception:
            pass
        try:
            # A source-track switch can yield to Kodi. If another subtitle was
            # selected meanwhile, close this old picker cleanly but do not fire
            # a stale extraction/translation job.
            if _timing_selection_current():
                import base64 as _b64m
                _lk = _b64m.b64encode(link.encode('utf-8')).decode('ascii')
                _sd = _b64m.b64encode(b'').decode('ascii')
                _ss = _encode_selection_b64(_timing_selection)
                xbmc.executebuiltin(
                    'RunScript(service.subtitles.kodipovilai,'
                    'action=bg_translate_picker,link_b64={0},source_id_b64={1},'
                    'selection_b64={2})'.format(_lk, _sd, _ss))
                kodi_utils.notify(
                    'AI: מחלץ ומתרגם תרגום מובנה ברקע', time_ms=3500)
        except Exception as _e:
            _safe_log('embedded_ai bg fire failed: {0}'.format(_e),
                      level='WARNING')
        try:
            xbmc.executebuiltin('Dialog.Close(all,true)')
            xbmcplugin.addDirectoryItems(handle, [], 0)
            xbmc.sleep(100)
            xbmcplugin.endOfDirectory(handle, updateListing=True,
                                      cacheToDisc=True)
        except Exception:
            try:
                xbmcplugin.endOfDirectory(handle)
            except Exception:
                pass
        return

    # Opt-in fast path for the NATIVE Kodi subtitle picker. Mirrors
    # the DarkSubs fast_first_chunk flow in _handle_translate_file:
    # deliver the English source to Kodi immediately and continue
    # translating in a separate fire-and-forget RunScript invocation
    # (the picker subprocess ends at endOfDirectory). On any internal
    # failure we fall through to the legacy slow flow below so the
    # user always gets SOMETHING.
    try:
        whole_mode = kodi_utils.get_bool('whole_subtitle_request', False)
        fast_mode = (
            kodi_utils.get_bool('fast_first_chunk', False)
            and not whole_mode
        )
    except Exception:
        fast_mode = False
    if fast_mode:
        try:
            if _try_fast_download(
                    handle, link, info, selection=_timing_selection):
                return  # endOfDirectory was called inside the helper
        except Exception as _e:
            _safe_log('fast_download outer guard caught: {0}'
                      .format(_e), level='WARNING')

    # AI translation links: CLOSE the dialog immediately and translate in the
    # background, instead of blocking the picker for the full 1-2 minute
    # translation. This matches the "בחר כתוביות" chooser window: you click,
    # the dialog closes, Hebrew swaps in progressively as it translates. The
    # picker subprocess ends at endOfDirectory, so the work is handed to a
    # separate RunScript (bg_translate_picker), exactly like the fast path's
    # background step -- just without delivering an English fallback first.
    try:
        _ai_payload = translate._decode_link(link)
    except Exception:
        _ai_payload = None
    if _ai_payload and _ai_payload.get('type') == 'ai':
        try:
            import base64 as _b64m
            _sid = translate._source_id_for_ai(_ai_payload) or ''
            _lk = _b64m.b64encode(link.encode('utf-8')).decode('ascii')
            _sd = _b64m.b64encode(_sid.encode('utf-8')).decode('ascii')
            _ss = _encode_selection_b64(_timing_selection)
            xbmc.executebuiltin(
                'RunScript(service.subtitles.kodipovilai,'
                'action=bg_translate_picker,link_b64={0},source_id_b64={1},'
                'selection_b64={2})'.format(_lk, _sd, _ss))
            try:
                kodi_utils.notify('AI: מתרגם לעברית ברקע', time_ms=3500)
            except Exception:
                pass
        except Exception as _e:
            _safe_log('ai bg fire failed: {0}'.format(_e), level='WARNING')
        # Close the dialog now with no item -- same proven sequence as the
        # embedded-Hebrew pick (Dialog.Close -> empty -> sleep -> endOfDirectory).
        try:
            xbmc.executebuiltin('Dialog.Close(all,true)')
            xbmcplugin.addDirectoryItems(handle, [], 0)
            xbmc.sleep(100)
            xbmcplugin.endOfDirectory(handle, updateListing=True,
                                      cacheToDisc=True)
        except Exception:
            try:
                xbmcplugin.endOfDirectory(handle)
            except Exception:
                pass
        return

    # DialogProgressBG (bottom-right banner) PLUS milestone toasts.
    # The toasts at 25/50/75 % are the guaranteed-visible backup --
    # DialogProgressBG can be hidden behind a full-screen window
    # (DarkSubs MySubs, the video OSD) but toasts always layer on
    # top of everything. v0.2.42-0.2.44 tried a custom WindowDialog
    # overlay; that approach kept failing in various ways (hidden
    # behind pyxbmct, then all-black render, then thread-update
    # blackhole) so we reverted to the simple toast-driven pattern
    # that worked reliably in v0.2.41.
    progress = None
    try:
        progress = xbmcgui.DialogProgressBG()
        progress.create('MoranSubs',
                        'AI Hebrew')
    except Exception:
        progress = None

    _milestone_state = {'last': 0}

    def report(stage, total):
        try:
            pct = int(stage * 100 / max(1, total))
            if progress is not None:
                try:
                    progress.update(
                        pct, 'MoranSubs',
                        kodi_utils.localised(33001, stage, total))
                except Exception:
                    pass
            # Milestone toasts -- always visible above any window.
            milestone = (pct // 25) * 25
            if (milestone in (25, 50, 75)
                    and milestone > _milestone_state['last']):
                _milestone_state['last'] = milestone
                try:
                    kodi_utils.notify(
                        'AI: {0}% תורגם ({1}/{2} chunks)'.format(
                            milestone, stage, total),
                        time_ms=3500)
                except Exception:
                    pass
        except Exception:
            pass

    try:
        path = translate.resolve(
            link, info, progress_cb=report, selection=_timing_selection)
    except Exception as e:
        _safe_log('resolve crashed: {0}'.format(e), level='ERROR')
        path = None
    finally:
        if progress is not None:
            try:
                progress.close()
            except Exception:
                pass

    # If the picked subtitle failed to download (e.g. Ktuvit rate-limited),
    # don't leave the user stuck on it -- automatically try the NEXT available
    # ready Hebrew subtitles and deliver the first that works.
    fallback_selection = None
    if (not (path and os.path.isfile(path))
            and _timing_selection_current()):
        try:
            fallback = _try_next_hebrew(
                link, info, owner_selection=_timing_selection)
            if fallback:
                path, link, fallback_selection = fallback
                _timing_selection = fallback_selection
        except Exception as e:
            _safe_log('next-hebrew fallback failed: {0}'.format(e),
                      level='WARNING')

    if (path and os.path.isfile(path)
            and _timing_selection_current()):
        # Internet-stream workaround: hand the SRT to the player ourselves
        # under a meaningful, unique name so it doesn't collapse into the
        # generic shared "TempSubtitle" file Kodi would create. Falls back
        # to the normal addDirectoryItem flow on local playback or failure.
        delivered = False
        try:
            delivered = _deliver_named_subtitle(
                handle, path, link, info, selection=_timing_selection)
        except Exception as _e:
            _safe_log('named subtitle delivery failed: {0}'.format(_e),
                      level='WARNING')
            delivered = False
        if delivered:
            # a pooled AI translation: its gender proofread in the background
            translate.proofread_later(link, _timing_selection)
            return  # endOfDirectory already called inside the helper
        if not _timing_selection_current():
            xbmcplugin.endOfDirectory(handle)
            return
        listitem = xbmcgui.ListItem(label=path)
        registration_before = kodi_utils.subtitle_sync_registration_baseline(
            path, selection=_timing_selection)
        added = xbmcplugin.addDirectoryItem(
            handle=handle, url=path, listitem=listitem, isFolder=False)
        xbmcplugin.endOfDirectory(handle)
        registration_confirmed = True
        if added is not False and registration_before is not None:
            registration_confirmed = kodi_utils.confirm_subtitle_sync_registration(
                path, selection=_timing_selection,
                before=registration_before)
        if added is False or not registration_confirmed:
            kodi_utils.abandon_subtitle_selection(_timing_selection)
        else:
            translate.proofread_later(link, _timing_selection)
        return
    kodi_utils.abandon_subtitle_selection(_timing_selection)
    xbmcplugin.endOfDirectory(handle)


def _sanitise_sub_name(name):
    """Make a release string safe as a filename and clean as a Kodi
    subtitle label: drop directories/extensions, replace path/reserved
    characters with dots, collapse runs, and cap the length."""
    if not name:
        return ''
    try:
        name = os.path.basename(str(name))
    except Exception:
        name = str(name)
    low = name.lower()
    for ext in ('.srt', '.ssa', '.ass', '.sub', '.vtt', '.txt'):
        if low.endswith(ext):
            name = name[:-len(ext)]
            break
    out = []
    for ch in name:
        if ch.isalnum() or ch in ' .,_-()[]':
            out.append(ch)
        else:
            out.append('.')
    cleaned = ''.join(out)
    while '..' in cleaned:
        cleaned = cleaned.replace('..', '.')
    while '  ' in cleaned:
        cleaned = cleaned.replace('  ', ' ')
    cleaned = cleaned.strip(' .')
    if len(cleaned) > 80:
        cleaned = cleaned[:80].strip(' .')
    return cleaned


def _playing_now():
    """True when Kodi still has a video player. Used to decide whether a failed
    canonical swap is dangerous. With a player up, deleting the progressive
    slots can strand the viewer on a removed file; with no player there is
    nothing pointing at them and the cleanup should proceed."""
    try:
        return bool(xbmc.Player().isPlayingVideo())
    except Exception:
        return False


def _progressive_slot_path(cache_dir, source_id, slot, release=''):
    """Path for a transient progressive-translation slot file. Kodi
    turns the basename into the subtitle label shown in the picker, so
    when we know the source RELEASE we name the slot after it (e.g.
    'Incendies.2010.720p.BluRay.a.he.srt' -> label 'Incendies...720p.BluRay.a')
    instead of the opaque 'progressive_<hash>_a' the clean addon used to
    show mid-translation. The '.a'/'.b' slot suffix is what lets us
    alternate two paths (so Kodi re-parses and the stream count stays
    capped at 2); it's only visible while translating -- the 'done'
    phase swaps in the clean '<release>.he.srt'. Falls back to the hash
    name when no release is available."""
    try:
        from resources.lib import kodi_utils
        rel = kodi_utils.safe_release_filename(release or '')
    except Exception:
        rel = ''
    if rel:
        name = '{0}.{1}.he.srt'.format(rel, slot)
    else:
        name = 'progressive_{0}_{1}.he.srt'.format(source_id, slot)
    return os.path.join(cache_dir, name)


def _progressive_cleanup_patterns(source_id, release=''):
    """Glob patterns matching every transient slot file we may have
    written for one translation -- both the hash-named fallback and the
    release-named slots, plus the legacy _v* names from older builds.
    The clean '<release>.he.srt' final is deliberately NOT matched so it
    survives the post-'done' cleanup."""
    pats = [
        'progressive_{0}_v*.he.srt'.format(source_id),
        'progressive_{0}_a.he.srt'.format(source_id),
        'progressive_{0}_b.he.srt'.format(source_id),
    ]
    try:
        from resources.lib import kodi_utils
        rel = kodi_utils.safe_release_filename(release or '')
    except Exception:
        rel = ''
    if rel:
        # safe_release_filename deliberately KEEPS brackets, and glob reads
        # '[YTS.MX]' as a character class -- so the literal slot file for a
        # bracketed release matched nothing and was never deleted. Escaping
        # makes the release part literal; the '*' in the hash-named patterns
        # above is ours and stays a wildcard.
        import glob as _g
        rel_lit = _g.escape(rel)
        pats.append('{0}.a.he.srt'.format(rel_lit))
        pats.append('{0}.b.he.srt'.format(rel_lit))
    return pats


def _subtitle_display_name(link, info, path):
    """A human-readable, filesystem-safe release name for the subtitle
    we're about to hand to the player. Kodi turns the file's basename
    into the label shown in the subtitle list, so we want the release
    name (e.g. 'Incendies.2010.720p.BluRay.x264') instead of the generic
    'TempSubtitle'. Engine/passthrough entries carry the real release
    name; AI/pool entries only have an internal cache key, so those use
    the movie/episode title. Returns '' when nothing sane is available
    (caller then falls back to the normal flow)."""
    from resources.lib import translate
    try:
        payload = translate._decode_link(link) or {}
    except Exception:
        payload = {}
    kind = payload.get('type')

    def _title_name():
        title = (info.get('title') or '').strip()
        if not title:
            return ''
        if info.get('is_episode') and info.get('season') and \
                info.get('episode'):
            try:
                return '{0}.S{1:02d}E{2:02d}'.format(
                    title, int(info.get('season')),
                    int(info.get('episode')))
            except (TypeError, ValueError):
                return title
        year = (info.get('year') or '').strip()
        return '{0}.{1}'.format(title, year) if year else title

    candidates = []
    # Engine (Ktuvit human / machine-translated) and passthrough carry
    # the real release name in the picked entry -- the most informative.
    if payload.get('filename'):
        candidates.append(payload['filename'])
    if kind == 'passthrough':
        candidates.append(os.path.basename(path))
    # AI / pool / fallback: the on-disk name is an internal key, so the
    # title is far more useful as a label.
    candidates.append(_title_name())
    candidates.append(os.path.basename(path))

    for c in candidates:
        cleaned = _sanitise_sub_name(c)
        if cleaned:
            return cleaned
    return ''


def _deliver_named_subtitle(handle, path, link, info, selection=None):
    """Internet-stream workaround for two Kodi-core subtitle behaviours.

    When the playing file is an HTTP(S) stream (debrid/CDN), Kodi's
    download dialog (GUIDialogSubtitles::OnDownloadComplete) ALWAYS copies
    the returned file to special://temp/TempSubtitle.he.srt -- a single
    shared name derived from the (missing) stream filename, NOT from the
    file we hand back. Two consequences the user hit:
      * every Hebrew sub shows up as the indistinguishable label
        "Hebrew - TempSubtitle (External)" (bug #2);
      * the destination path is identical every time, so repeated
        downloads overwrite the same file and Kodi dedups the external
        stream by path -- only the first one or two ever appear and the
        3rd+ silently vanish even though we report success (bug #3).

    We sidestep BOTH by copying our resolved SRT to a uniquely- and
    MEANINGFULLY-named file (the release name) and handing it straight to
    the player via setSubtitles() -- exactly how the AI/progressive path
    already delivers -- then closing the dialog with no item (the same
    sequence the embedded-Hebrew pick uses). Kodi derives the external
    stream label from the basename, so the user sees e.g.
    "Hebrew - Incendies.2010.720p.BluRay (External)" and each distinct
    release becomes its own persistent stream.

    Returns True if we delivered (endOfDirectory already called), or False
    to let the caller fall back to the normal addDirectoryItem path
    (local playback, no active player, or any failure)."""
    from resources.lib import kodi_utils
    if xbmc is None:
        return False
    expected = selection or {}

    def _still_current():
        try:
            return bool(kodi_utils.subtitle_selection_matches(
                expected.get('token') or '',
                expected.get('link_hash') or '',
                expected.get('stream_hash') or ''))
        except Exception:
            return False

    if not _still_current():
        return False
    # Only internet streams hit the TempSubtitle path. Local playback gets
    # a sane video-derived name from Kodi (and may be stored alongside the
    # video), so leave that flow completely untouched.
    try:
        playing = (xbmc.Player().getPlayingFile() or '').strip()
    except Exception:
        playing = ''
    pl = playing.lower()
    if not (pl.startswith('http://') or pl.startswith('https://')):
        return False
    try:
        if not xbmc.Player().isPlayingVideo():
            return False
    except Exception:
        return False
    name = _subtitle_display_name(link, info, path)
    if not name:
        return False
    dest = os.path.join(kodi_utils.cache_dir(), name + '.he.srt')
    try:
        if os.path.abspath(dest) != os.path.abspath(path):
            shutil.copyfile(path, dest)
    except OSError as _e:
        _safe_log('named subtitle copy failed: {0}'.format(_e),
                  level='WARNING')
        return False
    if not _still_current():
        return False
    if not kodi_utils.apply_subtitle_file(
            dest, selection=expected, fix_path=path,
            abandon_on_failure=False):
        _safe_log('named subtitle setSubtitles failed or became stale',
                  level='WARNING')
        return False
    # Close the dialog cleanly with no item -- same sequence the embedded
    # pick uses (copied from DarkSubs): the sleep(100) lets the dialog
    # finish closing before endOfDirectory so Kodi doesn't flash a
    # spurious "download failed".
    try:
        xbmc.executebuiltin('Dialog.Close(all,true)')
        xbmcplugin.addDirectoryItems(handle, [], 0)
        xbmc.sleep(100)
        xbmcplugin.endOfDirectory(handle, updateListing=True,
                                  cacheToDisc=True)
    except Exception:
        try:
            xbmcplugin.endOfDirectory(handle)
        except Exception:
            pass
    return True


def _try_next_hebrew(failed_link, info, owner_selection=None):
    """The user's picked subtitle failed -- fall back to the next ready Hebrew
    options so they aren't stuck on the failed one. Re-lists candidates and
    resolves the next non-AI, non-embedded Hebrew entries (engine human / pool /
    passthrough) until one downloads. AI (slow) and embedded (no file) are
    skipped here. Returns a path or None. Bounded so it can't hang."""
    from resources.lib import kodi_utils, translate
    try:
        failed = translate._decode_link(failed_link) or {}
    except Exception:
        failed = {}
    # Skip the WHOLE source that just failed -- other subs from it (e.g. more
    # Ktuvit entries) fail identically, so jump straight to the next source.
    failed_sources = set()
    if failed.get('source'):
        failed_sources.add(failed.get('source'))
    try:
        candidates = translate.list_candidates(info, modal_progress=False)
    except Exception:
        return None
    tried = 0
    owned = dict(owner_selection or {})

    def _owns_current():
        try:
            return bool(kodi_utils.subtitle_selection_matches(
                owned.get('token') or '', owned.get('link_hash') or '',
                owned.get('stream_hash') or ''))
        except Exception:
            return False

    for c in candidates:
        if tried >= 8:
            break
        if c.get('language') != 'he':
            continue  # only fall back to another HEBREW subtitle
        link2 = c.get('link')
        if not link2:
            continue
        try:
            p2 = translate._decode_link(link2) or {}
        except Exception:
            continue
        src = p2.get('source')
        if src and src in failed_sources:
            continue  # this source already failed -- don't retry its siblings
        kind = p2.get('type')
        if kind not in ('engine', 'pool', 'passthrough'):
            continue  # skip AI (slow) + foreign 'engine_ai'
        if kind == 'engine' and p2.get('embedded'):
            continue  # embedded delivers no file
        tried += 1
        # A fallback may take seconds. A manual pick made while it runs owns
        # the player, so stop instead of replacing it with the next fallback.
        if not _owns_current():
            return None
        try:
            # The fallback becomes the real selected candidate. Set it before
            # resolve() so a queued SubSync result is attached to this row.
            kodi_utils.set_current_subtitle(link2)
            selection = kodi_utils.current_subtitle_selection(
                expected_link=link2)
            owned = dict(selection or {})
            if not _owns_current():
                return None
            path = translate.resolve(
                link2, info, selection=selection)
        except Exception:
            path = None
        if not _owns_current():
            return None
        if (path and os.path.isfile(path)
                and kodi_utils.subtitle_selection_matches(
                    selection.get('token') or '',
                    selection.get('link_hash') or '',
                    selection.get('stream_hash') or '')):
            try:
                kodi_utils.notify('הכתובית הקודמת נכשלה — נטענה הבאה בתור',
                                  time_ms=4000)
            except Exception:
                pass
            return path, link2, selection
        if src:
            failed_sources.add(src)  # this source failed too -- skip its siblings
    return None


def _try_fast_download(handle, link, info, selection=None):
    """Native-picker fast path. Returns True on success
    (endOfDirectory was called). Returns False to mean 'fall
    through to the legacy slow flow' for any case the fast path
    cannot handle (non-AI link, source missing, cache resolution
    failure).

    Pattern: two RunScript invocations with a base64-encoded
    link baton. This invocation (the picker subprocess) writes
    the English fallback SRT, hands it to Kodi via
    endOfDirectory(), then fires a fire-and-forget RunScript
    with action=bg_translate_picker that continues the Hebrew
    translation in its own process. We can't keep working in
    this subprocess because endOfDirectory ends it."""
    import base64
    try:
        from resources.lib import (kodi_utils, translate,
                                    srt as _srt, cache as _cache)
    except Exception:
        return False

    payload = translate._decode_link(link)
    if not payload or payload.get('type') != 'ai':
        # passthrough / pool entries are short -- the existing path
        # handles them fine.
        return False

    source_lang = payload.get('source_lang') or 'en'
    local_source = payload.get('local_path')
    imdb_id = (info.get('imdb_id') or '').strip()
    season  = info.get('season') or ''
    episode = info.get('episode') or ''

    # Fast path briefly shows the SOURCE SRT to the user (until the
    # first Hebrew chunk arrives). English is broadly readable in
    # our user base; Spanish / Portuguese / German / French are not.
    # For non-English sources fall through to the legacy slow path
    # so the user only ever sees Hebrew (after a longer wait).
    # Unlike the DarkSubs path where we hardcode source_lang='en',
    # here the payload carries the actual configured source language.
    if source_lang != 'en':
        return False

    source_id = translate._source_id_for_ai(payload)

    # Cache hit fast path: serve cached Hebrew immediately. The
    # cache key here matches what list_candidates uses for its
    # [CACHE] marker, so a [CACHE]-marked entry resolves with
    # zero AI work.
    if source_id:
        try:
            # DELIBERATELY tier-pinned, and deliberately allowed to miss.
            # This branch hands a file straight to Kodi without any of the
            # checks resolve() applies on a cache hit -- the _is_mostly_hebrew
            # self-heal that deletes an empty/source-echoed file, the mtime
            # refresh that keeps a file in use from ageing out, the RTL
            # re-apply, and the one-shot pool backfill. Making it find a
            # translation it used to miss would turn a rare shortcut into the
            # normal path and skip all four.
            #
            # A miss is handled by resolve() in the background. Its validated
            # early return is delivered by the background handler's completion
            # path, with the same ownership and player safeguards as fresh work.
            cached = _cache.translated_path(
                imdb_id, season, episode, source_lang,
                source_id=source_id)
            # A Google Translate fallback that AI can now replace goes to
            # resolve(), which translates it with a live preview -- when
            # resolve() looks in this same plain slot, i.e. with the gender
            # reference off. With it on, resolve() reads the 'ar' slot only,
            # so this file stays the instant hit it was.
            _upgrade = (translate._google_cache_upgradeable(cached)
                        and not kodi_utils.get_bool('gender_ref_arabic', False))
            if os.path.isfile(cached) and not _upgrade:
                # A cached translation keeps its SOURCE subtitle's timing. Run
                # the delivery through the same release-aware gate as resolve;
                # any correction is a copy, never a rewrite of the AI cache.
                cached_delivery = translate._sync_hebrew_delivery(
                    info, cached,
                    source_release=(payload.get('release') or ''),
                    embedded_timing=bool(payload.get('embedded')),
                    selection=selection)
                listitem = xbmcgui.ListItem(label=cached_delivery)
                registration_before = (
                    kodi_utils.subtitle_sync_registration_baseline(
                        cached_delivery, selection=selection))
                added = xbmcplugin.addDirectoryItem(
                    handle=handle, url=cached_delivery,
                    listitem=listitem, isFolder=False)
                xbmcplugin.endOfDirectory(handle)
                registration_confirmed = True
                if added is not False and registration_before is not None:
                    try:
                        registration_confirmed = (
                            kodi_utils.confirm_subtitle_sync_registration(
                            cached_delivery, selection=selection,
                            before=registration_before))
                    except Exception:
                        registration_confirmed = False
                if added is False or not registration_confirmed:
                    kodi_utils.abandon_subtitle_selection(selection)
                    try:
                        kodi_utils.notify(
                            'הפעלת הכתובית מהמטמון נכשלה',
                            time_ms=3500)
                    except Exception:
                        pass
                else:
                    try:
                        kodi_utils.notify(
                            'AI: כתוביות מ-cache (תרגום קודם)',
                            time_ms=3000)
                    except Exception:
                        pass
                return True
        except Exception as _e:
            _safe_log('fast_download cache check failed: {0}'
                      .format(_e), level='WARNING')

    # No cache hit. Read the source SRT inline (instant -- local file
    # alongside the video or a temp file from another addon).
    src_text = None
    try:
        if local_source and os.path.isfile(local_source):
            with open(local_source, 'r', encoding='utf-8',
                      errors='replace') as f:
                src_text = f.read()
    except Exception as _e:
        _safe_log('fast_download source read failed: {0}'
                  .format(_e), level='WARNING')

    if not src_text:
        # Fall through; existing slow path will surface the error.
        return False

    # HI-strip guard mirroring translate.py:518-521. We're delivering
    # the English source as a fallback, and Hebrew chunks will land
    # later from the BG translation -- those run through the same
    # cleaner. If the cleaner ate too much we keep the raw source.
    try:
        cleaned = _srt.strip_hi_annotations(src_text)
        if cleaned and _srt.count_entries(cleaned) >= max(
                1, int(_srt.count_entries(src_text) * 0.3)):
            src_text = cleaned
    except Exception:
        pass  # use raw source on cleaner failure

    # Write English fallback to cache_dir under a deterministic name
    # so repeat clicks of the same source overwrite cleanly.
    fallback_id = source_id or 'unknown'
    fallback_path = os.path.join(
        kodi_utils.cache_dir(),
        'fast_picker_fallback_{0}.srt'.format(fallback_id))
    try:
        _tmp = fallback_path + '.aitmp'
        with open(_tmp, 'w', encoding='utf-8') as _f:
            _f.write(src_text)
        os.replace(_tmp, fallback_path)
    except OSError as _e:
        _safe_log('fast_download fallback write failed: {0}'
                  .format(_e), level='ERROR')
        return False

    # Hand the English fallback to Kodi -- the user sees subtitles
    # in seconds. endOfDirectory() ends this subprocess; the BG
    # RunScript below picks up the Hebrew translation.
    listitem = xbmcgui.ListItem(label=fallback_path)
    added = xbmcplugin.addDirectoryItem(
        handle=handle, url=fallback_path,
        listitem=listitem, isFolder=False)
    xbmcplugin.endOfDirectory(handle)
    if added is False:
        kodi_utils.abandon_subtitle_selection(selection)
        return True

    try:
        kodi_utils.notify(
            'AI: כתוביות מוכנות, מתרגם ברקע', time_ms=4000)
    except Exception:
        pass

    # Fire BG translation as a separate RunScript invocation. Once
    # endOfDirectory() returns, this subprocess exits, so we hand
    # the link off in a separate process via RunScript. base64 keeps
    # the JSON-quoted link from getting mangled by RunScript's
    # comma-split parameter parsing.
    try:
        link_b64 = base64.b64encode(
            link.encode('utf-8')).decode('ascii')
        source_id_b64 = base64.b64encode(
            (source_id or '').encode('utf-8')).decode('ascii')
        selection_b64 = _encode_selection_b64(selection)
        xbmc.executebuiltin(
            'RunScript(service.subtitles.kodipovilai,'
            'action=bg_translate_picker,'
            'link_b64={0},source_id_b64={1},selection_b64={2})'.format(
                link_b64, source_id_b64, selection_b64))
    except Exception as _e:
        _safe_log('fast_download BG fire failed: {0}'.format(_e),
                  level='ERROR')
        # Subtitle was already delivered; BG didn't fire. User
        # gets English permanently for this play. Acceptable
        # degradation -- next play will still try the same fast
        # path and the cache check will short-circuit if BG
        # eventually ran on a different click.

    return True


def _new_translation_job():
    import uuid
    token = uuid.uuid4().hex
    win = xbmcgui.Window(10000)
    win.setProperty('ai_subs.live_translate_job', token)
    return token


def _owns_translation_job(token):
    return xbmcgui.Window(10000).getProperty('ai_subs.live_translate_job') == token


_jobs_done = set()          # this script's jobs that gave their place up


def _job_superseded(token):
    """Another translation began after this one. The same subtitle picked again
    keeps its selection, so the selection alone does not tell: both ran to the
    end side by side, and each asked Gemini for everything (0.3.136).

    The newer job empties the place when it is done. A request of this one
    that had been on its way for a minute found it empty, went on, and
    translated the whole film a second time (its review): empty, and not
    emptied by this job itself, is taken too."""
    current = xbmcgui.Window(10000).getProperty('ai_subs.live_translate_job')
    return current != token and bool(current or token not in _jobs_done)


def _clear_translation_job(token):
    if _owns_translation_job(token):
        _jobs_done.add(token)
        win = xbmcgui.Window(10000)
        win.clearProperty('ai_subs.live_translate_active')
        win.clearProperty('ai_subs.live_translate_source')
        win.clearProperty('ai_subs.live_translate_job')


def _handle_bg_translate_picker(params):
    """Fired by _handle_download after delivering the English
    fallback subtitle to Kodi. Calls translate.resolve() with a
    progressive_cb that writes versioned .vN.srt files and swaps
    them in via xbmc.Player().setSubtitles() as Hebrew chunks
    complete. No sentinel handshake here -- DarkSubs is not
    involved in the native-picker path."""
    import base64
    try:
        from resources.lib import closing, kodi_utils, translate
    except Exception as e:
        _safe_log('bg_translate_picker import failed: {0}'.format(e),
                  level='ERROR')
        return

    def _b64(b):
        try:
            return base64.b64decode(
                b.encode('ascii')).decode('utf-8')
        except Exception:
            return ''

    link = _b64(params.get('link_b64', ''))
    expected_source_id = _b64(params.get('source_id_b64', ''))
    _timing_selection = _decode_selection_b64(
        params.get('selection_b64', ''))
    if not link:
        _safe_log('bg_translate_picker: missing link',
                  level='WARNING')
        return

    # A delayed RunScript for selection A may start after the viewer has
    # already chosen B.  Do not let A claim the live-translation job, clear or
    # replace B's subtitle.  The next explicit pick can translate A again.
    def _selection_is_current():
        try:
            return bool(kodi_utils.subtitle_selection_matches(
                _timing_selection.get('token') or '',
                _timing_selection.get('link_hash') or '',
                _timing_selection.get('stream_hash') or ''))
        except Exception:
            return False

    try:
        if not _selection_is_current():
            _safe_log('bg_translate_picker: stale selection discarded',
                      level='INFO')
            return
    except Exception:
        return

    info = kodi_utils.current_video_info()

    # Set Window props upfront so chunk_ready gates pass. The
    # DarkSubs flow sets these inside the first_ready callback,
    # but here first_ready is a no-op (the English fallback was
    # already delivered to Kodi by _handle_download) -- so we
    # need to set the flags before resolve() can emit chunk_ready.
    xbmcgui.Window(10000).setProperty(
        'ai_subs.live_translate_active', '1')
    xbmcgui.Window(10000).setProperty(
        'ai_subs.live_translate_source', expected_source_id)

    _job_token = _new_translation_job()
    _ver = {'n': 0}
    _completion = {'seen': False}
    try:
        _initial_media = xbmc.Player().getPlayingFile() or ''
    except Exception:
        _initial_media = ''

    # Corner progress bar for the (long) embedded-extraction phase. Created
    # lazily on the first extract-progress tick and closed when translation
    # starts or resolve() returns. DialogProgressBG is non-modal -- it shows in
    # the corner and never blocks playback or input. A normal 'ai' pick has no
    # extraction phase, so the bar simply never appears for it.
    _ebar = {'d': None}

    def _extract_progress(done, total, label=None):
        # `label` (optional) lets the resolve-side phases narrate what's
        # happening -- the align path reports "reading timing / finding source /
        # syncing", the full-text extract omits it and keeps the default. Two-arg
        # callers (embedded_extract.extract_srt) still work unchanged.
        try:
            msg = label or 'מכין תרגום מובנה...'
            if _ebar['d'] is None:
                _ebar['d'] = xbmcgui.DialogProgressBG()
                _ebar['d'].create('MoranSubs', msg)
            pct = int(done * 100 / total) if total else 0
            _ebar['d'].update(pct, 'MoranSubs', '{0} {1}%'.format(msg, pct))
        except Exception:
            pass

    def _close_ebar():
        try:
            if _ebar['d'] is not None:
                _ebar['d'].close()
                _ebar['d'] = None
        except Exception:
            pass

    def on_phase(phase, payload):
        try:
            if (not _owns_translation_job(_job_token)
                    or not _selection_is_current()):
                return
            if phase == 'done':
                _completion['seen'] = True
            if phase in ('chunk_ready', 'done'):
                win = xbmcgui.Window(10000)
                if (win.getProperty('ai_subs.live_translate_active') != '1'
                        or not payload.get('source_id')
                        or win.getProperty('ai_subs.live_translate_source')
                        != payload['source_id']):
                    return
            # embedded_ai: we fired bg WITHOUT a pre-extracted source id, so
            # adopt the id resolve() computed (the first phase that carries one)
            # -- setting the live prop makes the chunk_ready gate below match, so
            # the progressive line-by-line swap works for embedded picks too.
            if (not xbmcgui.Window(10000).getProperty(
                    'ai_subs.live_translate_source')
                    and payload.get('source_id')):
                xbmcgui.Window(10000).setProperty(
                    'ai_subs.live_translate_source', payload['source_id'])
            # Any translation phase means extraction has finished -> drop the bar.
            if phase in ('first_ready', 'chunk_ready', 'done'):
                _close_ebar()
            # We tolerate first_ready -- it's a no-op here, the
            # fallback is already on Kodi. We just guard against
            # an unexpected source_id mismatch (sanity check, should
            # never happen but cheap to verify).
            if phase == 'first_ready':
                _got = payload.get('source_id', '')
                if (expected_source_id
                        and _got != expected_source_id):
                    _safe_log(
                        'bg_translate_picker: source_id mismatch '
                        '(expected {0}, got {1})'.format(
                            expected_source_id, _got),
                        level='WARNING')
                return
            if phase == 'chunk_ready':
                # Same dual-gate as the DarkSubs path: active flag
                # AND source_id match. If the user picked a different
                # subtitle while we're translating, a stale chunk
                # from THIS translation must not clobber the new
                # pick's subtitles.
                if (xbmcgui.Window(10000).getProperty(
                        'ai_subs.live_translate_active') != '1'
                        or xbmcgui.Window(10000).getProperty(
                            'ai_subs.live_translate_source')
                        != payload['source_id']):
                    return
                # Alternating-slot write (same approach as DarkSubs
                # path). Caps Kodi subtitle-stream accumulation at 2
                # during translation instead of 1 per chunk -- user
                # reported "10/10" piling up in the picker.
                slot = 'b' if _ver.get('slot', 'b') == 'a' else 'a'
                _ver['slot'] = slot
                ver_path = _progressive_slot_path(
                    kodi_utils.cache_dir(), payload['source_id'], slot,
                    payload.get('release') or '')
                _tmp = ver_path + '.aitmp'
                with open(_tmp, 'w', encoding='utf-8') as _f:
                    _f.write(payload['merged_text'])
                os.replace(_tmp, ver_path)
                if (not _owns_translation_job(_job_token)
                        or not _selection_is_current()):
                    return
                try:
                    if xbmc.Player().isPlayingVideo():
                        if (not _owns_translation_job(_job_token)
                                or not _selection_is_current()):
                            return
                        kodi_utils.apply_subtitle_file(
                            ver_path, selection=_timing_selection,
                            abandon_on_failure=False)
                except Exception as _e:
                    _safe_log(
                        'bg_translate_picker setSubtitles raised: '
                        '{0}'.format(_e), level='DEBUG')
                return
            if phase == 'done':
                # Same robust canonical-swap pattern as the DarkSubs
                # path: copy canonical bytes to a fresh _final.he.srt
                # path to defeat Kodi's parse cache; don't gate on
                # isPlayingVideo (let the try/except handle a paused
                # player); only delete .vN files when the swap
                # actually landed.
                _canonical_swap_succeeded = False
                if payload.get('success'):
                    try:
                        # USE THE PATH resolve() REPORTS. Recomputing it here
                        # was wrong twice over: translated_path() was called
                        # without tier=, while resolve() writes with tier='ar'
                        # whenever a gender reference was found (the default,
                        # and force-enabled by migration), and the source
                        # language was hardcoded 'en'. So this file did not
                        # exist on most jobs, the swap below was skipped, and
                        # the viewer kept the last progressive SLOT file --
                        # partly source text if the translation was
                        # interrupted. The recompute stays only as a fallback
                        # for a payload from an older resolve().
                        canonical = payload.get('path') or ''
                        if not canonical:
                            from resources.lib import cache as _cache
                            canonical = _cache.translated_path(
                                (info.get('imdb_id') or '').strip(),
                                info.get('season') or '',
                                info.get('episode') or '',
                                'en',
                                source_id=payload['source_id'])
                        if os.path.isfile(canonical):
                            # Name the delivered file after the source RELEASE so
                            # Kodi shows the full release name (not a hash); fall
                            # back to the source-id when no release is known.
                            _rel = kodi_utils.safe_release_filename(
                                payload.get('release') or '')
                            _final_name = (
                                _rel + '.he.srt' if _rel
                                else 'progressive_{0}_final.he.srt'.format(
                                    payload['source_id']))
                            _final_path = os.path.join(
                                kodi_utils.cache_dir(), _final_name)
                            try:
                                with open(canonical, 'rb') as _src_f:
                                    _bytes = _src_f.read()
                                _tmp_final = _final_path + '.aitmp'
                                with open(_tmp_final, 'wb') as _dst_f:
                                    _dst_f.write(_bytes)
                                os.replace(_tmp_final, _final_path)
                            except OSError as _we:
                                _safe_log(
                                    'bg_translate_picker done copy '
                                    'failed: {0}'.format(_we),
                                    level='WARNING')
                                _final_path = None
                            if (_final_path and _owns_translation_job(_job_token)
                                    and _selection_is_current()):
                                try:
                                    p = xbmc.Player()
                                    # setSubtitles() POSTS to the
                                    # VideoPlayer thread and returns
                                    # before the stream is registered,
                                    # so "it did not raise" is not
                                    # evidence anything happened. The
                                    # stream list read on the next line
                                    # was the PRE-add list, so picking
                                    # its last entry selected the last
                                    # progressive SLOT -- which the
                                    # cleanup below then deleted,
                                    # pinning the viewer to a stream
                                    # whose file is gone. Count first,
                                    # wait for it to grow, then claim.
                                    try:
                                        _before = len(
                                            p.getAvailableSubtitleStreams() or [])
                                    except Exception:
                                        _before = -1
                                    if (not _owns_translation_job(_job_token)
                                            or not _selection_is_current()):
                                        return
                                    if payload.get('_cached_media'):
                                        # Copying the final file can race a
                                        # movie change. Re-check at delivery,
                                        # not only before entering done.
                                        if (p.getPlayingFile() or '') != payload['_cached_media']:
                                            return
                                    p.setSubtitles(_final_path)
                                    p.showSubtitles(True)
                                    if not _selection_is_current():
                                        return
                                    _grew = False
                                    if _before >= 0:
                                        for _ in range(20):      # <= 1s
                                            xbmc.sleep(50)
                                            if (not _owns_translation_job(
                                                    _job_token)
                                                    or not _selection_is_current()):
                                                return
                                            try:
                                                _streams = (
                                                    p.getAvailableSubtitleStreams()
                                                    or [])
                                            except Exception:
                                                break
                                            if len(_streams) > _before:
                                                # Pin our stream so Kodi
                                                # does not auto-revert to
                                                # a pre-existing Hebrew
                                                # SRT.
                                                try:
                                                    if (not _owns_translation_job(
                                                            _job_token)
                                                            or not _selection_is_current()):
                                                        return
                                                    if (payload.get('_cached_media')
                                                            and (p.getPlayingFile() or '') != payload['_cached_media']):
                                                        return
                                                    p.setSubtitleStream(
                                                        len(_streams) - 1)
                                                    _grew = True
                                                except Exception:
                                                    _grew = False
                                                break
                                    _registered_and_pinned = _grew
                                    if not _grew and not _playing_now():
                                        # Nobody to strand: with no player
                                        # there is no stream pointing at a
                                        # slot file, so deleting is safe --
                                        # and is the outcome we want, or the
                                        # slots pile up on every job that
                                        # outlives playback.
                                        _grew = True
                                    elif not _grew:
                                        _safe_log(
                                            'bg_translate_picker: Kodi did not '
                                            'register the final subtitle '
                                            'stream -- keeping the progressive '
                                            'slots rather than deleting a file '
                                            'the player may still be on',
                                            level='WARNING')
                                    _canonical_swap_succeeded = _grew
                                    if (_registered_and_pinned
                                            and _selection_is_current()):
                                        kodi_utils.mark_subtitle_delivery_applied(
                                            canonical,
                                            selection=_timing_selection)
                                        kodi_utils.confirm_subtitle_sync_fix(
                                            canonical,
                                            selection=_timing_selection)
                                except Exception as _se:
                                    _safe_log(
                                        'bg_translate_picker done '
                                        'setSubtitles raised: {0}'
                                        .format(_se), level='DEBUG')
                    except Exception as _e:
                        _safe_log(
                            'bg_translate_picker done canonical '
                            'swap failed: {0}'.format(_e),
                            level='DEBUG')
                # Cleanup ONLY when the canonical swap succeeded.
                if (_canonical_swap_succeeded
                        and _owns_translation_job(_job_token)
                        and _selection_is_current()):
                    try:
                        import glob as _glob
                        # Patterns cover legacy (_v*), the hash-named
                        # _a/_b slots AND the release-named slots. The
                        # clean <release>.he.srt _final stays as the
                        # canonical stream Kodi is on.
                        _patterns = _progressive_cleanup_patterns(
                            payload['source_id'],
                            payload.get('release') or '')
                        for _pat in _patterns:
                            for _stale in _glob.glob(
                                    os.path.join(
                                        kodi_utils.cache_dir(),
                                        _pat)):
                                try:
                                    os.remove(_stale)
                                except OSError:
                                    pass
                    except Exception:
                        pass
                _clear_translation_job(_job_token)
                return
        except Exception as _e:
            _safe_log(
                'bg_translate_picker on_phase({0}) raised: '
                '{1}'.format(phase, _e), level='WARNING')

    _resolved = None
    try:
        _resolved = translate.resolve(
            link, info, progressive_cb=on_phase,
            extract_progress_cb=_extract_progress,
            selection=_timing_selection,
            superseded=lambda: _job_superseded(_job_token))
        # Cache and community early returns do not emit progressive phases.
        # Deliver their validated result through the same final-swap path,
        # before clearing this job's ownership. Never replace a newer pick or
        # attach a completed result to a different movie.
        if (_resolved and not _completion['seen']
                and os.path.isfile(_resolved)
                and _owns_translation_job(_job_token)
                and _selection_is_current()):
            try:
                _current_media = xbmc.Player().getPlayingFile() or ''
            except Exception:
                _current_media = ''
            _win = xbmcgui.Window(10000)
            _source = _win.getProperty('ai_subs.live_translate_source') or ''
            if (_initial_media and _current_media == _initial_media
                    and _win.getProperty('ai_subs.live_translate_active') == '1'
                    and (not expected_source_id or _source == expected_source_id)):
                if not _source:
                    # Embedded cache hits have no extracted source id yet.
                    # This identifier belongs only to the delivery job; it
                    # never changes a translation cache key or pool tier.
                    import hashlib as _hashlib
                    _source = 'cached_' + _hashlib.sha256(
                        _resolved.encode('utf-8')).hexdigest()[:16]
                    _win.setProperty('ai_subs.live_translate_source', _source)
                on_phase('done', {'success': True, 'path': _resolved,
                                  'source_id': _source, '_cached_media': _initial_media})
    except Exception as e:
        _safe_log(
            'bg_translate_picker resolve crashed: {0}'.format(e),
            level='ERROR')
    finally:
        # Belt-and-suspenders -- the done phase clears these too,
        # but on a resolve() crash before done we still want the
        # active flag cleared so a follow-up pick isn't gated by
        # a stale source_id. Also drop the extraction bar if it's
        # still up (e.g. extraction failed -> no translation phase fired).
        _close_ebar()
        try:
            _clear_translation_job(_job_token)
        except Exception:
            pass
    # The picker/chooser already closed, so a failed background job would
    # otherwise be SILENT -- the user explicitly picked this sub and must know it
    # didn't land (and to try another). resolve() returns a path only on success;
    # a falsy result means extraction/translation deferred or failed. Not for a
    # gender-proofread job (translate.proofread_later): its subtitle is on
    # screen already, and None only means nothing was corrected.
    if not _resolved and not (translate._decode_link(link) or {}).get(
            'proofread_only'):
        try:
            # An extraction that STOPPED PART-WAY is not a failure -- it banked
            # its progress and the next pick continues from there, and it has
            # already told the user exactly that. Following it with "try another
            # subtitle" would contradict it and send the user away from a job
            # that is most of the way done (field report, 0.2.446).
            _partial = ''
            try:
                _raw = xbmcgui.Window(10000).getProperty(
                    'povil.embedded_partial') or ''
                xbmcgui.Window(10000).clearProperty('povil.embedded_partial')
                # Honour it only if it belongs to THIS attempt. The flag is a
                # window property, so a value left behind by an earlier run
                # would otherwise suppress a genuine failure toast much later,
                # for an unrelated video. A real one is written seconds ago.
                if '@' in _raw:
                    import time as _t
                    if _t.time() - float(_raw.rsplit('@', 1)[1]) <= 120:
                        _partial = _raw
            except Exception:
                _partial = ''
            # Nor one whose place was taken: by another pick of the same
            # subtitle, or by another subtitle or film.
            if (not _partial and _selection_is_current()
                    and not _job_superseded(_job_token)
                    and not closing.now()):
                _pl = translate._decode_link(link) or {}
                _msg = ('AI: לא ניתן היה לחלץ תרגום מובנה — נסו כתובית אחרת'
                        if _pl.get('type') == 'embedded_ai'
                        else 'AI: לא ניתן היה לתרגם — נסו כתובית אחרת')
                kodi_utils.notify(_msg, time_ms=4500)
        except Exception:
            pass


def _handle_manualsearch(handle, params):
    # Kodi sometimes invokes manualsearch when the user types a
    # query in the search dialog. We treat it the same as search;
    # the title/year still flow through getInfoLabel.
    _handle_search(handle, params)


# ---- RunScript handlers (settings buttons) --------------------------

def _handle_open_aistudio(_params):
    """Open the AI Studio key-creation page in the user's browser
    when they tap "Get a free Gemini API key" in settings."""
    url = 'https://aistudio.google.com/apikey'
    try:
        xbmc.executebuiltin('System.Exec("xdg-open {0}")'.format(url))
    except Exception:
        pass
    # Always show a fallback dialog with the URL so users on
    # platforms without a usable browser (Fire TV, Shield) can copy
    # it down manually.
    try:
        from resources.lib import kodi_utils
        xbmcgui.Dialog().ok(
            'Kodi POV IL',
            'פתח בדפדפן:\n{0}\n\nצור API key (חינמי), העתק, '
            'והדבק בשדה "Gemini API Key" בהגדרות.'.format(url),
        )
    except Exception:
        pass



def _handle_connect_gemini(_params):
    """Full Gemini auth flow invoked from POV's My Services menu
    (or from anywhere via RunScript). Provides two onboarding
    paths -- pair-from-phone via local HTTP server, or type the
    key directly -- and validates against Gemini's /models
    endpoint INLINE before writing to settings, so a bad key
    never lands in the addon's persistent state."""
    try:
        from resources.lib import kodi_utils, gemini, gemini_pair
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('Kodi POV IL',
                                'Internal error: {0}'.format(e))
        except Exception:
            pass
        return

    current = (kodi_utils.get_setting('api_key', '') or '').strip()
    if current:
        _gemini_menu_existing(kodi_utils, gemini, gemini_pair, current)
    else:
        _gemini_menu_new(kodi_utils, gemini, gemini_pair)


def _gemini_menu_existing(kodi_utils, gemini, gemini_pair, current_key):
    """User clicked Gemini in My Services and already has a key
    set. Offer Test / Usage / Replace / Remove."""
    options = [
        'בדיקת החיבור',
        'הניצול היום',
        'החלפת המפתח',
        'מחיקת המפתח',
    ]
    try:
        choice = xbmcgui.Dialog().select(
            'Gemini AI - מה לעשות?', options)
    except Exception:
        choice = -1
    if choice < 0:
        return
    if choice == 0:
        _test_key_show_result(kodi_utils, gemini, current_key)
        return
    if choice == 1:
        _show_gemini_usage()
        return
    if choice == 2:
        # Don't clear the existing key here -- if the user cancels
        # mid-flow (closes the QR dialog, dismisses the keyboard,
        # taps outside the screen) they'd lose a working key with
        # no replacement. The new key, once validated, overwrites
        # the old one via set_setting in _test_save_or_retry, so
        # replace happens atomically on success; on cancel the old
        # key stays put.
        _gemini_menu_new(kodi_utils, gemini, gemini_pair)
        return
    if choice == 3:
        confirm = xbmcgui.Dialog().yesno(
            'Kodi POV IL', 'למחוק את ה-Gemini API key?')
        if confirm:
            kodi_utils.set_setting('api_key', '')
            kodi_utils.notify('Gemini key נמחק', time_ms=3000)


def _show_gemini_usage():
    """Render the daily quota status in a Dialog().ok(). Used by
    the 'ניצול היום' menu entry and the runscript action."""
    try:
        from resources.lib import gemini_quota, kodi_utils
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('Kodi POV IL',
                                'Internal error: {0}'.format(e))
        except Exception:
            pass
        return
    try:
        # Report against the CURRENTLY selected model (not just the last one
        # translated), and short-circuit in paid mode where the free daily cap
        # doesn't apply (otherwise a paid user on regular Flash could see an
        # alarming "147/20" against a limit that isn't theirs).
        paid = kodi_utils.get_bool('ai_paid_mode', False)
        model = (kodi_utils.get_setting('model', 'gemini-3.5-flash-lite')
                 or 'gemini-3.5-flash-lite')
        if paid:
            body = ('מצב מהיר (למשתמשי Gemini API בתשלום) פעיל.\n'
                    'הגבלות המכסה החינמית אינן חלות, ולכן אין ספירת ניצול יומי.\n\n'
                    'מודל נוכחי: {0}').format(model)
        else:
            body = gemini_quota.format_status_long(model)
    except Exception as e:
        body = 'שגיאה בקריאת הנתונים: {0}'.format(e)
    try:
        xbmcgui.Dialog().ok('Gemini AI - ניצול היום', body)
    except Exception:
        pass


def _handle_show_gemini_usage(_params):
    """RunScript entry point so the dialog can be opened from
    anywhere, e.g. a Wizard button or a remote shortcut."""
    _show_gemini_usage()


def _gemini_menu_new(kodi_utils, gemini, gemini_pair):
    """No key set yet. Let the user pick onboarding method."""
    options = [
        'חיבור מהטלפון (סריקת QR)',
        'הזנת המפתח ידנית',
    ]
    try:
        choice = xbmcgui.Dialog().select(
            'Gemini AI - איך להתחבר?', options)
    except Exception:
        choice = -1
    if choice < 0:
        return
    if choice == 0:
        _gemini_pair_flow(kodi_utils, gemini, gemini_pair)
        return
    if choice == 1:
        _gemini_type_flow(kodi_utils, gemini)


class _PairWindow(xbmcgui.WindowDialog):
    """Full-screen-ish dialog showing a real scannable QR image
    (fetched from qrserver.com), the URL as fallback text, and a
    countdown. The previous implementation used DialogProgress
    which is text-only -- the QR was a URL printed as text, which
    is useless for non-technical users.

    Closes on Back/Esc (cancellation) or via close() called
    externally when the main flow detects the key arrived."""

    ACTION_PREVIOUS_MENU = 10
    ACTION_NAV_BACK = 92
    ACTION_STOP = 13

    def __init__(self, *args, **kwargs):
        # WindowDialog quirk: don't pass args to super, just init state
        self.cancelled = False
        self._countdown_lbl = None

    def setup(self, qr_url, url_lines, instructions_header,
              title_text='Gemini AI - התאמה מטלפון', via_relay=False, code=''):
        # WindowDialog coordinate space is 1280x720 by default.
        # Layout (0.3.112: the parts apart, the dim over the whole screen --
        # it was a square in the middle, and the text ran over the posters on
        # both sides of it; the owner: "the text goes out of the lines"):
        #   y=0-720    full-screen semi-opaque dark background
        #   y=24-74    title
        #   y=84-434   QR image (350x350, centered)
        #   y=448-652  instruction text + URL fallback
        #   y=664-694  countdown + cancel hint

        # Dim background so QR is readable and Kodi behind is muted.
        bg_path = ('special://home/addons/service.subtitles.kodipovilai/'
                   'resources/lib/icons/dark_bg.png')
        bg = xbmcgui.ControlImage(0, 0, 1280, 720, bg_path,
                                  colorDiffuse='F2000000', aspectRatio=0)
        self.addControl(bg)

        # Title bar. Passed in, because this window is shared by the Gemini and
        # MDBList pair flows and used to say "Gemini AI" in both -- so someone
        # connecting MDBList scanned a QR headed Gemini, opened a page headed
        # MDBList, and reasonably concluded one of the two was wrong.
        title = xbmcgui.ControlLabel(
            240, 24, 800, 50,
            '[B][COLOR=FFFFD166]' + title_text + '[/COLOR][/B]',
            alignment=2 | 4, font='font30')
        self.addControl(title)

        # QR image (large, centered) -- this is the real fix. Kodi
        # fetches the URL on first display and caches the PNG.
        qr_size = 350
        qr_x = (1280 - qr_size) // 2
        qr = xbmcgui.ControlImage(qr_x, 84, qr_size, qr_size, qr_url,
                                  aspectRatio=2)
        self.addControl(qr)

        # The relay's code, beside the QR on the right (Hebrew reads from
        # there): the phone's page asks for it before it sends anything, so a
        # link to the page that someone else made and posted is refused there
        # (0.3.112, pair_relay.pairing_code).
        if code:
            for y, h, text, font in (
                    (176, 36, '[B]קוד אימות[/B]', 'font13'),
                    (214, 60, '[B][COLOR=FFFFD166]{0} {1}[/COLOR][/B]'.format(code[:3], code[3:]), 'font30'),
                    (280, 30, 'הקלידו אותו בדף שייפתח בטלפון', 'font12')):
                self.addControl(xbmcgui.ControlLabel(
                    qr_x + qr_size + 20, y, 1235 - (qr_x + qr_size + 20), h, text,
                    font=font, alignment=2 | 4))

        # Instructions + URL fallback. Bigger font (font14 vs font13)
        # because some users read this from across the room before
        # typing the URL into their phone manually. The instructions
        # header is now BOLD red to draw attention to the
        # "include the yellow port" warning -- common failure mode
        # for OEM Android scanners that truncate URLs at colons.
        # We also include Android-Chrome-specific troubleshooting
        # because modern Chrome (113+) defaults to "Always use
        # secure connections" which refuses HTTP loads to private
        # IPs -- failure is silent for the user, browser just
        # spins or shows an error page. iOS doesn't do this so
        # iPhone users typically don't hit it.
        if via_relay:
            # 0.3.112: the QR goes through the encrypted relay, so it works from any network -- the phone on
            # mobile data too (pair_relay.py); the home-network address below is the other way
            text = ('[B]סרקו את ה-QR עם המצלמה של הטלפון[/B] (עובד מכל רשת, גם מהסלולר).\n'
                    'המפתח נשלח מוצפן, ורק המכשיר הזה יכול לפתוח אותו.\n\n')
        else:
            text = '[B]סרוק את ה-QR עם המצלמה של הטלפון[/B] '
            text += '(אפליקציית מצלמה רגילה — לא צריך אפליקציה מיוחדת).\n\n'
        text += ('[B][COLOR=FFBF7F7F]' + instructions_header
                 + ':[/COLOR][/B]\n')
        for line in url_lines:
            text += '   • ' + line + '\n'
        text += ('\n[B][COLOR=FFFFD166]לא מצליח?[/COLOR][/B] '
                 'חזרו ל-Kodi ובחרו "הזנה ידנית".')
        # One right-aligned label a line (0.3.112): a ControlTextBox has no
        # alignment, and Hebrew stood at the left of the screen in it.
        lines = text.split('\n')
        step = min(26, 204 // max(1, len(lines)))
        for i, line in enumerate(lines):
            if line.strip():
                self.addControl(xbmcgui.ControlLabel(
                    140, 448 + i * step, 1000, step, line,
                    font='font13', alignment=1 | 4))

        # Countdown / cancel hint
        self._countdown_lbl = xbmcgui.ControlLabel(
            240, 664, 800, 30, '',
            alignment=2 | 4, font='font12')
        self.addControl(self._countdown_lbl)

    def update_countdown(self, seconds_left):
        if self._countdown_lbl is None:
            return
        try:
            mm, ss = divmod(int(max(0, seconds_left)), 60)
            self._countdown_lbl.setLabel(
                '[COLOR=FFB7C4CF]ממתין לקבלת ה-key... '
                '({0:02d}:{1:02d} עד פג תוקף)  •  '
                'לביטול: Back[/COLOR]'.format(mm, ss))
        except Exception:
            pass

    def onAction(self, action):
        if action.getId() in (
            self.ACTION_PREVIOUS_MENU,
            self.ACTION_NAV_BACK,
            self.ACTION_STOP,
        ):
            self.cancelled = True
            self.close()


def _pair_relay(service):
    """The encrypted relay for this pairing (pair_relay.py, 0.3.112), polling already; None when it cannot start."""
    try:
        from resources.lib import pair_relay
        return pair_relay.PairRelay(service, log=_safe_log).start()
    except Exception as e:
        _safe_log('pair: the relay could not start ({0}) -- the home network only'.format(type(e).__name__),
                  level='WARNING')
        return None


def _qr_png(matrix, path, scale=10, border=2):
    """A QR matrix (rows of 0 / 1) as an 8-bit greyscale PNG. segno's own PNG is 1-bit, and Kodi drew it as nothing
    (QA Kodi 21, 0.3.112: the file whole, no error in the log, an empty place on the screen)."""
    import struct
    import zlib
    size = len(matrix) + 2 * border
    light, dark = b'\xff' * scale, b'\x00' * scale
    rows = []
    for y in range(size):
        r = y - border
        modules = matrix[r] if 0 <= r < len(matrix) else ()
        line = b''.join(dark if 0 <= x - border < len(modules) and modules[x - border] else light
                        for x in range(size))
        rows.extend([b'\x00' + line] * scale)

    def chunk(kind, body):
        return (struct.pack('>I', len(body)) + kind + body
                + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff))
    side = size * scale
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', side, side, 8, 0, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)


def _pair_qr_image(data):
    """The QR drawn here (the bundled segno), a PNG in this add-on's own data folder -- not by a web service that
    would see the pairing's address (0.3.112). Not Kodi's temp folder: QA Kodi 21 drew an image from there as nothing,
    the same file from the add-on's folder whole. (path, remove) ; ('', None) when it cannot be drawn."""
    try:
        import tempfile
        import xbmcvfs
        from resources.lib import segno
        folder = xbmcvfs.translatePath('special://profile/addon_data/{0}/'.format(ADDON_ID))
        os.makedirs(folder, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix='povil_pair_', suffix='.png', dir=folder)
        os.close(fd)
        _qr_png(segno.make_qr(data, error='m').matrix, path)

        def remove():
            try:
                os.remove(path)
            except OSError:
                pass
        return path, remove
    except Exception as e:
        _safe_log('pair: the QR could not be drawn here ({0})'.format(type(e).__name__), level='WARNING')
        return '', None


def _key_fingerprint(key):
    head = key[:8] if len(key) >= 8 else key
    tail = key[-8:] if len(key) >= 16 else ''
    return '{0}{1}   ({2} תווים)'.format(head, ('…' + tail) if tail else '', len(key))


def _approve_received_key(key, title_text):
    """The key that came, shown by its first and last letters and saved only on a yes: anyone who saw the QR could
    send a key of their own (0.3.112)."""
    # A list, 'No' first and focused: a key is saved only on a deliberate yes. Not a yes/no dialog -- Onyx's puts the
    # focus on 'yes' as it opens, whatever the caller asked (QA Kodi, 0.3.112).
    # (short enough for the list's column: the letters as the phone's page shows them, first 8 and last 8)
    letters = (key[:8] + '…' + key[-8:]) if len(key) >= 16 else key
    options = ['לא, לבטל', 'כן, לשמור: ' + letters]
    try:
        choice = xbmcgui.Dialog().select('התקבל מפתח מהטלפון. לשמור?', options, preselect=0)
    except Exception:
        return False
    return choice == 1


def _run_pair_qr(ps, title_text='Gemini AI - התאמה מטלפון', service='gemini'):
    """Show a scannable QR + URL fallback for an ALREADY-CREATED PairServer,
    poll for the submitted key until it arrives / the user cancels / a 5-min
    deadline, then shut the server down. Returns the submitted key (or '').
    Shared verbatim by the Gemini and MDBList pair flows.

    0.3.112: the QR leads to the encrypted relay (pair_relay.py), which works whatever stands between the phone and
    this device -- a VPN, a router that keeps the wired side from the wireless one, a firewall (the owner, Nov 2026:
    "people on a LAN cable, the phone on the same Wi-Fi -- it does not let them open the link"). The home-network
    address stays as the other way; either one delivers, and the key is approved by its letters before it is
    saved."""
    import time as _time

    relay = _pair_relay(service)
    # Primary URL: prefer LAN IP (works for other devices on the
    # same WiFi AND on the same device's browser via localhost
    # because the pair server binds 0.0.0.0). Fall back to
    # localhost-only when LAN detection failed (e.g. cellular).
    primary = ps.url_lan or ps.url_local
    qr_data = relay.url if relay else primary
    qr_url, qr_remove = _pair_qr_image(qr_data)
    if not qr_url:
        if relay:
            # The relay's address (its topic, this pairing's public key) goes
            # to no QR web service: without the bundled segno the QR leads to
            # the home network, as before 0.3.112.
            relay.shutdown()
            relay = None
        qr_url = ('https://api.qrserver.com/v1/create-qr-code/'
                  '?size=380x380&qzone=1&data=' +
                  _url_quote(primary))
    _safe_log('pair ({0}): the QR {1}, drawn {2}; the home network: {3} address(es)'.format(
        service, 'through the encrypted relay' if relay else 'to the home network',
        'here' if qr_remove else 'by the web service', len(ps.url_lans or [])))

    # The QR encodes the full URL with port -- we've verified this
    # with a real QR decoder. The text fallback below the QR is what
    # we worry about, because some Android OEM camera apps (Samsung
    # Bixby Vision, Xiaomi MIUI scanner) display the URL truncated
    # at the colon -- the user sees "http://10.0.0.5" and types
    # that, missing the port. So we render the port in a bright
    # accent colour and add an explicit note about it.
    def _highlight_port(url):
        # url is 'http://host:port' or 'http://[v6]:port' etc.
        # Find the LAST colon (port separator). If there's no port
        # we just return the URL as-is.
        if url.count(':') < 2:
            return url
        host_part, port_part = url.rsplit(':', 1)
        # 8-digit AARRGGBB with FF alpha -- the old 6-digit form (ffd166) was
        # parsed by Kodi as 0x00ffd166 (alpha 00 = fully TRANSPARENT), which
        # made the port render invisible; the URL then looked portless. Bold
        # too, so the port stays visible even if a skin mangles the colour.
        return '{0}[B][COLOR=FFFFD166]:{1}[/COLOR][/B]'.format(host_part, port_part)

    # Show EVERY detected LAN IP. On devices with multiple network
    # interfaces (Android TV with WiFi+Ethernet, laptop with VPN+WiFi)
    # the single default-route IP we used to pick can be on a
    # different subnet from the user's phone -- the phone tries to
    # reach it, fails with "address not found", and the user assumes
    # the addon is broken. Listing all candidates lets them try each.
    lan_urls = ps.url_lans or []
    if relay and lan_urls:
        url_lines = ['באותה רשת: ' + _highlight_port(u) for u in lan_urls]
        instructions_header = 'או פתחו בדפדפן של הטלפון (כולל החלק הצהוב)'
    elif lan_urls:
        url_lines = []
        if len(lan_urls) == 1:
            url_lines.append('מטלפון אחר ב-WiFi:  '
                             + _highlight_port(lan_urls[0]))
        else:
            url_lines.append('מטלפון אחר ב-WiFi (נסה כל אחת עד שאחת '
                             'תיפתח):')
            for u in lan_urls:
                url_lines.append('     • ' + _highlight_port(u))
        url_lines.append('מאותו מכשיר:  '
                         + _highlight_port(ps.url_local))
        instructions_header = (
            'או פתח את אחת מהכתובות בדפדפן (חובה כולל החלק הצהוב — '
            'הפורט)')
    elif relay:
        url_lines = ('מהדפדפן של המכשיר הזה:  ' + _highlight_port(ps.url_local),)
        instructions_header = 'או'
    else:
        url_lines = (
            'פתח בדפדפן:  ' + _highlight_port(ps.url_local),
            '(לא זוהתה כתובת LAN -- נגיש רק מאותו מכשיר)',
        )
        instructions_header = (
            'או פתח את הכתובת בדפדפן (חובה כולל החלק הצהוב — '
            'הפורט)')

    deadline = _time.time() + 300  # 5 min cap
    window = None
    try:
        window = _PairWindow()
        window.setup(qr_url, url_lines, instructions_header, title_text, via_relay=bool(relay),
                     code=relay.code if relay else '')
        window.show()

        while _time.time() < deadline:
            if window.cancelled:
                break
            key = ps.received_key() or (relay.received_key() if relay else '')
            if key:
                break
            window.update_countdown(deadline - _time.time())
            xbmc.sleep(500)
    finally:
        try:
            if window:
                window.close()
                del window
        except Exception:
            pass
        ps.shutdown()
        if relay:
            relay.shutdown()
        if qr_remove:
            qr_remove()

    key = ps.received_key() or (relay.received_key() if relay else '')
    if not key:
        return ''
    _safe_log('pair ({0}): a key came {1}'.format(
        service, 'over the home network' if ps.received_key() else 'through the encrypted relay'))
    if not _approve_received_key(key, title_text):
        _safe_log('pair ({0}): the viewer did not approve the key that came'.format(service))
        return ''
    return key


def _gemini_pair_flow(kodi_utils, gemini, gemini_pair):
    """Spin up the local pair server, show a scannable QR image in
    a custom window, poll for the submitted key, validate."""
    try:
        ps = gemini_pair.PairServer()
    except Exception as e:
        xbmcgui.Dialog().ok(
            'Kodi POV IL',
            'נכשלה הפעלת שרת התאמה: {0}\n\n'
            'אפשר לחזור לתפריט ולבחור "הזנה ידנית" במקום.'
            .format(str(e)[:80]))
        return
    key = _run_pair_qr(ps)
    if not key:
        return  # user cancelled or timeout
    _test_save_or_retry(kodi_utils, gemini, key, retry_cb=None)


def _gemini_type_flow(kodi_utils, gemini):
    """Original typed-input flow, but with inline validation
    before save and a retry loop on failure."""
    xbmcgui.Dialog().ok(
        'Gemini AI - איך משיגים API key',
        'כדי שתרגום ה-AI יעבוד צריך API key חינמי של Gemini:\n\n'
        '1) פתח בדפדפן (במחשב/טלפון):\n'
        '   https://aistudio.google.com/apikey\n\n'
        '2) התחבר עם חשבון Google. לחץ Create API key.\n\n'
        '3) העתק את המחרוזת והדבק במסך הבא.\n\n'
        'התוכנית החינמית מאפשרת ~500 בקשות ביום של Flash Lite.')
    while True:
        try:
            key = (xbmcgui.Dialog().input('Gemini API Key:') or '').strip()
        except Exception:
            key = ''
        if not key:
            return
        ok = _test_save_or_retry(kodi_utils, gemini, key,
                                  retry_cb='loop')
        if ok != 'retry':
            return



def _handle_search_provider(_params):
    """RunScript action=search_provider -- pick which add-on the home search
    button searches, POV or Umbrella, on every skin the build ships.

    One screen, two rows, the current one ticked. Choosing rewrites all four
    skins' search wiring and reloads the skin the user is looking at, so the
    change is visible immediately rather than after a restart."""
    try:
        from resources.lib import search_provider
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        except Exception:
            pass
        return

    now = search_provider.current()
    have_umbrella = search_provider.umbrella_available()
    if not have_umbrella:
        xbmcgui.Dialog().ok(
            'מנוע החיפוש',
            'החיפוש עובד כרגע דרך POV.\n\n'
            'כדי לחפש דרך Umbrella צריך קודם להתקין אותו: '
            'תוספים ← Kodi POV IL Wizard ← התקן Umbrella.')
        return

    options = []
    order = (search_provider.POV, search_provider.UMBRELLA)
    for key in order:
        mark = '✓ ' if key == now else '   '
        options.append('{0}{1}'.format(mark, search_provider.DISPLAY[key]))
    try:
        choice = xbmcgui.Dialog().select(
            'מנוע החיפוש - במה לחפש?', options)
    except Exception:
        choice = -1
    if choice < 0:
        return
    picked = order[choice]
    if picked == now:
        return

    search_provider.set_provider(picked)
    _statuses, reloaded = search_provider.apply_to_skins()
    name = search_provider.DISPLAY[picked]
    # Onyx reads the choice when the button is pressed: nothing to reload.
    if reloaded or search_provider.active_skin_reads_live():
        # The skin reload already IS the feedback; a dialog on top of it would
        # land on a screen that is still rebuilding.
        try:
            from resources.lib import kodi_utils
            kodi_utils.notify('החיפוש עובר ל-{0}'.format(name), time_ms=4000)
        except Exception:
            pass
        return
    xbmcgui.Dialog().ok(
        'מנוע החיפוש',
        'החיפוש יעבוד מעכשיו דרך {0}.\n\n'
        'בסקין שאתם נמצאים בו כרגע השינוי ייכנס לתוקף לאחר הפעלה מחדש '
        'של Kodi.'.format(name))


def _test_save_or_retry(kodi_utils, gemini, api_key, retry_cb):
    """Run gemini.test_key on the supplied key. On success: save
    to settings + show success + nudge TMDB. On failure: show the
    specific reason and (if retry_cb='loop') ask whether to try
    again, returning 'retry' if yes."""
    kodi_utils.notify('Gemini: בודק...', time_ms=2000)
    err = None
    try:
        matched = gemini.test_key(api_key)
    except gemini.InvalidKey as e:
        err = 'ה-key נדחה ע"י Gemini ({0})'.format(str(e)[:80])
    except gemini.GeminiError as e:
        err = 'בדיקה נכשלה: {0}'.format(str(e)[:80])
    except Exception as e:
        err = 'שגיאה בלתי צפויה: {0}'.format(str(e)[:80])

    if err is None:
        # Success -- save the key, show confirmation. TMDB no
        # longer needs nudging: the addon ships with a bundled
        # TMDB key, so the user is fully set up the moment Gemini
        # connects.
        saved = kodi_utils.set_setting('api_key', api_key)
        if not saved:
            # Kodi silently rejected our setSetting -- happens on
            # some Kodi/Android combos where the addon UI doesn't
            # commit to settings.xml. Surface the failure instead
            # of showing a false success dialog.
            xbmcgui.Dialog().ok(
                'Gemini AI - שמירה נכשלה',
                'ה-key אומת בהצלחה מול Gemini, אבל Kodi לא שמר '
                'אותו בקובץ ההגדרות.\n\n'
                'נסה לסגור את Kodi לחלוטין ולהפעיל מחדש, ואז לחזור '
                'לכאן ולהריץ שוב את ההתאמה.')
            return 'cancel'
        xbmcgui.Dialog().ok(
            'Gemini AI',
            '✓ החיבור הצליח. מודל: {0}\n\n'
            'מוכן לתרגם. אין צורך בהגדרות נוספות.'.format(matched))
        return 'ok'

    # Failure. DON'T save. Optionally offer retry.
    if retry_cb == 'loop':
        retry = xbmcgui.Dialog().yesno(
            'Gemini AI - בדיקה נכשלה',
            err + '\n\nלנסות שוב?',
            nolabel='ביטול', yeslabel='נסה שוב')
        return 'retry' if retry else 'cancel'
    xbmcgui.Dialog().ok('Gemini AI - בדיקה נכשלה', err)
    return 'cancel'


def _test_key_show_result(kodi_utils, gemini, api_key):
    """Re-test an existing key and show the result in a dialog.
    Does NOT change the saved key either way (this is the
    "🔍 Test connection" entry point from the existing-key
    menu)."""
    kodi_utils.notify('Gemini: בודק...', time_ms=2000)
    try:
        matched = gemini.test_key(api_key)
        xbmcgui.Dialog().ok(
            'Gemini AI',
            '✓ החיבור תקין. מודל: {0}'.format(matched))
    except gemini.InvalidKey as e:
        xbmcgui.Dialog().ok(
            'Gemini AI',
            '✗ ה-key נדחה ע"י Gemini: {0}'.format(str(e)[:120]))
    except gemini.GeminiError as e:
        xbmcgui.Dialog().ok(
            'Gemini AI',
            '✗ בדיקה נכשלה: {0}'.format(str(e)[:120]))
    except Exception as e:
        xbmcgui.Dialog().ok(
            'Gemini AI',
            '✗ שגיאה בלתי צפויה: {0}'.format(str(e)[:120]))


def _url_quote(s):
    try:
        return urllib.parse.quote(s, safe='')
    except Exception:
        return s


def _handle_test_connection(_params):
    """User clicked "Test connection" in settings."""
    try:
        from resources.lib import kodi_utils, gemini
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        return

    api_key = kodi_utils.get_setting('api_key', '')
    model   = kodi_utils.get_setting('model', 'gemini-3.5-flash-lite') \
              or 'gemini-3.5-flash-lite'

    if not api_key:
        xbmcgui.Dialog().ok('Kodi POV IL', kodi_utils.localised(33002))
        return

    try:
        matched = gemini.test_key(api_key, model=model)
        # Test-connection is the canonical "I've adopted this addon"
        # moment; make sure DarkSubs's hook is in place right now so
        # the next subtitle pick already routes through our AI.
        # Skipped when the engine is on (DarkSubs deliberately disabled).
        try:
            from resources.lib import subs_engine_bridge as _seb_gate
            if not _seb_gate.enabled():
                from resources.lib import dark_subs_integration
                dark_subs_integration.maybe_patch_darksubs()
        except Exception:
            pass
        xbmcgui.Dialog().ok('Kodi POV IL',
                            kodi_utils.localised(33003, matched))
    except gemini.InvalidKey as e:
        xbmcgui.Dialog().ok('Kodi POV IL',
                            kodi_utils.localised(33004, str(e)[:120]))
    except gemini.GeminiError as e:
        xbmcgui.Dialog().ok('Kodi POV IL',
                            kodi_utils.localised(33004, str(e)[:120]))
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL',
                            kodi_utils.localised(33004, str(e)[:120]))


def _handle_open_tmdb_notice(_params):
    """Explain the current TMDB state. Since v0.2.13 the addon
    ships with a bundled fallback key from the upstream
    tmdbhelper project, so gender-aware translation works out of
    the box. Connecting a personal key remains optional and
    unchanged -- a user key, if present, takes precedence over
    the bundled one."""
    try:
        from resources.lib import tmdb_helper
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        return

    try:
        using_bundled = tmdb_helper.using_bundled_key()
    except Exception:
        using_bundled = True

    if using_bundled:
        status_line = ('✓ TMDB עובד אוטומטית (key מובנה).\n'
                       'אין צורך לעשות כלום — תרגום AI כבר יודע '
                       'לבחור צורות זכר/נקבה לפי הדמויות.\n\n')
    else:
        status_line = ('✓ נמצא TMDB API key אישי דרך תוסף TMDB '
                       'Helper. הוא בשימוש במקום ה-key המובנה.\n\n')

    body = (
        status_line +
        'תרגום AI משתמש ב-TMDB כדי לזהות את מין כל דמות (זכר / '
        'נקבה) ולבחור צורות עברית נכונות.\n\n'
        'אופציונלי: אם תרצה להשתמש ב-key משלך (למשל אם ה-key '
        'המשותף נחסם זמנית, או אם אתה משתמש ב-TMDB Helper '
        'באופן כללי), פתח את ה-Wizard → "חיבור שירותים" → TMDB '
        'וחבר key אישי. הוא יוחל אוטומטית מאותו רגע, בלי '
        'restart, וידרוס את ה-key המובנה.'
    )
    xbmcgui.Dialog().ok('Kodi POV IL — TMDB', body)



def _handle_clear_cache(_params):
    """Wipe all cached translations + metadata."""
    try:
        from resources.lib import cache, kodi_utils
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        return
    confirm = xbmcgui.Dialog().yesno(
        'Kodi POV IL',
        'נקה את כל ה-cache של התרגומים?\n(תרגומים עתידיים יתבצעו מחדש.)',
    )
    if not confirm:
        return
    n = cache.clear_all()
    xbmcgui.Dialog().ok('Kodi POV IL', kodi_utils.localised(33007, n))


def _handle_pool_share_cache(_params):
    """Button handler for "share my cached translations". Confirms with the
    user, then hands the actual work to a SEPARATE detached RunScript
    (action=pool_share_cache_run) so the settings UI is freed immediately and
    the upload runs in the background -- the user can keep using Kodi while it
    paces uploads. Safe to run repeatedly: the server dedups by the Hebrew
    result hash and each file is marked once shared."""
    try:
        from resources.lib import pool, kodi_utils
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        return

    # Run-lock on the global home window (visible across processes) so an
    # accidental double click can't start two background runs.
    win = xbmcgui.Window(10000)
    if win.getProperty('ai_subs.pool_migrating') == '1':
        xbmcgui.Dialog().ok('Kodi POV IL', 'שיתוף המטמון כבר פועל ברקע.')
        return

    if not pool.share_enabled():
        if not xbmcgui.Dialog().yesno(
                'Kodi POV IL',
                'שיתוף למאגר הקהילתי כבוי. להפעיל אותו עכשיו ולשתף את כל '
                'התרגומים שבמטמון?'):
            return
        try:
            kodi_utils.set_setting('pool_share', 'true')
        except Exception:
            pass

    if not xbmcgui.Dialog().yesno(
            'Kodi POV IL',
            'לשתף ברקע את כל תרגומי ה-AI ששמורים אצלך במטמון אל המאגר '
            'הקהילתי?\nאפשר להמשיך להשתמש בקודי בזמן זה. פעולה חד-פעמית; '
            'כפילויות נמנעות אוטומטית.'):
        return

    # Claim the lock BEFORE firing the worker so a second click is rejected.
    win.setProperty('ai_subs.pool_migrating', '1')
    try:
        xbmc.executebuiltin(
            'RunScript(service.subtitles.kodipovilai,'
            'action=pool_share_cache_run)')
        kodi_utils.notify('שיתוף המטמון התחיל ברקע — אפשר להמשיך כרגיל',
                          time_ms=5000)
    except Exception as e:
        win.clearProperty('ai_subs.pool_migrating')
        _safe_log('pool_share_cache dispatch failed: {0}'.format(e),
                  level='ERROR')


def _handle_pool_share_cache_run(_params):
    """Background worker for the cache migration (launched detached by
    _handle_pool_share_cache). Shows a non-modal progress banner and a final
    toast -- no modal dialog, so it never interrupts the user. Releases the
    run-lock when done."""
    win = xbmcgui.Window(10000)
    try:
        from resources.lib import pool, kodi_utils
    except Exception:
        try:
            win.clearProperty('ai_subs.pool_migrating')
        except Exception:
            pass
        return

    progress = None
    try:
        progress = xbmcgui.DialogProgressBG()
        progress.create('Kodi POV IL', 'משתף תרגומים למאגר...')
    except Exception:
        progress = None

    def report(done, total):
        if progress is None:
            return
        try:
            pct = int(done * 100 / max(1, total))
            progress.update(pct, 'Kodi POV IL',
                            'משתף תרגומים למאגר ({0}/{1})'.format(done, total))
        except Exception:
            pass

    def cancelled():
        try:
            return progress is not None and progress.isFinished()
        except Exception:
            return False

    submitted = skipped = total = 0
    try:
        submitted, skipped, total = pool.share_cache(
            progress_cb=report, should_cancel=cancelled)
    except Exception as e:
        _safe_log('pool_share_cache_run crashed: {0}'.format(e),
                  level='ERROR')
    finally:
        win.clearProperty('ai_subs.pool_migrating')
        if progress is not None:
            try:
                progress.close()
            except Exception:
                pass
        try:
            kodi_utils.notify(
                'שיתוף המטמון הסתיים — נשלחו {0}, דולגו {1} (מתוך {2})'.format(
                    submitted, skipped, total),
                time_ms=6000)
        except Exception:
            pass


def _handle_translate_file(params):
    """Translate an SRT file to Hebrew on disk.

    Invoked by the DarkSubs engine.py hook via RunScript when the
    user picks a non-Hebrew subtitle from DarkSubs and has a Gemini
    key set. Reads input, translates, writes output, then touches
    a `.ai_done` sentinel next to the output so DarkSubs knows to
    pick it up instead of falling through to Google Translate.

    Params (base64-encoded so they survive RunScript's parameter
    parsing intact -- paths can contain commas, parens, quotes):
      input_b64  : path to source SRT
      output_b64 : path to write Hebrew SRT
    """
    import base64
    try:
        from resources.lib import kodi_utils, translate, srt
    except Exception as e:
        _safe_log('translate_file: import failed: {0}'.format(e),
                  level='ERROR')
        return

    def _decode(b):
        try:
            return base64.b64decode(b.encode('ascii')).decode('utf-8')
        except Exception:
            return ''

    in_path = _decode(params.get('input_b64', ''))
    out_path = _decode(params.get('output_b64', ''))
    if not in_path or not out_path:
        _safe_log('translate_file: missing input/output paths',
                  level='WARNING')
        return
    if not os.path.isfile(in_path):
        _safe_log(
            'translate_file: input not found: {0}'.format(in_path),
            level='WARNING')
        return

    # Read source SRT.
    try:
        with open(in_path, 'r', encoding='utf-8', errors='replace') as f:
            src_text = f.read()
    except OSError as e:
        _safe_log('translate_file: read failed: {0}'.format(e),
                  level='ERROR')
        return

    if not src_text.strip():
        _safe_log('translate_file: source empty', level='WARNING')
        return

    # We don't have video info here (the hook is running inside
    # DarkSubs's process), so synthesize what we can. Cast metadata
    # and proper title come from VideoPlayer InfoLabels if the
    # video is currently playing; otherwise we degrade gracefully.
    info = kodi_utils.current_video_info()

    # The source SRT's basename is the subtitle's real release name (e.g.
    # "Show.2026.1080p.WEBRip.x265-GRP") -- a far better Telegram filename than
    # the video's tokenized stream path. Pass it as the pool release; the Worker
    # falls back to the TMDB title if it doesn't look like a real release.
    try:
        info['release'] = os.path.splitext(os.path.basename(in_path))[0]
    except Exception:
        pass

    # Reuse the core orchestration: translate via a temp link payload
    # that points at the source file we already have. resolve() does
    # its own caching, chunking, Gemini calls, etc.
    import json
    import urllib.parse
    payload = {
        'type': 'ai',
        'source_lang': 'en',  # DarkSubs's auto_translate only fires
                              # on non-Hebrew; English is by far the
                              # common case and the prompt is robust
                              # to a misidentified source language.
        'local_path': in_path,
    }
    link = urllib.parse.quote(
        json.dumps(payload, ensure_ascii=False))
    # DarkSubs invoked this delivery outside MoranSubs's own picker, so bind
    # the timing job here. Without this, a status from an earlier subtitle
    # could be mistaken for the translation being produced now.
    kodi_utils.set_current_subtitle(link)
    _timing_selection = kodi_utils.current_subtitle_selection(
        expected_link=link)

    def _timing_selection_current():
        try:
            return bool(kodi_utils.subtitle_selection_matches(
                _timing_selection.get('token') or '',
                _timing_selection.get('link_hash') or '',
                _timing_selection.get('stream_hash') or ''))
        except Exception:
            return False

    if not _timing_selection_current():
        return

    translated_path = None
    # Same toast-milestone-driven pattern as _handle_download.
    # DialogProgressBG may be hidden behind DarkSubs's MySubs
    # picker, but the 25/50/75 % toast notifications always layer
    # above any window so the user gets clear progress feedback.
    progress = None
    try:
        progress = xbmcgui.DialogProgressBG()
        progress.create('MoranSubs',
                        'תרגום AI מתחיל...')
    except Exception:
        progress = None

    _milestone_state = {'last': 0}

    def report(stage, total):
        try:
            from resources.lib import kodi_utils as _ku
            pct = int(stage * 100 / max(1, total))
            if progress is not None:
                try:
                    progress.update(
                        pct, 'MoranSubs',
                        _ku.localised(33001, stage, total))
                except Exception:
                    pass
            milestone = (pct // 25) * 25
            if (milestone in (25, 50, 75)
                    and milestone > _milestone_state['last']):
                _milestone_state['last'] = milestone
                try:
                    _ku.notify(
                        'AI: {0}% תורגם ({1}/{2} chunks)'.format(
                            milestone, stage, total),
                        time_ms=3500)
                except Exception:
                    pass
        except Exception:
            pass

    # Opt-in fast-first-chunk: write English to disk + touch sentinel
    # as soon as resolve() has read the source, so DarkSubs releases
    # in seconds. Hebrew swaps in via Player().setSubtitles() as each
    # chunk lands. Default OFF so the legacy "wait for full Hebrew"
    # behavior is unchanged unless the user opts in.
    whole_mode = kodi_utils.get_bool('whole_subtitle_request', False)
    fast_mode = (
        kodi_utils.get_bool('fast_first_chunk', False)
        and not whole_mode
    )

    # Pre-flight: the fast path briefly shows the SOURCE SRT to the
    # user (until the first Hebrew chunk arrives). That's acceptable
    # when the source is English -- most users can skim it for the
    # 10-15 seconds it takes Hebrew to start landing. But for
    # Spanish / Portuguese / German / French sources it's just
    # disorienting characters the user can't read. Detect the actual
    # language of the source text and downgrade non-English to the
    # slow path. NOTE: the payload above hardcodes source_lang='en'
    # because the AI prompt is robust to a misidentified language,
    # so we can't trust payload['source_lang'] here -- we have to
    # peek at the bytes.
    if fast_mode:
        try:
            from resources.lib import language_detect as _ld
            _peek_lang = _ld.detect(src_text[:8000])
            if _peek_lang and _peek_lang != 'en':
                fast_mode = False
                _safe_log(
                    'translate_file: fast mode skipped (detected '
                    'src lang = {0}, not en)'.format(_peek_lang),
                    level='INFO')
        except Exception as _e:
            # Detection failure: err on the safe side and use slow.
            fast_mode = False
            _safe_log(
                'translate_file: lang detect failed, falling '
                'back to slow: {0}'.format(_e), level='WARNING')

    if not fast_mode:
        try:
            translated_path = translate.resolve(
                link, info, progress_cb=report,
                selection=_timing_selection)
        except Exception as e:
            _safe_log('translate_file: resolve crashed: {0}'.format(e),
                      level='ERROR')
        finally:
            if progress is not None:
                try:
                    progress.close()
                except Exception:
                    pass

        if not translated_path or not os.path.isfile(translated_path):
            _safe_log('translate_file: resolve returned nothing',
                      level='WARNING')
            return

        if not _timing_selection_current():
            return

        # translate.resolve() may have queued a deep timing job for this exact
        # file. Capture Kodi's current stream count before DarkSubs sees the
        # sentinel; the service worker is not allowed to verify/swap until the
        # hook has visibly registered and selected this foreground delivery.
        _delivery_before = kodi_utils.subtitle_sync_registration_baseline(
            translated_path, selection=_timing_selection)

        # Copy translated content to the output path DarkSubs expects.
        try:
            with open(translated_path, 'r', encoding='utf-8',
                      errors='replace') as f:
                hebrew = f.read()
            # Belt-and-suspenders: re-apply the display AND timing repairs
            # right before delivery. resolve() does this on cache hits too, but
            # applying it again here catches the case where the cache file
            # slipped through (e.g., a write race or a file the migration hasn't
            # reached yet) -- which is precisely when an unrepaired runaway cue
            # would reach the player, so the timing bound belongs here as much
            # as the punctuation one.
            try:
                from resources.lib import srt as _srt
                # One provenance answer, used by both text-DELETING repairs:
                # the Arabic strip and the source-echo strip. The glyph fold is
                # not gated -- it rewrites a character as itself -- but it must
                # run before fix_rtl_punctuation, which re-adds the RLE/PDF it
                # removes.
                _ai = _srt.may_carry_arabic_leak(translated_path)
                _hb = _srt.strip_leaked_arabic(hebrew) if _ai else hebrew
                if _ai:
                    _hb = _srt.strip_source_echo(_hb)
                hebrew = _srt.clamp_cue_durations(
                    _srt.fix_rtl_punctuation(_srt.normalize_glyphs(_hb)))
            except Exception:
                pass
            # Write atomically: temp file in same dir, then rename. This
            # avoids a half-written file being picked up by the hook.
            tmp_out = out_path + '.aitmp'
            with open(tmp_out, 'w', encoding='utf-8') as f:
                f.write(hebrew)
            os.replace(tmp_out, out_path)
        except OSError as e:
            _safe_log('translate_file: write failed: {0}'.format(e),
                      level='ERROR')
            return

        if not _timing_selection_current():
            return

        # Touch the sentinel last -- the hook polls for it. Only after
        # the output is complete on disk.
        _sentinel_ready = False
        try:
            open(out_path + '.ai_done', 'w').close()
            _sentinel_ready = True
        except OSError as e:
            _safe_log('translate_file: sentinel write failed: {0}'
                      .format(e), level='WARNING')
        if (_sentinel_ready and _delivery_before is not None
                and not kodi_utils.confirm_subtitle_sync_registration(
                translated_path, selection=_timing_selection,
                before=_delivery_before, timeout_ms=2000)):
            kodi_utils.abandon_subtitle_selection(_timing_selection)
        return

    # ---- fast_first_chunk path ------------------------------------
    # progressive_cb gets called from resolve() at three phases:
    #   first_ready  -- English source is ready; write it to out_path
    #                   and touch the sentinel so DarkSubs releases
    #                   immediately. User sees subtitles in ~3s
    #                   instead of 1-3 min.
    #   chunk_ready  -- a Hebrew chunk landed; write a versioned
    #                   .vN.srt to cache_dir and swap in via
    #                   Player().setSubtitles() so the user sees
    #                   Hebrew creep in as chunks complete.
    #   done         -- translation finished (success or failure);
    #                   we clear the active-translation Window prop.
    #                   On success the canonical cache file is
    #                   already saved by resolve() so the NEXT pick
    #                   shows [CACHE]. On failure we leave the
    #                   English on disk and the progressive .vN
    #                   files for TTL prune to clean up later --
    #                   we explicitly do NOT save a partial Hebrew
    #                   file to canonical cache.
    _job_token = _new_translation_job()
    _ver = {'n': 0, 'last_path': None}

    def on_phase(phase, payload):
        try:
            if (not _owns_translation_job(_job_token)
                    or not _timing_selection_current()):
                return
            if phase in ('chunk_ready', 'done'):
                win = xbmcgui.Window(10000)
                if (win.getProperty('ai_subs.live_translate_active') != '1'
                        or not payload.get('source_id')
                        or win.getProperty('ai_subs.live_translate_source')
                        != payload['source_id']):
                    return
            if phase == 'first_ready':
                _tmp = out_path + '.aitmp'
                with open(_tmp, 'w', encoding='utf-8') as _f:
                    _f.write(payload['fallback_text'])
                os.replace(_tmp, out_path)
                if (not _owns_translation_job(_job_token)
                        or not _timing_selection_current()):
                    return
                xbmcgui.Window(10000).setProperty(
                    'ai_subs.live_translate_active', '1')
                xbmcgui.Window(10000).setProperty(
                    'ai_subs.live_translate_source', payload['source_id'])
                try:
                    open(out_path + '.ai_done', 'w').close()
                except OSError as e:
                    _safe_log('translate_file fast: sentinel write '
                              'failed: {0}'.format(e), level='WARNING')
                # Belt-and-suspenders: load the fallback ourselves
                # instead of trusting DarkSubs's post-hook code to
                # do it. Reports from users on v0.2.49 showed the
                # picker closing + our toast firing but no subtitle
                # ever appearing on screen -- consistent with
                # DarkSubs's caller either filtering on Hebrew chars
                # or relying on a code path that doesn't fire on the
                # fast return. Also force subtitle display on so a
                # disabled subtitle stream from a previous playback
                # doesn't suppress us.
                #
                # Brief polling because at this exact moment Kodi may
                # still be mid-handoff -- DarkSubs's hook just
                # returned, the player might be a few hundred ms away
                # from isPlayingVideo() flipping True. Up to 3s of
                # 250ms checks gives us a reasonable shot at landing
                # the setSubtitles call without blocking the
                # remainder of translation behind it.
                try:
                    _attempts = 0
                    while _attempts < 12:
                        if (not _owns_translation_job(_job_token)
                                or not _timing_selection_current()):
                            return
                        if xbmc.Player().isPlayingVideo():
                            kodi_utils.apply_subtitle_file(
                                out_path, selection=_timing_selection,
                                abandon_on_failure=False)
                            break
                        xbmc.sleep(250)
                        _attempts += 1
                except Exception as e:
                    _safe_log(
                        'translate_file fast first_ready '
                        'setSubtitles raised: {0}'.format(e),
                        level='DEBUG')
                kodi_utils.notify('AI: כתוביות מוכנות, מתרגם ברקע',
                                  time_ms=4000)
            elif phase == 'chunk_ready':
                # Two gates: active flag AND source_id match.
                # If the user picked a different subtitle while we're
                # translating, the new pick overwrites
                # 'ai_subs.live_translate_source'. A late chunk_ready
                # from the previous translation would otherwise swap
                # the player to its own .vN file, clobbering the new
                # pick. The source_id check pins each chunk_ready to
                # its originating translation.
                if (xbmcgui.Window(10000).getProperty(
                        'ai_subs.live_translate_active') != '1'
                        or xbmcgui.Window(10000).getProperty(
                            'ai_subs.live_translate_source')
                        != payload['source_id']):
                    return  # stale or user moved on; stop swapping
                # Alternate between two slot files instead of writing
                # a fresh v1, v2, v3... per chunk. Each setSubtitles
                # call ADDS a stream to Kodi's player list -- with N
                # chunks the user saw N Hebrew entries pile up in the
                # subtitle picker (the 10/10 screenshot). Cycling
                # 'a' and 'b' caps the streams at 2 during streaming
                # (plus _final after done) instead of N.
                slot = 'b' if _ver.get('slot', 'b') == 'a' else 'a'
                _ver['slot'] = slot
                ver_path = _progressive_slot_path(
                    kodi_utils.cache_dir(), payload['source_id'], slot,
                    payload.get('release') or '')
                _tmp = ver_path + '.aitmp'
                with open(_tmp, 'w', encoding='utf-8') as _f:
                    _f.write(payload['merged_text'])
                os.replace(_tmp, ver_path)
                _ver['last_path'] = ver_path
                if (not _owns_translation_job(_job_token)
                        or not _timing_selection_current()):
                    return
                try:
                    if xbmc.Player().isPlayingVideo():
                        if (not _owns_translation_job(_job_token)
                                or not _timing_selection_current()):
                            return
                        kodi_utils.apply_subtitle_file(
                            ver_path, selection=_timing_selection,
                            abandon_on_failure=False)
                except Exception as e:
                    _safe_log(
                        'translate_file fast: setSubtitles raised: '
                        '{0}'.format(e), level='DEBUG')
            elif phase == 'done':
                # On success: swap to the FINAL canonical Hebrew so
                # the user isn't stranded on the last .vN file (which
                # may still hold English placeholders for chunks that
                # completed AFTER our final chunk_ready setSubtitles
                # call). Copy the canonical bytes to a FRESH versioned
                # path before calling setSubtitles -- Kodi caches the
                # parsed SRT per-path, so reusing the canonical path
                # directly may no-op silently on some Kodi builds.
                # The fresh `_final.he.srt` name guarantees a reload.
                _canonical_swap_succeeded = False
                if payload.get('success'):
                    try:
                        # USE THE PATH resolve() REPORTS. Recomputing it here
                        # was wrong twice over: translated_path() was called
                        # without tier=, while resolve() writes with tier='ar'
                        # whenever a gender reference was found (the default,
                        # and force-enabled by migration), and the source
                        # language was hardcoded 'en'. So this file did not
                        # exist on most jobs, the swap below was skipped, and
                        # the viewer kept the last progressive SLOT file --
                        # partly source text if the translation was
                        # interrupted. The recompute stays only as a fallback
                        # for a payload from an older resolve().
                        canonical = payload.get('path') or ''
                        if not canonical:
                            from resources.lib import cache as _cache
                            canonical = _cache.translated_path(
                                (info.get('imdb_id') or '').strip(),
                                info.get('season') or '',
                                info.get('episode') or '',
                                'en',
                                source_id=payload['source_id'])
                        if os.path.isfile(canonical):
                            # Name the delivered file after the source RELEASE so
                            # Kodi shows the full release name (not a hash); fall
                            # back to the source-id when no release is known.
                            _rel = kodi_utils.safe_release_filename(
                                payload.get('release') or '')
                            _final_name = (
                                _rel + '.he.srt' if _rel
                                else 'progressive_{0}_final.he.srt'.format(
                                    payload['source_id']))
                            _final_path = os.path.join(
                                kodi_utils.cache_dir(), _final_name)
                            try:
                                with open(canonical, 'rb') as _src_f:
                                    _bytes = _src_f.read()
                                _tmp_final = _final_path + '.aitmp'
                                with open(_tmp_final, 'wb') as _dst_f:
                                    _dst_f.write(_bytes)
                                os.replace(_tmp_final, _final_path)
                            except OSError as _we:
                                _safe_log(
                                    'translate_file fast done copy '
                                    'failed: {0}'.format(_we),
                                    level='WARNING')
                                _final_path = None
                            if (_final_path and _owns_translation_job(_job_token)
                                    and _timing_selection_current()):
                                # NOT gated on isPlayingVideo -- if
                                # the user paused mid-translation,
                                # setSubtitles is still useful for
                                # the resume.
                                #
                                # try/except is NOT the only guard we
                                # need, which is what this comment used
                                # to claim. setSubtitles() posts to the
                                # VideoPlayer thread and returns before
                                # the stream is registered, so it not
                                # raising proves nothing -- and reading
                                # the stream list on the next line
                                # returned the PRE-add list, so the
                                # "most-recently-added stream" picked
                                # below was really the last progressive
                                # SLOT, which the cleanup then deleted.
                                # Count before, wait for the count to
                                # grow, and only then claim success.
                                try:
                                    p = xbmc.Player()
                                    try:
                                        _before = len(
                                            p.getAvailableSubtitleStreams() or [])
                                    except Exception:
                                        _before = -1
                                    if (not _owns_translation_job(_job_token)
                                            or not _timing_selection_current()):
                                        return
                                    p.setSubtitles(_final_path)
                                    p.showSubtitles(True)
                                    if not _timing_selection_current():
                                        return
                                    # Explicit stream selection: when
                                    # the user already had a Hebrew
                                    # SRT loaded BEFORE picking
                                    # English for AI translation,
                                    # Kodi's language preference can
                                    # auto-revert to the FIRST Hebrew
                                    # stream after our setSubtitles
                                    # adds a second one. Forcing the
                                    # most-recently-added stream
                                    # (always ours) pins the active
                                    # selection to the translation we
                                    # just produced.
                                    _grew = False
                                    if _before >= 0:
                                        for _ in range(20):      # <= 1s
                                            xbmc.sleep(50)
                                            if (not _owns_translation_job(
                                                    _job_token)
                                                    or not _timing_selection_current()):
                                                return
                                            try:
                                                _streams = (
                                                    p.getAvailableSubtitleStreams()
                                                    or [])
                                            except Exception:
                                                break
                                            if len(_streams) > _before:
                                                try:
                                                    if (not _owns_translation_job(
                                                            _job_token)
                                                            or not _timing_selection_current()):
                                                        return
                                                    p.setSubtitleStream(
                                                        len(_streams) - 1)
                                                    _grew = True
                                                except Exception:
                                                    _grew = False
                                                break
                                    if not _grew and not _playing_now():
                                        # Nobody to strand: with no player
                                        # there is no stream pointing at a
                                        # slot file, so deleting is safe --
                                        # and is the outcome we want, or the
                                        # slots pile up on every job that
                                        # outlives playback.
                                        _grew = True
                                    elif not _grew:
                                        _safe_log(
                                            'translate_file: Kodi did not '
                                            'register the final subtitle '
                                            'stream -- keeping the progressive '
                                            'slots rather than deleting a file '
                                            'the player may still be on',
                                            level='WARNING')
                                    _registered_and_pinned = _grew
                                    _canonical_swap_succeeded = _grew
                                    if (_registered_and_pinned
                                            and _timing_selection_current()):
                                        kodi_utils.mark_subtitle_delivery_applied(
                                            canonical,
                                            selection=_timing_selection)
                                        kodi_utils.confirm_subtitle_sync_fix(
                                            canonical,
                                            selection=_timing_selection)
                                except Exception as _se:
                                    _safe_log(
                                        'translate_file fast done '
                                        'setSubtitles raised: {0}'
                                        .format(_se), level='DEBUG')
                    except Exception as _e:
                        _safe_log(
                            'translate_file fast done canonical '
                            'swap failed: {0}'.format(_e),
                            level='DEBUG')
                # Cleanup ONLY when the canonical swap succeeded. On
                # failure / abort the user's only Hebrew lives in the
                # .vN files; deleting them would strand Kodi pointing
                # at a removed file = no subtitles for the rest of
                # playback. The 180-day TTL prune sweeps them up
                # eventually if we don't.
                if (_canonical_swap_succeeded
                        and _owns_translation_job(_job_token)
                        and _timing_selection_current()):
                    try:
                        import glob as _glob
                        # Patterns cover legacy (_v*), the hash-named
                        # _a/_b slots AND the release-named slots. The
                        # clean <release>.he.srt _final stays as the
                        # canonical stream Kodi is on.
                        _patterns = _progressive_cleanup_patterns(
                            payload['source_id'],
                            payload.get('release') or '')
                        for _pat in _patterns:
                            for _stale in _glob.glob(
                                    os.path.join(
                                        kodi_utils.cache_dir(),
                                        _pat)):
                                try:
                                    os.remove(_stale)
                                except OSError:
                                    pass
                    except Exception:
                        pass
                _clear_translation_job(_job_token)
        except Exception as _e:
            _safe_log(
                'translate_file fast on_phase({0}) raised: {1}'.format(
                    phase, _e), level='WARNING')

    translated_path = None
    try:
        try:
            translated_path = translate.resolve(
                link, info, progress_cb=report,
                progressive_cb=on_phase,
                selection=_timing_selection,
                superseded=lambda: _job_superseded(_job_token))
        except Exception as e:
            _safe_log(
                'translate_file fast: resolve crashed: {0}'.format(e),
                level='ERROR')

        # Sentinel safety net. Two paths land us here without a
        # touched .ai_done:
        #   (1) resolve() hit an early cache return (translate.py
        #       cache-hit branches return BEFORE emitting first_ready)
        #       -- translated_path holds the cached Hebrew file.
        #   (2) first_ready threw on the fallback SRT write (disk
        #       full, permission denied) -- translated_path may
        #       still be None or, on later resolve() success, a path.
        # Either way, if no sentinel exists yet, DarkSubs would
        # poll for 300s and then give up. We avoid that by writing
        # whatever Hebrew we have to out_path and touching the
        # sentinel now.
        sentinel_path = out_path + '.ai_done'
        _delivery_before = None
        if not os.path.isfile(sentinel_path):
            try:
                if (translated_path
                        and os.path.isfile(translated_path)):
                    _delivery_before = (
                        kodi_utils.subtitle_sync_registration_baseline(
                            translated_path, selection=_timing_selection))
                    with open(translated_path, 'r',
                              encoding='utf-8',
                              errors='replace') as _f:
                        _content = _f.read()
                    try:
                        from resources.lib import srt as _srt
                        # Same shape as the delivery repair above, same reasons.
                        _ai = _srt.may_carry_arabic_leak(translated_path)
                        _cb = (_srt.strip_leaked_arabic(_content)
                               if _ai else _content)
                        if _ai:
                            _cb = _srt.strip_source_echo(_cb)
                        _content = _srt.clamp_cue_durations(
                            _srt.fix_rtl_punctuation(
                                _srt.normalize_glyphs(_cb)))
                    except Exception:
                        pass
                    _tmp_out = out_path + '.aitmp'
                    with open(_tmp_out, 'w',
                              encoding='utf-8') as _f:
                        _f.write(_content)
                    os.replace(_tmp_out, out_path)
                # Touch sentinel even if we couldn't write a usable
                # output -- letting DarkSubs's hook return quickly
                # is strictly better than the 300s hang.
                open(sentinel_path, 'w').close()
                if (_delivery_before is not None
                        and translated_path
                        and _timing_selection_current()):
                    if not kodi_utils.confirm_subtitle_sync_registration(
                        translated_path, selection=_timing_selection,
                            before=_delivery_before, timeout_ms=2000):
                        kodi_utils.abandon_subtitle_selection(
                            _timing_selection)
            except OSError as _e:
                _safe_log(
                    'translate_file fast: post-resolve sentinel '
                    'recovery failed: {0}'.format(_e),
                    level='ERROR')
    finally:
        if progress is not None:
            try:
                progress.close()
            except Exception:
                pass
        try:
            _clear_translation_job(_job_token)
        except Exception:
            pass


def _handle_darksubs_status(_params):
    """User-triggered self-test of the DarkSubs hook integration.
    Pops a dialog with a checklist explaining exactly what's
    working and what isn't. Triggered by the settings-menu entry
    that calls RunPlugin/RunScript with action=darksubs_status.
    """
    try:
        from resources.lib import darksubs_hook_diagnostics
    except Exception as e:
        xbmcgui.Dialog().ok(
            'Kodi POV IL', 'Internal error: {0}'.format(e))
        return
    darksubs_hook_diagnostics.run_full_check()


def _handle_purge_temp(_params):
    """Wipe ALL .srt files in special://temp/. Used to clear out
    stale subtitle leftovers from previous movies that Kodi keeps
    in temp and would otherwise leak into the next movie's
    subtitle search dialog."""
    try:
        from resources.lib import local_subs
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        return
    n = local_subs.purge_temp_subs()
    xbmcgui.Dialog().ok(
        'Kodi POV IL',
        'נמחקו {0} קבצי כתוביות מ-temp.'.format(n))


def _handle_open_pov_settings(_params):
    """Open POV's addon settings. Used by build home-screen buttons so
    users can quickly change Premium Expires Notification thresholds."""
    try:
        xbmc.executebuiltin('Addon.OpenSettings(plugin.video.pov)')
    except Exception as e:
        xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))


DEBRID_NOTICE_SERVICES = (
    ('Real-Debrid', 'rd.expires'),
    ('TorBox', 'tb.expires'),
    ('Premiumize', 'pm.expires'),
    ('AllDebrid', 'ad.expires'),
)

DEBRID_NOTICE_VALUES = (
    ('בכל כניסה לקודי', '0'),
    ('יום אחד לפני סיום', '1'),
    ('3 ימים לפני סיום', '3'),
    ('7 ימים לפני סיום', '7'),
    ('14 ימים לפני סיום', '14'),
    ('30 ימים לפני סיום', '30'),
    ('60 ימים לפני סיום', '60'),
    ('90 ימים לפני סיום', '90'),
    ('180 ימים לפני סיום', '180'),
    ('365 ימים לפני סיום', '365'),
)


def _pov_addon():
    try:
        return xbmcaddon.Addon('plugin.video.pov')
    except Exception:
        return None


def _format_bytes(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return str(value) if value not in (None, '') else ''
    units = ('B', 'KB', 'MB', 'GB', 'TB')
    index = 0
    while amount >= 1024 and index < len(units) - 1:
        amount /= 1024.0
        index += 1
    return ('{0:d}' if index == 0 else '{0:.1f}').format(
        int(amount) if index == 0 else amount) + ' ' + units[index]


def _torbox_api_get(token, path, params=None):
    import requests
    response = requests.get(
        'https://api.torbox.app/v1/api/' + path,
        headers={'Authorization': 'Bearer ' + token,
                 'User-Agent': 'Kodi POV IL'},
        params=params, timeout=20)
    response.raise_for_status()
    payload = response.json()
    return payload.get('data') if isinstance(payload, dict) and 'data' in payload else payload


def _torbox_usage_30(stats):
    if not isinstance(stats, dict):
        return None
    bandwidth = stats.get('bandwidth') or stats.get('bandwidths')
    if isinstance(bandwidth, list):
        values = []
        for item in bandwidth:
            if isinstance(item, dict) and item.get('bytes_downloaded') is not None:
                try:
                    values.append(int(item['bytes_downloaded']))
                except (TypeError, ValueError):
                    pass
        if values:
            return sum(values)
    general = stats.get('general')
    if isinstance(general, dict):
        for key in ('bytes_downloaded', 'total_downloaded',
                    'total_data_downloaded'):
            if key in general:
                return general[key]
    return None


def _handle_torbox_status(_params):
    """Preserve the TorBox account-status action used by home favourites."""
    pov = _pov_addon()
    if pov is None:
        xbmcgui.Dialog().ok('TorBox', 'plugin.video.pov not found.')
        return
    try:
        token = pov.getSetting('tb.token') or ''
    except Exception:
        token = ''
    if not token:
        xbmcgui.Dialog().ok('TorBox', 'TorBox is not connected in POV.')
        return
    try:
        account = _torbox_api_get(token, 'user/me') or {}
        stats = _torbox_api_get(token, 'user/stats', params={
            'general': 'true', 'bandwidth': 'true',
            'bandwidth_grouping': 'day'}) or {}
        if not isinstance(account, dict):
            raise ValueError('invalid account response')
    except Exception as exc:
        xbmcgui.Dialog().ok('TorBox', 'TorBox status failed: {0}'.format(exc))
        return
    from datetime import datetime
    expires_raw = account.get('premium_expires_at') or ''
    expires_label = expires_raw[:10] if isinstance(expires_raw, str) else ''
    days = ''
    if expires_raw:
        try:
            days = str((datetime.strptime(expires_raw, '%Y-%m-%dT%H:%M:%SZ')
                        - datetime.today()).days)
        except (TypeError, ValueError):
            pass
    plans = {0: 'Free', 1: 'Essential', 2: 'Pro', 3: 'Standard'}
    plan = plans.get(account.get('plan'), account.get('plan', ''))
    lines = [
        'Days Remaining: {0}'.format(days or 'N/A'),
        'Expires: {0}'.format(expires_label or 'N/A'),
        'Account: {0}'.format(account.get('email') or 'N/A'),
        'Username: {0}'.format(account.get('customer') or 'N/A'),
        'Status: {0}'.format(plan or 'N/A'),
        'Downloaded: {0}'.format(account.get('total_downloaded', 'N/A')),
        'שימוש 30 יום: {0}'.format(_format_bytes(_torbox_usage_30(stats)) or 'N/A'),
    ]
    body = '\n\n'.join(lines)
    dialog = xbmcgui.Dialog()
    try:
        dialog.textviewer('TORBOX', body)
    except Exception:
        dialog.ok('TORBOX', body)


def _handle_remember_source_status(_params):
    """Report the Wizard-owned POV capture hook and local remembered sources.

    The modular Wizard stores new records under its own addon_data folder.
    Older MoranSubs records remain visible during migration, read-only.
    """
    import glob
    import json

    def addon_setting(addon_id, key):
        try:
            return xbmcaddon.Addon(addon_id).getSetting(key) == 'true'
        except Exception:
            return False

    enabled = (addon_setting('plugin.program.kodipovilwizard',
                             'pov_remember_source') or
               addon_setting(ADDON_ID, 'remember_source'))
    try:
        pov_path = xbmcvfs.translatePath(
            xbmcaddon.Addon('plugin.video.pov').getAddonInfo('path'))
        source_file = os.path.join(
            pov_path, 'resources', 'lib', 'modules', 'sources.py')
        with open(source_file, 'r', encoding='utf-8-sig') as fh:
            source = fh.read()
        hooked = ('pov_source_remember.run_capture' in source and
                  'pov_source_remember.run_reorder' in source)
        hook_status = 'מותקן ✓' if hooked else 'לא זוהה; עדכן את POV דרך ה-Wizard'
    except (OSError, AttributeError):
        hook_status = 'לא ניתן לאמת כרגע את קובץ POV'

    records = []
    for addon_id in ('plugin.program.kodipovilwizard', ADDON_ID):
        try:
            folder = xbmcvfs.translatePath(
                'special://profile/addon_data/{0}/source_memory/'.format(addon_id))
            for path in glob.glob(os.path.join(folder, '*.json')):
                try:
                    with open(path, 'r', encoding='utf-8') as fh:
                        record = json.load(fh)
                    if isinstance(record, dict):
                        records.append((os.path.getmtime(path), record))
                except (OSError, ValueError):
                    pass
        except (OSError, AttributeError):
            pass
    lines = [
        'הגדרת "זכור מקור": ' + ('דלוקה ✓' if enabled else 'כבויה ✗'),
        'פאצ׳ הלכידה ב-POV: ' + hook_status,
        'רשומות מקומיות: ' + str(len(records)),
    ]
    if records:
        recent = max(records, key=lambda item: item[0])[1]
        lines.extend(('', 'אחרון שנשמר:',
                      'שם: ' + str(recent.get('name') or '?')[:60],
                      'איכות: ' + str(recent.get('quality') or '-'),
                      'ספק: ' + str(recent.get('provider') or '-')))
    elif enabled and hook_status == 'מותקן ✓':
        lines.extend(('', 'הכול מוכן; בחר מקור לניגון ובדוק שוב.'))
    body = '\n'.join(lines)
    try:
        xbmcgui.Dialog().textviewer('זכירת מקור — אבחון', body)
    except Exception:
        xbmcgui.Dialog().ok('זכירת מקור — אבחון', body)


def _translate_path(path):
    try:
        if xbmcvfs is not None:
            return xbmcvfs.translatePath(path)
    except Exception:
        pass
    return ''


def _notice_value_label(value):
    for label, stored in DEBRID_NOTICE_VALUES:
        if str(value) == stored:
            return label
    return '{0} ימים לפני סיום'.format(value)


def _handle_debrid_notice_settings(_params):
    """Build UI for debrid expiry notification thresholds.

    POV stores the values as rd/tb/pm/ad.expires, but some POV builds do
    not expose those settings in Addon.OpenSettings(). This dialog writes
    the same POV settings directly so the startup notifier can read them.
    """
    pov = _pov_addon()
    if pov is None:
        xbmcgui.Dialog().ok(
            'התראות מנוי',
            'לא נמצא plugin.video.pov. התקן/עדכן את הבילד ונסה שוב.')
        return

    dialog = xbmcgui.Dialog()
    service_rows = []
    for label, key in DEBRID_NOTICE_SERVICES:
        try:
            current = pov.getSetting(key) or '0'
        except Exception:
            current = '0'
        service_rows.append('{0}  -  {1}'.format(
            label, _notice_value_label(current)))

    idx = dialog.select('הגדרת התראות מנוי', service_rows)
    if idx < 0:
        return

    service_label, key = DEBRID_NOTICE_SERVICES[idx]
    options = [
        '{0} ({1})'.format(label, stored)
        for label, stored in DEBRID_NOTICE_VALUES
    ]
    value_idx = dialog.select(
        'מתי להתריע עבור {0}?'.format(service_label), options)
    if value_idx < 0:
        return

    value = DEBRID_NOTICE_VALUES[value_idx][1]
    try:
        pov.setSetting(key, value)
        # Kodi's legacy slider silently rejects values outside its schema.
        # setSetting returns None even on rejection, so verify the read-back.
        if pov.getSetting(key) != value:
            dialog.ok(
                'התראות מנוי',
                'הבחירה לא נשמרה. יש להשלים את עדכון הבילד, לסגור ולפתוח את Kodi ולבחור שוב.')
            return
    except Exception as e:
        xbmcgui.Dialog().ok(
            'התראות מנוי',
            'שמירת ההגדרה נכשלה: {0}'.format(e))
        return

    if value == '0':
        msg = '{0}: התראה בכל כניסה לקודי'.format(service_label)
    else:
        msg = '{0}: התראה רק כשנותרו עד {1} ימים'.format(
            service_label, value)
    try:
        from resources.lib import kodi_utils
        kodi_utils.notify(msg, title='התראות מנוי', time_ms=5000)
    except Exception:
        dialog.notification('התראות מנוי', msg, time=5000)


def _handle_connect_telegram(_params):
    """Log in to Telegram (phone -> SMS code -> 2FA) so the engine's Telegram
    channel source can search. Per-user, one-time; the session is saved."""
    try:
        from resources.lib import kodi_utils, subs_engine_bridge
        if not kodi_utils.get_bool('use_builtin_engine', False):
            xbmcgui.Dialog().ok(
                'MoranSubs — Telegram',
                'יש להפעיל קודם את "מנוע המקורות המובנה" בהגדרות.')
            return
        subs_engine_bridge.ensure_engine_settings()
        from resources.lib.subs_engine.sources import telegram as _tg
        _tg.login()
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('MoranSubs — Telegram',
                                'שגיאה: {0}'.format(str(e)[:200]))
        except Exception:
            pass


def _handle_telegram_test(_params):
    """Diagnose the Telegram connection and show the exact result in a dialog
    (so we can see WHY login/code-sending fails even with debug logging off).
    Optionally sends a real login code to a phone you enter."""
    try:
        from resources.lib import kodi_utils, subs_engine_bridge
        if not kodi_utils.get_bool('use_builtin_engine', False):
            xbmcgui.Dialog().ok('MoranSubs — Telegram',
                                'הפעל קודם את "מנוע המקורות המובנה".')
            return
        subs_engine_bridge.ensure_engine_settings()
        from resources.lib.subs_engine.sources import telegram as _tg
        phone = None
        if xbmcgui.Dialog().yesno(
                'בדיקת חיבור טלגרם',
                'לבדוק גם שליחת קוד התחברות? (יישלח קוד אמיתי לאפליקציית '
                'הטלגרם שלך). בחר "לא" כדי לבדוק רק חיבור.',
                nolabel='רק חיבור', yeslabel='כן, שלח קוד'):
            phone = (xbmcgui.Dialog().input(
                'מספר טלפון (05XXXXXXXX):') or '').strip()
            if phone.startswith('05') and len(phone) == 10:
                phone = '972' + phone[1:]
        result = _tg.diagnose(phone or None)
        xbmcgui.Dialog().textviewer('בדיקת חיבור טלגרם', result)
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('MoranSubs — Telegram',
                                'שגיאה: {0}'.format(str(e)[:200]))
        except Exception:
            pass


def _handle_logout_telegram(_params):
    """Clear the saved Telegram session."""
    try:
        from resources.lib.subs_engine.sources import telegram as _tg
        _tg.logout()
        xbmcgui.Dialog().notification('MoranSubs', 'התנתקת מטלגרם',
                                      time=3000)
    except Exception:
        pass


# _he_avail_store AND ITS HE_AVAIL_CACHE PATH USED TO LIVE HERE. Both were
# dead -- nothing called the function, nothing read the constant, and the only
# thing that named either was a comment in he_sub_match pointing here as the
# other writer of that cache.
#
# NOT HARMLESS DEAD CODE. It wrote `names` and `embedded` with no bound, and
# OVERWROTE the embedded list instead of unioning it: the two bugs the live
# warm path had to be fixed for, the second of which wiped a built-in-Hebrew
# flag the device had just detected itself. Anyone reviving it, or copying
# from it because it looked like the shorter version of the same job, would
# have brought both back. he_sub_match._store_avail is the one writer.


def _handle_he_avail(params):
    """Background warm of the source-screen "HEB NN%" badge -- runs in
    MoranSubs's own process (fire-and-forget), so NOTHING here blocks POV's
    source window. It gathers every Hebrew-availability source and writes the
    merged result to the shared cache the badge reads on the next open:
      * community pool + Wizdom (networked here now, NOT synchronously in POV's
        window -- that's what removed the multi-second source-list freeze);
      * the pool's embedded-Hebrew flags (releases known to ship a built-in
        Hebrew track) -> the "BUILT-IN 101%" badge;
      * OpenSubtitles (rotating keys, no shared-account load);
      * Ktuvit -- ONLY as a fallback when nothing else found Hebrew, and gated
        by `he_match_ktuvit`. Ktuvit runs on ONE shared, rate-limited account,
        so we must never hit it on every browse (that broke real downloads);
        the fallback-only guard + the 7-day warm cache keep it to a rare,
        bounded trickle for the exact case the user cares about (Hebrew that
        exists only on Ktuvit, not yet in the pool)."""
    try:
        import base64
        import json as _json
        blob = params.get('data') or ''
        if not blob:
            return
        info = _json.loads(base64.b64decode(blob).decode('utf-8'))
        # Delegate to the shared, parallelized warm in he_sub_match so the
        # RunScript fallback path and the in-service queue drainer run IDENTICAL
        # logic (pool+Wizdom fetched concurrently with OpenSubtitles, Ktuvit as a
        # gated shared-registry fallback, then written to the badge cache).
        from resources.lib import he_sub_match as _hsm
        _hsm.run_warm(info)
    except Exception as e:
        _safe_log('he_avail crashed: {0}'.format(e), level='WARNING')


def _handle_engine_test(_params):
    """Diagnostic for the built-in sources engine. Runs a real search for
    the currently-playing video and reports, per provider, how many results
    came back (or the exact exception), plus the final Hebrew candidates the
    bridge would surface. This is the tool to find out WHY the engine shows
    nothing -- import failure, a provider erroring, or genuinely no Hebrew
    subs for this title."""
    try:
        from resources.lib import kodi_utils, subs_engine_bridge
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('MoranSubs', 'Internal error: {0}'.format(e))
        except Exception:
            pass
        return

    lines = []
    on = kodi_utils.get_bool('use_builtin_engine', False)
    lines.append('מתג מנוע מובנה: ' + ('דלוק ✓' if on else 'כבוי ✗'))
    if not on:
        lines.append('')
        lines.append('הדלק את "השתמש במנוע המקורות המובנה" ונסה שוב.')
        _engine_test_show(lines)
        return

    info = kodi_utils.current_video_info()
    vd = subs_engine_bridge.build_video_data(info)
    lines.append('imdb: ' + (vd.get('imdb') or '-')
                 + ' | tmdb: ' + (vd.get('tmdb') or '-'))
    lines.append('כותרת: ' + (vd.get('title') or '-')[:50])
    lines.append('סוג: ' + vd.get('media_type', '-')
                 + ' | עונה/פרק: ' + str(vd.get('season') or '-')
                 + '/' + str(vd.get('episode') or '-'))
    if not (vd.get('imdb') or vd.get('tmdb') or vd.get('title')):
        lines.append('')
        lines.append('אין מטא-דאטה מהנגן. הרץ בזמן שסרט/פרק מתנגן.')

    # Populate the engine's internal settings before importing it (general.py
    # reads max_search_time at module load -> would crash on '').
    try:
        subs_engine_bridge.ensure_engine_settings()
    except Exception:
        pass

    # Try to import the engine -- the single most likely failure point.
    engine = None
    try:
        from resources.lib.subs_engine import engine as _engine
        engine = _engine
        lines.append('')
        lines.append('טעינת המנוע: ✓')
    except Exception as e:
        lines.append('')
        lines.append('טעינת המנוע נכשלה ✗:')
        lines.append('  ' + repr(e)[:200])
        _engine_test_show(lines)
        return

    # Run each ENABLED provider directly (sequential, so we can attribute
    # results/errors precisely) and report counts.
    providers = [
        ('ktuvit', 'ktuvit'), ('wizdom', 'wizdom'),
        ('telegram', 'telegram'), ('opensubtitles', 'opensubtitles'),
        ('yify', 'yify'), ('subsource', 'subsource'),
        ('subscene', 'subscene'), ('bsplayer', 'bsplayer'),
    ]
    lines.append('')
    lines.append('תוצאות לפי ספק:')
    import time as _t
    for setting_id, modname in providers:
        if not kodi_utils.get_bool(setting_id, False):
            lines.append('  {0}: (כבוי)'.format(modname))
            continue
        try:
            mod = __import__(
                'resources.lib.subs_engine.sources.' + modname,
                fromlist=[modname])
        except Exception as e:
            lines.append('  {0}: יבוא נכשל - {1}'.format(
                modname, repr(e)[:80]))
            continue
        try:
            mod.global_var = []
        except Exception:
            pass
        t0 = _t.time()
        try:
            try:
                mod.get_subs(vd)
            except TypeError:
                mod.get_subs(vd, False)
            n = len(getattr(mod, 'global_var', []) or [])
            lines.append('  {0}: {1} תוצאות ({2:.1f}s)'.format(
                modname, n, _t.time() - t0))
        except Exception as e:
            lines.append('  {0}: שגיאה - {1}'.format(
                modname, repr(e)[:80]))

    # Final: what the bridge would surface (Hebrew only, after filtering).
    try:
        cands = subs_engine_bridge.search(info)
        lines.append('')
        lines.append('כתוביות עברית שיוצגו: {0}'.format(len(cands)))
        for c in cands[:6]:
            lines.append('  • ' + (c.get('filename') or '')[:70])
    except Exception as e:
        lines.append('')
        lines.append('bridge.search נכשל: ' + repr(e)[:150])

    _engine_test_show(lines)


def _engine_test_show(lines):
    body = '\n'.join(lines)
    try:
        xbmcgui.Dialog().textviewer('בדיקת מנוע מקורות', body)
    except Exception:
        try:
            xbmcgui.Dialog().ok('בדיקת מנוע מקורות', body)
        except Exception:
            pass


def _handle_choose_subs(params):
    """Open the subtitle chooser for the player's 'בחר כתוביות' button.

    On FENtastic we open Kodi's NATIVE subtitle window -- that's Tal's own
    redesigned DialogSubtitles, the real thing, so it stays exactly as he made
    it. On every OTHER skin (Estuary / Arctic Fuse 3 / ...) the native
    dialog is plain, so we open our self-contained WindowXMLDialog instead, which
    brings the same gorgeous look everywhere. Both flows use the same candidate
    list + background AI translation. Guarded fallbacks at each step."""
    skin = ''
    if xbmc is not None:
        try:
            skin = (xbmc.getSkinDir() or '').strip()
        except Exception:
            skin = ''
    # FENtastic -> Tal's native window (unchanged).
    if skin == 'skin.fentastic' and xbmc is not None:
        try:
            xbmc.executebuiltin('ActivateWindow(SubtitleSearch)')
            return
        except Exception as e:
            _safe_log('open SubtitleSearch failed: {0}'.format(e),
                      level='WARNING')
    # Other skins -> our rich custom window.
    opened = False
    try:
        from resources.lib import subs_chooser
        opened = subs_chooser.show()
    except Exception as e:
        _safe_log('choose_subs failed: {0}'.format(e), level='WARNING')
    if not opened and xbmc is not None:
        try:
            xbmc.executebuiltin('ActivateWindow(SubtitleSearch)')
        except Exception:
            pass




# Release-666 MDBList connection contract; paired key is validated before POV writes.
ACCTMGR_ADDON_ID = 'script.module.acctmgr'
POV_ADDON_ID = 'plugin.video.pov'


def _mdblist_pov_addon():
    try:
        import xbmcaddon as _mx
        return _mx.Addon('plugin.video.pov')
    except Exception:
        return None


def _mdblist_push_to_acctmgr(key, username):
    """Hand a freshly paired MDBList key to Account Manager so it lands in
    every add-on AM supports (Umbrella, Coalition, TMDb Helper, POV...) rather
    than in POV alone.

    We keep our own QR pairing rather than AM's -- AM's MDBList authorisation
    is a bare keyboard prompt for the API key, with no phone pairing at all --
    and only hand it the finished, validated key afterwards.

    Best-effort by design: a failure here costs the user nothing they had
    before, so it must never turn a successful POV connect into a visible
    error. Returns True only when AM was updated AND its sync was started.

    Deliberately NOT mirrored on disconnect: AM's mdblist_auth() pushes
    whatever key it holds and, for POV, also sets watched_indicators=2 with
    mdbl_indicators_active=true. Running it with a BLANK key would point POV's
    watched-status provider at MDBList with no key -- precisely the
    inconsistent state _mdblist_apply_connect goes out of its way to prevent.
    So disconnect clears AM's own two settings and stops there; the other
    add-ons keep their key until an explicit revoke inside Account Manager."""
    if not (key or '').strip():
        return False
    try:
        import xbmcaddon as _mx
        _mx.Addon(ACCTMGR_ADDON_ID)
    except Exception:
        return False                      # AM not installed -- nothing to do
    try:
        from resources.lib import addon_settings_safe
        _changed, _restored, failed = addon_settings_safe.apply(
            ACCTMGR_ADDON_ID,
            (('mdblist.apikey', key.strip()),
             ('mdblist.username', username or '')))
    except Exception as e:
        _safe_log('mdblist -> acctmgr write failed: {0}'.format(e),
                  level='WARNING')
        return False
    if failed:
        _safe_log('mdblist -> acctmgr did not stick: {0}'.format(failed),
                  level='WARNING')
        return False
    return True


def _mdblist_acctmgr_resync():
    """Start Account Manager's own MDBList sync.

    Fired LAST, after every dialog of ours has closed, and never before.
    AM's mdblistReSync branch ends with `xbmc.sleep(3000)` then
    `control.openSettings()` -- so roughly six seconds after it is spawned it
    puts its own settings window on screen, over whatever is there. Spawning
    it before our dialogs meant AM's settings jumped on top of the Umbrella
    question while the user was still reading it, which is exactly what was
    reported: the question appeared and was gone before it could be answered.
    We cannot stop AM opening its settings -- that is its code -- but we can
    make sure nothing of ours is still on screen when it does."""
    try:
        import xbmc as _mxbmc
        _mxbmc.executebuiltin(
            'RunScript({0},action=mdblistReSync)'.format(ACCTMGR_ADDON_ID))
        return True
    except Exception as e:
        _safe_log('mdblist acctmgr resync failed to start: {0}'.format(e),
                  level='WARNING')
        return False


def _mdblist_clear_acctmgr():
    """Blank Account Manager's own MDBList settings on disconnect, so AM stops
    reporting a connection it no longer has. See the note in
    _mdblist_push_to_acctmgr for why no AM sync is run here."""
    try:
        import xbmcaddon as _mx
        _mx.Addon(ACCTMGR_ADDON_ID)
    except Exception:
        return False
    try:
        from resources.lib import addon_settings_safe
        _changed, _restored, failed = addon_settings_safe.apply(
            ACCTMGR_ADDON_ID,
            (('mdblist.apikey', ''), ('mdblist.username', '')))
        return not failed
    except Exception as e:
        _safe_log('mdblist acctmgr clear failed: {0}'.format(e),
                  level='WARNING')
        return False


def _mdblist_get_token():
    a = _mdblist_pov_addon()
    if not a:
        return ''
    try:
        return (a.getSetting('mdblist.token') or '').strip()
    except Exception:
        return ''


def _mdblist_pov_write(pairs):
    """Write (key, value) pairs into POV's settings THROUGH addon_settings_safe.

    These four writes are the last bare `xbmcaddon.Addon(other).setSetting()`
    calls left in the add-on, and they predate the wrapper. Kodi's setSetting
    is not a targeted write: it re-serialises the WHOLE of POV's settings.xml
    around every call, and any stored value that no longer satisfies its
    definition's constraints comes back as the DEFAULT. So connecting MDBList
    could silently reset a POV setting nobody named -- which is the same class
    of bug as the "the update reset my settings" report that produced the
    wrapper in the first place. Rare (it only fires on connect/disconnect) and
    silent, which is exactly why it is worth closing rather than leaving.

    Returns the list of keys that did NOT land, so callers can gate on it the
    way they gated on the old hard read-back."""
    try:
        from resources.lib import addon_settings_safe
        _changed, _restored, failed = addon_settings_safe.apply(
            POV_ADDON_ID, tuple(pairs))
        return list(failed)
    except Exception as e:
        _safe_log('mdblist POV write failed: {0}'.format(e), level='WARNING')
        return [k for k, _v in pairs]


def _mdblist_apply_connect(key, username):
    """Persist a validated phone-pairing API key with the correct auth mode.

    Verify the token before clearing obsolete OAuth refresh/expiry fields,
    then verify the account and watched-provider settings. Roll back the six
    affected fields if a later write fails; unrelated settings and the
    profile's watched/progress databases are not changed. The caller refreshes
    the personal rows only after the whole connection has been saved.
    """
    addon = _mdblist_pov_addon()
    if addon is None:
        return False
    keys = ('mdblist.token', 'mdblist.refresh', 'mdblist.expires', 'mdblist_user',
            'mdbl_indicators_active', 'watched_indicators')
    try:
        before = tuple((name, addon.getSetting(name) or '') for name in keys)
    except Exception:
        before = ()
    if _mdblist_pov_write((('mdblist.token', (key or '').strip()),)):
        return False                       # leave every aux setting untouched
    # Phone pairing validates an API key, not an OAuth access token. POV uses
    # the presence of the refresh field to choose Bearer versus apikey.
    failed = _mdblist_pov_write((('mdblist.refresh', ''), ('mdblist.expires', '0')))
    if not failed:
        failed = _mdblist_pov_write((('mdblist_user', username or ''),
                                    ('mdbl_indicators_active', 'true'),
                                    ('watched_indicators', '2')))
    if failed:
        if before:
            _mdblist_pov_write(before)
        return False
    return True


def _mdblist_apply_disconnect():
    """Clear both authentication modes and deactivate the watched provider.

    Returns success only when both the token and OAuth refresh field are
    verified empty. History and bookmarks remain in the profile.
    """
    if _mdblist_pov_addon() is None:
        return False
    failed = _mdblist_pov_write((('mdblist_user', ''),
                                 ('mdblist.token', ''),
                                 ('mdblist.refresh', ''),
                                 ('mdblist.expires', '0'),
                                 ('mdbl_indicators_active', 'false'),
                                 ('watched_indicators', '0')))
    return not any(name in failed for name in ('mdblist.token', 'mdblist.refresh'))


def _handle_connect_mdblist(_params):
    """MDBList API-key setup, from POV's My Services (injected forwarder) or
    RunScript action=connect_mdblist. Pair from a phone (QR) or type the key;
    validate against MDBList; store into POV's `mdblist.token`."""
    try:
        from resources.lib import kodi_utils, gemini_pair, mdblist_pair
    except Exception as e:
        try:
            xbmcgui.Dialog().ok('Kodi POV IL', 'Internal error: {0}'.format(e))
        except Exception:
            pass
        return
    if _mdblist_get_token():
        _mdblist_menu_existing(kodi_utils, gemini_pair, mdblist_pair)
    else:
        _mdblist_menu_new(kodi_utils, gemini_pair, mdblist_pair)


def _mdblist_menu_existing(kodi_utils, gemini_pair, mdblist_pair):
    options = [
        'בדיקת החיבור',
        'החלפת המפתח',
        'ניתוק',
    ]
    try:
        choice = xbmcgui.Dialog().select('MDBList - מה לעשות?', options)
    except Exception:
        choice = -1
    if choice < 0:
        return
    if choice == 0:
        _mdblist_test_show(mdblist_pair)
        return
    if choice == 1:
        # Replace: like Gemini, don't clear the working key up front -- the new
        # one only overwrites once it validates + saves in _test_save_mdblist.
        _mdblist_menu_new(kodi_utils, gemini_pair, mdblist_pair)
        return
    if choice == 2:
        if xbmcgui.Dialog().yesno('Kodi POV IL', 'לנתק את MDBList?'):
            if _mdblist_apply_disconnect():
                try:
                    _mdblist_clear_acctmgr()
                except Exception as e:
                    _safe_log('mdblist acctmgr clear failed: {0}'.format(e),
                              level='WARNING')
                kodi_utils.notify('MDBList נותק', time_ms=3000)
            else:
                xbmcgui.Dialog().ok(
                    'MDBList - ניתוק נכשל',
                    'לא הצלחנו לעדכן את הגדרות POV.\n\n'
                    'ודא שהתוסף POV (plugin.video.pov) מותקן, נסה לסגור את '
                    'Kodi לחלוטין ולהפעיל מחדש, ואז לחזור לכאן.')


def _mdblist_test_show(mdblist_pair):
    ok = mdblist_pair.validate_key(_mdblist_get_token())
    if ok is True:
        body = '✓ החיבור תקין. MDBList מחובר.'
    elif ok is False:
        body = 'המפתח נדחה ע"י MDBList. כדאי להחליף אותו.'
    else:
        body = 'לא ניתן לאמת כרגע (בעיית רשת?). נסה שוב מאוחר יותר.'
    try:
        xbmcgui.Dialog().ok('MDBList - בדיקת חיבור', body)
    except Exception:
        pass


def _mdblist_menu_new(kodi_utils, gemini_pair, mdblist_pair):
    options = [
        'חיבור מהטלפון (סריקת QR)',
        'הזנת המפתח ידנית',
    ]
    try:
        choice = xbmcgui.Dialog().select('MDBList - איך להתחבר?', options)
    except Exception:
        choice = -1
    if choice < 0:
        return
    if choice == 0:
        _mdblist_pair_flow(kodi_utils, gemini_pair, mdblist_pair)
        return
    if choice == 1:
        _mdblist_type_flow(kodi_utils, mdblist_pair)


def _mdblist_pair_flow(kodi_utils, gemini_pair, mdblist_pair):
    """Shared pair server with the MDBList form: show the QR, poll, validate,
    save."""
    try:
        ps = gemini_pair.PairServer(html_form=mdblist_pair.MDBLIST_FORM)
    except Exception as e:
        xbmcgui.Dialog().ok(
            'Kodi POV IL',
            'נכשלה הפעלת שרת התאמה: {0}\n\n'
            'אפשר לחזור לתפריט ולבחור "הזנה ידנית" במקום.'
            .format(str(e)[:80]))
        return
    key = _run_pair_qr(ps, 'MDBList - התאמה מטלפון', service='mdblist')
    if not key:
        return
    _test_save_mdblist(kodi_utils, mdblist_pair, key)


def _mdblist_type_flow(kodi_utils, mdblist_pair):
    """Typed-input flow: like Gemini's, validate before save with a retry loop.
    Manual entry has no phone-side pre-validation, so (unlike the QR flow) an
    unverified key is never stored -- retry=True makes _test_save_mdblist offer
    a retry instead of saving on a bad/ambiguous result."""
    xbmcgui.Dialog().ok(
        'MDBList - איך משיגים API key',
        'פתח בדפדפן (במחשב/טלפון):\n'
        '   https://mdblist.com/preferences\n\n'
        'העתק את ה-API key והדבק במסך הבא.')
    while True:
        try:
            key = (xbmcgui.Dialog().input('MDBList API Key:') or '').strip()
        except Exception:
            key = ''
        if not key:
            return
        res = _test_save_mdblist(kodi_utils, mdblist_pair, key, retry=True)
        if res != 'retry':
            return


def _mdblist_reject(reason, retry):
    """Bad/unverifiable key: don't save. When retry is True (manual entry) offer
    a retry loop and return 'retry'/'cancel'; otherwise just report and 'cancel'."""
    if retry:
        again = xbmcgui.Dialog().yesno(
            'MDBList - בדיקה נכשלה',
            reason + '\n\nלנסות שוב?',
            nolabel='ביטול', yeslabel='נסה שוב')
        return 'retry' if again else 'cancel'
    xbmcgui.Dialog().ok(
        'MDBList - בדיקה נכשלה',
        reason + '\n\nהעתק אותו שוב במלואו מ-mdblist.com/preferences ונסה שוב.')
    return 'cancel'


def _mdblist_surface_lists():
    """Refresh the modular Wizard's service cache and dynamic home tiles.

    The old MoranSubs patchers are not part of this architecture. The Wizard
    already installed POV's list actions; its visibility manager owns the
    connected-service filter and the favourites refresh for four skins.
    """
    try:
        import sys as _sys
        from resources.lib import addon_presence
        patch_dir = addon_presence.place(
            xbmcvfs.translatePath, 'special://home/addons/plugin.program.kodipovilwizard/'
            'resources/libs/patches/')
        if patch_dir not in _sys.path:
            _sys.path.append(patch_dir)
        import pov_visibility_mgr
        pov_visibility_mgr.invalidate()
        pov_visibility_mgr._trigger_favourites_refresh()
    except Exception as exc:
        _safe_log('MDBList home refresh delayed: {0}'.format(exc),
                  level='WARNING')


def _test_save_mdblist(kodi_utils, mdblist_pair, key, retry=False):
    """Validate the key against MDBList, then store it with the SAME side-effects
    POV's native MDBList connect applies (account name, token, watched-indicator
    active, watched-status provider). Returns 'ok' / 'cancel' / 'retry'.

      status True  -> save + success                                   -> 'ok'
      status False -> reject (never saved)                             -> retry/'cancel'
      status None  -> transient. From the QR flow (retry=False) the phone
                      already validated the key, so save anyway with a soft
                      note ('ok'); from manual entry (retry=True) there was no
                      pre-validation, so don't save -- offer a retry.
    """
    kodi_utils.notify('MDBList: בודק...', time_ms=2000)
    status, username = mdblist_pair.validate_key_full(key)

    if status is False:
        return _mdblist_reject('המפתח נדחה ע"י MDBList.', retry)
    if status is None and retry:
        return _mdblist_reject(
            'לא הצלחנו לאמת את המפתח מול MDBList (בעיית רשת?).', retry)

    # status is True, or (status is None from the already-phone-validated QR
    # flow) -> commit POV's native connect settings.
    if not _mdblist_apply_connect(key, username):
        xbmcgui.Dialog().ok(
            'MDBList - שמירה נכשלה',
            'המפתח אומת, אבל לא הצלחנו לשמור אותו בהגדרות POV.\n\n'
            'ודא שהתוסף POV (plugin.video.pov) מותקן, נסה לסגור את Kodi '
            'לחלוטין ולהפעיל מחדש, ואז לחזור לכאן.')
        return 'cancel'

    # Belt and braces: the connect has already succeeded and been persisted at
    # this point, so nothing cosmetic below it may be able to turn that into a
    # failure the user sees.
    try:
        _mdblist_surface_lists()
    except Exception as e:
        _safe_log('mdblist surfacing after connect failed: {0}'.format(e),
                  level='WARNING')
    spread = False
    try:
        spread = _mdblist_push_to_acctmgr(key, username)
    except Exception as e:
        _safe_log('mdblist -> acctmgr push failed: {0}'.format(e),
                  level='WARNING')

    if status is None:
        xbmcgui.Dialog().ok(
            'MDBList',
            'המפתח נשמר. לא הצלחנו לאמת אותו כרגע מול MDBList (רשת?), '
            'אבל הוא ייבדק בשימוש.\n\n'
            'סטטוס הצפייה וההמשך-צפייה יסופקו כעת ע"י MDBList '
            '(ניתן לשנות ב-POV: Features / Watched Indicators).')
    else:
        xbmcgui.Dialog().ok(
            'MDBList',
            '✓ החיבור הצליח. MDBList מחובר.\n\n'
            'סטטוס הצפייה וההמשך-צפייה יסופקו כעת ע"י MDBList '
            '(ניתן לשנות ב-POV: Features / Watched Indicators).'
            + ('\n\nהמפתח מסונכרן כעת גם לשאר התוספים.' if spread else '')
            + '\n\nאם הרשימות לא מופיעות מיד, ייתכן שיהיה צורך להפעיל מחדש '
              'את POV.')
    # Last of all -- see _mdblist_acctmgr_resync for why the order matters.
    if spread:
        _mdblist_acctmgr_resync()
    return 'ok'


def _handle_prepare_build_skin(params):
    import re
    key = params.get('request', '')
    if not re.fullmatch(r'POVIL\.BuildSkin\.[0-9a-f]{32}', key):
        return
    state = 'failed'
    try:
        from resources.lib import af3_home_patcher
        if xbmc.getSkinDir() != 'skin.arctic.fuse.3':
            # The Wizard (0.5.115) asks before it brings the skin: everything is laid out while nobody sees it.
            if params.get('skin') == 'skin.arctic.fuse.3' and af3_home_patcher.prepare_unseen():
                state = 'ready'
        elif params.get('prepared') and af3_home_patcher.was_prepared():
            if af3_home_patcher.rows_stand():
                state = 'ready'
        elif af3_home_patcher.ensure_patched() in ('patched_rebuilt', 'already_patched'):
            state = 'ready'
    finally:
        xbmcgui.Window(10000).setProperty(key, state)


def main():
    if xbmc is None:
        _safe_log('default.py invoked outside Kodi -- nothing to do',
                  level='WARNING')
        return

    try:
        from resources.lib import safe_labels       # before anything is read: Kodi 21 can fall over a new question
    except Exception:
        pass

    try:
        handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
    except (ValueError, TypeError):
        handle = -1

    params = _parse_query()
    action = (params.get('action') or 'search').lower()

    try:
        if action == 'prepare_build_skin':
            _handle_prepare_build_skin(params)
        elif action == 'tonight':
            from resources.lib.tonight.ui import run
            run()
        elif action == 'search':
            _handle_search(handle, params)
        elif action == 'manualsearch':
            _handle_manualsearch(handle, params)
        elif action == 'download':
            _handle_download(handle, params)
        elif action == 'open_aistudio':
            _handle_open_aistudio(params)
        elif action == 'test_connection':
            _handle_test_connection(params)
        elif action == 'connect_gemini':
            _handle_connect_gemini(params)
        elif action == 'connect_mdblist':
            _handle_connect_mdblist(params)
        elif action == 'mdblist_mirror_umbrella':
            # POV has just finished its own MDBList authorisation (or revoked
            # it). Hand the access token to Umbrella so one authorisation
            # covers both.
            #
            # `connected=1` is set by the Connect Services row itself, and
            # ONLY when POV's token actually changed across POV's own set() --
            # so it means a human authorised the service, not that they
            # declined a confirmation and not that POV rotated the token on
            # its own timer. Both of those were tried as signals from out here
            # and both silently reverted settings people had chosen; this one
            # is measured at the click rather than inferred after it. Nothing
            # else in the build may pass it.
            connected = params.get('connected') == '1'
            try:
                from resources.lib import mdblist_umbrella_mirror
                _safe_log('mdblist mirror: '
                          + mdblist_umbrella_mirror.mirror(reclaim=connected))
            except Exception as e:
                _safe_log('mdblist mirror failed: {0}'.format(e),
                          level='WARNING')
        elif action == 'search_provider':
            _handle_search_provider(params)
        elif action == 'show_gemini_usage':
            _handle_show_gemini_usage(params)
        elif action == 'open_tmdb_notice':
            _handle_open_tmdb_notice(params)
        elif action == 'clear_cache':
            _handle_clear_cache(params)
        elif action == 'pool_share_cache':
            _handle_pool_share_cache(params)
        elif action == 'pool_share_cache_run':
            _handle_pool_share_cache_run(params)
        elif action == 'purge_temp':
            _handle_purge_temp(params)
        elif action == 'translate_file':
            _handle_translate_file(params)
        elif action == 'bg_translate_picker':
            _handle_bg_translate_picker(params)
        elif action == 'own_hebrew':
            _handle_own_hebrew(params)
        elif action == 'darksubs_status':
            _handle_darksubs_status(params)
        elif action == 'open_pov_settings':
            _handle_open_pov_settings(params)
        elif action == 'debrid_notice_settings':
            _handle_debrid_notice_settings(params)
        elif action == 'torbox_status':
            _handle_torbox_status(params)
        elif action == 'remember_source_status':
            _handle_remember_source_status(params)
        elif action == 'he_avail':
            _handle_he_avail(params)
        elif action == 'engine_test':
            _handle_engine_test(params)
        elif action == 'connect_telegram':
            _handle_connect_telegram(params)
        elif action == 'logout_telegram':
            _handle_logout_telegram(params)
        elif action == 'telegram_test':
            _handle_telegram_test(params)
        elif action == 'choose_subs':
            _handle_choose_subs(params)
        else:
            _safe_log('unknown action: ' + action, level='WARNING')
            if handle >= 0:
                xbmcplugin.endOfDirectory(handle)
    except Exception as e:
        _safe_log('main crashed: {0}'.format(e), level='ERROR')
        try:
            if handle >= 0:
                xbmcplugin.endOfDirectory(handle)
        except Exception:
            pass


if __name__ == '__main__':
    try:
        from resources.lib.closing import watch
    except ImportError:
        main()
    else:
        with watch():
            main()
