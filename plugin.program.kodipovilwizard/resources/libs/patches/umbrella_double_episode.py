"""Files that hold two (or three) episodes, in Umbrella (Wizard 0.5.81) -- what pov_double_episode does for POV
(Wizard 0.5.76-0.5.80), for Umbrella 6.8's sources and player. The owner, 9 Dec 2026: "of course Umbrella too".

Umbrella names a source's file the same way (CocoScrapers' 'name', a pack marked by 'package'), so the order and the
names are pov_double_episode's own:
- order(): play() before the list / autoplay, and preResolve() (the next episode's sources): a file that starts at the
  episode asked for goes after the single episodes of its quality (720p at the least), one that starts at an earlier
  episode last; both carry "E01-E02" on the info line ('info' here). The list window keeps the order.
- stamp(): play_source(), before the resume point is read: the file that plays -- the source Umbrella resolved
  (pov_source_remember publishes its name and link on every path), else the name of the file the link ends with (the
  next episode Umbrella resolved ahead) -- holds the episode asked for and another. Published (pending) for the
  subtitles, as POV's.
- started(): onAVStarted, before Umbrella's own resume: the parts by the file's chapters (else the even split), a file
  shorter than 55% of its episodes' runtimes played as it is. Umbrella's player reads the clock in many places
  (getWatchedPercent, getRemainingTime, the scrobbles, the skip-intro check, the resume seek), so this player's
  getTime / getTotalTime / seekTime count within the part that plays: every one of them is the episode's -- its 85%
  watched mark, its resume point, its Trakt percent, IntroDB's times of a later part. A later part with no resume point
  starts 3% before its estimated start (a chapter there moves it back, never forward).
- tick(): keepAlive, once a second after its clock read: the episode follows the file (POV's 0.5.80): a later part the
  play goes on into is played as that episode -- the part left gets Umbrella's own end of an item for its own times
  (_sendFinishedItemState: the local resume point, each service's scrobble, the watched mark), then season / episode /
  name are the new one's. Umbrella's next episode is the one after the file (its playlist is built from the file's last
  episode, playlist_before/after) and its Play Next window waits for the file's last part.
- ended(): right after keepAlive (the item's end already sent): the property cleared, the player's own clock back.
Not where Umbrella maps a show's numbers (episode_mapping: Monster, Bake Off, ...): a part there is not one episode.
"""
import json
import sys
import time

import pov_double_episode as de

ATTR = '_povil_double'
PLACE = '_povil_place'                                # where "change source" goes on (source_place)
OVERLAY = 'plugin.video.umbrella.player.overlay'      # keepAlive's "marked watched" flag (Home window)
CLOCK = ('getTime', 'getTotalTime', 'seekTime')


def order(items, season, episode):
    """Umbrella's play() / preResolve(): the list reordered in place (see the module's doc)."""
    try:
        if items and season not in (None, '') and episode not in (None, ''):
            de.arrange(items, int(season), int(episode), key='info')
    except Exception as exc:
        de._log('Umbrella order failed: %s' % exc)


def _window():
    import xbmcgui
    return xbmcgui.Window(10000)


def _mapped(tmdb):
    try:
        from resources.lib.modules import episode_mapping
        return bool(tmdb) and bool(episode_mapping.supported(tmdb))
    except Exception:
        return False


def _picked(url):
    """The name of the source that plays: pov_source_remember publishes it with its link on every path that resolves a
    source (the list, autoplay, the remembered one); a link resolved ahead (the next episode) has its file's name."""
    try:
        win = _window()
        if url and win.getProperty('pov_picked_source_url') == url:
            return win.getProperty('pov_picked_source_name') or ''
    except Exception:
        pass
    return ''


def _hand_over(player):
    """play_source() for a source picked for "change source" (Wizard 0.5.108, source_place): the film goes on where it
    stood. Umbrella reads `argv` right after this: with resume:true it asks nothing (its own place is an older one)."""
    try:
        import source_place
        place = source_place.asked(getattr(player, 'tmdb', None), getattr(player, 'season', None),
                                   getattr(player, 'episode', None))
        setattr(player, PLACE, place)
        if place:
            sys.argv[3:4] = ['resume:true']
            de._log('Umbrella: change source: goes on at %d of %d s' % place)
    except Exception as exc:
        de._log('Umbrella change source failed: %s' % exc)


def _go_on(player):
    """onAVStarted, before Umbrella's own resume: that one seeks to this place of the file's real length."""
    place = getattr(player, PLACE, None)
    if not place:
        return
    setattr(player, PLACE, None)
    import source_place
    value = source_place.percent(place)
    try:
        total = float(player.getTotalTime() or 0)
        if total > 0 and not getattr(player, ATTR, None):       # (a file of several episodes: percent of the part)
            value = 100.0 * source_place.within(place, total) / total
    except Exception:
        pass
    player.trakt_resume_percent = player.mdblist_resume_percent = player.resume_percent = value
    if str(getattr(player, 'offset', '0') or '0') in ('0', '0.0'):
        player.offset = '1'             # (anything but its '0': there is a place)


def stamp(player, url):
    """play_source(), before the resume point is read (see the module's doc)."""
    _hand_over(player)
    try:
        _reset(player)
        if getattr(player, 'media_type', None) != 'episode':
            return
        season, episode = int(player.season), int(player.episode)
        tmdb = str(getattr(player, 'tmdb', '') or '')
        if _mapped(tmdb):
            return
        sp = None
        for name in (_picked(url), de.link_name(url)):
            sp = de.span(name, season) if name else None
            if sp:
                break
        if not sp or not sp[0] <= episode <= sp[1]:
            return
        try:
            runtime = float((getattr(player, 'meta', None) or {}).get('duration') or 0)
        except (TypeError, ValueError):
            runtime = 0.0
        d = {'first': sp[0], 'last': sp[1], 'episode': episode, 'season': season, 'tmdb': tmdb,
             'runtime': runtime * (sp[1] - sp[0] + 1), 'queue_by': time.monotonic() + 30}
        setattr(player, ATTR, d)
        de._publish(_identity(d, pending=1))
        de._log('Umbrella: S%02dE%02d plays from a file of E%02d-E%02d' % (season, episode, sp[0], sp[1]))
    except Exception as exc:
        de._log('Umbrella stamp failed: %s' % exc)


def _identity(d, **extra):
    value = {'tmdb': d['tmdb'], 'season': d['season'], 'first': d['first'], 'last': d['last'], 'episode': d['episode']}
    value.update(extra)
    return value


def playlist_before(player):
    """play_source(), right before addEpisodetoPlaylist(): it waits for the parts (started()), which tell whether the
    next episode is the one after the file's last or -- the file holds one episode after all -- after the episode asked
    for (the reviewer: queued at once, a short file "E01E02" would have skipped episode 2)."""
    d = getattr(player, ATTR, None)
    if d and getattr(player, 'enable_playnext', False):
        d['deferred'] = True
        player.enable_playnext = False


def playlist_after(player):
    d = getattr(player, ATTR, None)
    if d and d.get('deferred'):
        player.enable_playnext = True


def _queue(player, d, episode):
    """Umbrella's own addEpisodetoPlaylist(), deferred by playlist_before(), for the episode after `episode`."""
    if not d.pop('deferred', False):
        return
    asked = player.episode
    try:
        player.episode = '%01d' % episode
        player.addEpisodetoPlaylist()
    except Exception as exc:
        de._log('Umbrella: the next episode not queued: %s' % exc)
    finally:
        player.episode = asked


def _raw(player, name):
    """The player's own clock (xbmc.Player's), whatever this module put on the instance."""
    return getattr(type(player), name).__get__(player)


def _install(player, d):
    def get_time():
        frozen = d.get('freeze')
        if frozen:
            return frozen[0]
        s, e = d['spans'][d['at']]
        return min(max(float(_raw(player, 'getTime')()) - s, 0.0), e - s)

    def get_total_time():
        frozen = d.get('freeze')
        if frozen:
            return frozen[1]
        if float(_raw(player, 'getTotalTime')() or 0) <= 0:
            return 0.0
        s, e = d['spans'][d['at']]
        return e - s

    def seek_time(value):
        s, e = d['spans'][d['at']]
        return _raw(player, 'seekTime')(s + max(0.0, min(float(value), e - s)))

    player.getTime, player.getTotalTime, player.seekTime = get_time, get_total_time, seek_time


def _reset(player):
    """Nothing of an earlier play on this player: its clock back, its part and property gone."""
    for name in CLOCK:
        try:
            player.__dict__.pop(name, None)
        except Exception:
            pass
    try:
        delattr(player, ATTR)
    except Exception:
        pass
    de.unpublish()


def started(player, wait=lambda: __import__('xbmc').sleep(200)):
    """onAVStarted, before Umbrella's own resume (see the module's doc)."""
    _go_on(player)
    d = getattr(player, ATTR, None)
    if not d or d.get('spans'):
        return
    try:
        _place(player, d, wait)
    finally:
        # Umbrella's next episode: the one after the file's last part, or -- one episode after all, no part --
        # after the episode asked for
        _queue(player, d, d['last'] if d.get('spans') else d['episode'])


def _place(player, d, wait):
    try:
        total = 0.0
        for _ in range(25):
            total = float(_raw(player, 'getTotalTime')() or 0)
            if total > 0:
                break
            wait()
        if total <= 0:
            return
        n = d['last'] - d['first'] + 1
        expected = float(d.get('runtime') or 0)
        if expected > 0 and total < de.SHORT * expected:
            de._log('Umbrella: E%02d-E%02d is %d min, its episodes %d min together: one episode, played as it is' % (
                d['first'], d['last'], total // 60, expected // 60))
            _reset(player)
            return
        marks = de.chapters()
        k = d['episode'] - d['first']
        cuts, spans = _parts(n, total, marks)
        s, e = spans[k]
        if e - s < 60:
            _reset(player)
            return
        d.update({'spans': spans, 'cuts': cuts, 'marks': marks, 'at': k, 'total': total, 'marked': []})
        resume = str(getattr(player, 'offset', '0') or '0') not in ('0', '0.0')
        d['resumed'] = resume
        if k > 0 and not resume:
            target = max(0.0, (float(k) / n - de.LEAD / 100.0) * total)
            if cuts[k][1] and s < target:
                target = s                      # a chapter before where the part would begin: the part's start
            d['began'] = target
            _raw(player, 'seekTime')(target)
        _install(player, d)
        _settle(player, d)
        _announce(d, 'resumed' if resume else 'started' if k > 0 else 'from the start')
    except Exception as exc:
        de._log('Umbrella part failed: %s' % exc)


def _parts(n, total, marks):
    """The file's parts in seconds: by the chapters near each even split, else the even split (pov_double_episode)."""
    cuts = [(0.0, False)] + [de.boundary(float(k) / n, marks) for k in range(1, n)] + [(1.0, False)]
    return cuts, [(cuts[i][0] * total, cuts[i + 1][0] * total) for i in range(len(cuts) - 1)]


def _announce(d, how):
    """povil.play.window for the subtitles, and the log line."""
    k, cuts, total = d['at'], d['cuts'], d['total']
    s, e = d['spans'][k]
    value = _identity(d)
    value.update({'start': round(s, 1), 'end': round(e, 1), 'total': round(total, 1),
                  'parts': [[round(a, 1), round(b, 1)] for a, b in d['spans']],
                  'cut': 'chapter' if any(c[1] for c in cuts) else 'split'})
    de._publish(value)
    de._log('Umbrella: E%02d of E%02d-E%02d: %ds .. %ds of %ds (%s, %s)' % (
        d['first'] + k, d['first'], d['last'], s, e, total, 'chapter' if cuts[k][1] or cuts[k + 1][1] else 'even split',
        how))


def _refresh(player, d):
    """Kodi says the file's length and its chapters only a moment after the play starts (Umbrella's onAVStarted saw
    5320 s of a 5400 s file, and no chapters): the parts again once either changes, and a later part started before a
    chapter now known at its start is moved back to it (never forward), as in POV."""
    total = float(_raw(player, 'getTotalTime')() or 0)
    marks = de.chapters()
    if total <= 0 or (abs(total - d['total']) < 1 and marks == d['marks']):
        return
    n = d['last'] - d['first'] + 1
    cuts, spans = _parts(n, total, marks)
    d.update({'spans': spans, 'cuts': cuts, 'marks': marks, 'total': total})
    k = d['at']
    began = d.get('began')
    if began is not None and k == d['episode'] - d['first'] and cuts[k][1] and spans[k][0] < began - 2:
        raw = float(_raw(player, 'getTime')())
        if raw < spans[k][0] + 120:
            _raw(player, 'seekTime')(spans[k][0])
        d['began'] = None
    _announce(d, 'placed again: the length or the chapters came')


def _settle(player, d):
    """Umbrella's own values for the part that plays: its length (keepAlive keeps the largest one it saw), its time,
    and Play Next held until the file's last part."""
    s, e = d['spans'][d['at']]
    player.media_length = e - s
    try:
        player.current_time = player.getTime()
    except Exception:
        pass
    last = d['at'] == len(d['spans']) - 1
    if not last:
        player.play_next_triggered = True
        d['held'] = True
    elif d.pop('held', False):
        player.play_next_triggered = False


def tick(player):
    """keepAlive, once a second after its clock read: the episode follows the file (see the module's doc)."""
    d = getattr(player, ATTR, None)
    if not d:
        return
    if not d.get('spans'):
        # started() never placed it (its hook missing in some Umbrella): the next episode as Umbrella would queue it
        if d.get('deferred') and time.monotonic() > d.get('queue_by', 0):
            _queue(player, d, d['episode'])
        return
    try:
        _refresh(player, d)
        raw = float(_raw(player, 'getTime')())
        asked = d['episode'] - d['first']
        k = asked
        for i in range(asked + 1, len(d['spans'])):
            a, b = d['spans'][i]
            if raw >= a and b - a >= 60:
                k = i
        if k != d['at']:
            _switch(player, d, k, raw)
        _settle(player, d)
        d['seen'] = (float(player.current_time), float(player.media_length))
    except Exception as exc:
        de._log('Umbrella tick failed: %s' % exc)


def _switch(player, d, k, raw):
    old, new = d['first'] + d['at'], d['first'] + k
    # (Umbrella 6.8.05 marks the part left from a thread that reads the episode's number only when its turn comes)
    marking = getattr(player, 'watched_update_thread', None)
    if marking is not None and marking.is_alive():
        marking.join(6)
    seen = d.get('seen')
    if player.watched_during_playback and old not in d['marked']:
        d['marked'].append(old)
    if seen:
        # Umbrella's own end of an item, for the part left and its last times (the clock held there meanwhile)
        d['freeze'] = seen
        player.current_time, player.media_length = seen
        try:
            player._sendFinishedItemState()
            if seen[1] and seen[0] / seen[1] * 100 >= int(player.markwatched_percentage) and old not in d['marked']:
                d['marked'].append(old)
        except Exception as exc:
            de._log('Umbrella: the end of E%02d failed: %s' % (old, exc))
        finally:
            d.pop('freeze', None)
            player.scrobble_sent = False
    player.episode = '%01d' % new
    player.name = '%s S%02dE%02d' % (player.title, int(player.season), new)
    player.watched_during_playback = new in d['marked']
    try:
        if player.watched_during_playback:
            _window().setProperty(OVERLAY, '5')
        else:
            _window().clearProperty(OVERLAY)
    except Exception:
        pass
    # IntroDB's times were the episode asked for: none for the part that follows (Play Next: its time fallback)
    player.skip_intro, player.skip_recaps, player.segment_credits = None, [], None
    player.segment_lookup_complete = True
    # ScrobbleSync / PunchPlay send a heartbeat every 30 s of current_time: the new part's time starts near 0 (the reviewer)
    player._scrob_heartbeat_at = player._punchplay_heartbeat_at = 0
    d['at'] = k
    de._log('Umbrella: E%02d of E%02d-E%02d plays now (the file at %ds); E%02d %s' % (
        new, d['first'], d['last'], raw, old, 'watched' if old in d['marked'] else 'ended at %s%%' % (
            round(seen[0] / seen[1] * 100, 1) if seen and seen[1] else '?')))


def ended(player):
    """The end of play_source: the player's clock back, the property cleared."""
    try:
        _reset(player)
    except Exception:
        pass
