"""Files that hold two (or three) episodes of a season, in POV's list of sources (Wizard 0.5.76).

A viewer, Dec 2026, Strike Back season 1: "episode 1 held 2 as well, 3 held 4, 5 held 6 ... the subtitles were not good
and most were doubles". TMDb, TVDB and TVmaze all list that season as six episodes; its Blu-ray has three feature-length
ones, so every Blu-ray release names its files S01E01E02 / S01E01-E02 -- and the sources of episode 2 list the same files,
which play from their start: episode 1. (The opposite of episode_order.json, where TMDb merges what the files split.)

What changes, for an episode only, when a source's own file name says it holds more than one episode:
- a file that starts at the episode asked for (S01E01E02 for episode 1) goes after the single episodes of its quality --
  and after every single episode of 720p or better: one episode, the subtitles made for it, before a better picture;
- a file that starts at an earlier episode (S01E01E02 for episode 2) goes to the end of the list: it plays the episode
  before;
- both carry their episodes on the source's info line ("E01-E02"), ASCII like the subtitle badge (no bidi jumps);
- autoplay, which plays the first source, gets the same order; the list window keeps it (pov_source_quality_v2) and a
  remembered file that starts at an earlier episode is not pinned first (pov_source_remember).
Nothing is removed: when the doubles are all there is, they are still there.

Only a name that is the file's own is read: a cloud's file, a single-file torrent, AIOStreams' file name (kept on the
source by the pov_double_episode_file hook). A pack's name ("Show.S03E01-E03", three files of a premiere) says nothing
about the file that plays, and its source keeps its place.

Wizard 0.5.77 -- the episode's own part of the file, when such a file plays (stamp, start, window, segments):
- the source that plays is stamped on POV's meta: its mark from order(), else the name of the file its link ends with
  (a pack resolved to a file "S01E01-E02.mkv");
- a later episode (S01E01E02 played as episode 2) starts at its part: 3% of the file before the part's estimated start
  (the file split evenly). A chapter 6% before .. 1% after the estimate (Kodi's Player.Chapters) marks where the part
  is counted from, and moves the start only back (a chapter after it may be a scene's: the opening is never skipped);
  a resume point is the episode's own and is put inside its part;
- the player counts within the part: the progress, POV's 80% watched mark and the resume point it keeps are the
  episode's (the next episode's timing still counts to the file's end);
- IntroDB's credits time, and the intro of a later part, are the single episode's: they are dropped for such a file;
- a file shorter than 55% of its episodes' runtimes (each episode's from POV's season metadata, else the show's) holds
  one episode after all: played as it is;
- the part is published for the subtitles (Window property povil.play.window) and cleared at the stop.

Wizard 0.5.78 -- for MoranSubs 0.3.120, which joins the file's episodes' subtitles: the property also lists every part
of the file ("parts", by the same chapters) and how they were found ("cut": chapter / split); before the file's length
is known it holds the file's episodes alone ("pending": the search may start before the part is placed); a file of one
episode after all clears it, and so does every play's stamp (a failed play never reached its end).

Wizard 0.5.80 -- the episode follows the file (step 4): when the play goes on into a later part (episode 1 played on into
episode 2), POV's player plays that episode from then on -- its season / episode and meta['episode'] -- so the later
episode gets POV's 80% watched mark of its own part, the resume point the stop keeps is its own, and POV's next episode
is the one after the file (episode 3 after a file of 1-2), the next-up rows the same once both are marked. A part left
before its watched mark keeps its place (the calls the Wizard's periodic resume point makes); going back into an earlier
part (never before the episode asked for) plays that one again, its watched mark remembered. Only where the numbers
searched are TMDb's own and no episode of the file is in the release-order table (pov_episode_order): there a part of
the file is not one TMDb episode. The subtitles' property still names the episode asked for (Kodi's item is that
episode; the subtitle made for the file, or joined, covers every part).
"""
import json
import re

HD = 2                        # rank of 720p: a double is never put above a single episode of 720p or better
_RANKS = (('4K', 0), ('2160P', 0), ('1440P', 1), ('1080P', 1), ('720P', 2), ('HD', 2))

# Names are read lower-case with every run of other characters made one '.', keeping '-', '&' and '+' (they join a
# range: S01E01-E02, S01E01 & E02, S01E01+E02).
_SEP = re.compile(r'[^a-z0-9\-&+]+')
# The first episode: s01e01 / s01.e01 / 1x01
_START = re.compile(r'(?<![a-z0-9])s0*(\d{1,2})\.?e0*(\d{1,3})(?![0-9])|(?<![a-z0-9])0*(\d{1,2})x0*(\d{1,3})(?![0-9])')
# ... and the ones after it: e02 / -e02 / .&.e02 / -s01e02 / .and.e02 (Sonarr's repeat, scene, duplicate styles)
_NEXT_E = re.compile(r'[.\-&+]*(?:(?:and|to|y|et)\.)?(?:s0*(\d{1,2})\.?)?e0*(\d{1,3})(?![0-9])')
_NEXT_X = re.compile(r'[.\-&+]*(?:(?:and|to|y|et)\.)?0*(\d{1,2})x0*(\d{1,3})(?![0-9])')
# ... or a range's end after a dash right at the number: S01E01-02 / 1x01-02 (never a bare ".02" -- "S01E01.2.Broke.
# Girls" -- nor a dash between spaces, the way Sonarr and Plex put the title: "Show - S01E05 - 7 Days Later" -- the
# reviewer)
_NEXT_RANGE = re.compile(r'-0*(\d{1,3})(?![a-z0-9])')


def span(name, season):
    """(first, last): the episodes of `season` a file's name says it holds, when that is two or three in a row
    ("S01E01E02" -> (1, 2), "S01E01-03" -> (1, 3)); None for one episode, another season, or a longer range
    (a range of four or more in one file is not a two-parter, and is left alone)."""
    try:
        season = int(season)
        text = _SEP.sub('.', str(name or '').lower())
    except Exception:
        return None
    m = _START.search(text)
    if not m:
        return None
    x_form = m.group(1) is None
    s, e = (m.group(3), m.group(4)) if x_form else (m.group(1), m.group(2))
    if int(s) != season:
        return None
    first = last = int(e)
    pos = m.end()
    while True:
        n = (_NEXT_X if x_form else _NEXT_E).match(text, pos)
        if n and (n.group(1) is None or int(n.group(1)) == season) and int(n.group(2)) > last:
            last, pos = int(n.group(2)), n.end()
            continue
        r = _NEXT_RANGE.match(text, pos)
        if r and int(r.group(1)) > last:
            last, pos = int(r.group(1)), r.end()
            continue
        break
    if 1 <= last - first <= 2:
        return first, last
    return None


def file_name(item):
    """The name of the file a source plays, when the source says it: AIOStreams' file name, else the source's own
    name unless the source is a pack (its name is the pack's) -- a "pack" named like a video file is a torrent of that
    one file (Wizard 0.5.81: Comet in Umbrella lists "Strike.Back.S01E01-E02.1080p.BluRay.x264.rus.eng.mkv" as a pack
    of S01E01-E02, and it plays from episode 1 for episode 2)."""
    try:
        own = item.get('povil_file')
        if own:
            return str(own)
        name = str(item.get('name') or '')
        if str(item.get('package') or 'false').strip().lower() in ('false', 'none', '0', ''):
            return name
        if _VIDEO.search(name.strip()):
            return name
    except Exception:
        pass
    return ''


def rank(item, season, episode):
    """(0, None) for a single episode or a name that says nothing; (1, span) for a file that starts at `episode` and
    holds the next too; (2, span) for a file that starts at an earlier episode and holds `episode`."""
    sp = span(file_name(item), season)
    if not sp or not sp[0] <= episode <= sp[1]:
        return 0, None
    return (1 if sp[0] == episode else 2), sp


def quality_rank(item):
    q = str(item.get('quality') or 'SD').strip().upper()
    for name, value in _RANKS:
        if q == name:
            return value
    return 3


def label(sp):
    return '[B]E%02d-E%02d[/B]' % (sp[0], sp[1])


def _mark(item, value, sp, key='extraInfo'):
    item['povil_double'] = value
    item['povil_span'] = [sp[0], sp[1]]
    tag = label(sp)
    info = str(item.get(key) or '')
    if not info.startswith(tag):
        item[key] = tag + (' | ' + info if info else '')


def order(source, results):
    """sources.Sources.play_source, before the list shows or autoplay plays its first source: see the module's doc.
    `results` is reordered in place; nothing happens unless a source's file holds more than one episode."""
    try:
        if getattr(source, 'background', False) or not results:
            return
        season = getattr(source, 'custom_season', None) or getattr(source, 'season', None)
        episode = getattr(source, 'custom_episode', None) or getattr(source, 'episode', None)
        if not season or not episode:
            return
        arrange(results, int(season), int(episode))
    except Exception as exc:
        _log('order failed: %s' % exc)


def arrange(results, season, episode, key='extraInfo'):
    """order()'s work on a list of sources for S<season>E<episode>, in place; `key`: the source's info line (Umbrella
    calls it 'info', umbrella_double_episode)."""
    singles, here, earlier = [], [], []
    for item in results:
        value, sp = rank(item, season, episode)
        if value:
            _mark(item, value, sp, key)
        (singles, here, earlier)[value].append(item)
    if not here and not earlier:
        return
    # each file that starts here goes right after the last single episode as good as it is (720p at the least);
    # its quality is counted as 720p or SD, so two places are all there are (one pass over the list, not one per file)
    last = {HD: -1, 3: -1}
    for index, single in enumerate(singles):
        q = quality_rank(single)
        for eff in last:
            if q <= eff:
                last[eff] = index
    keyed = [(2 * index, item) for index, item in enumerate(singles)]
    keyed.extend((2 * last[max(quality_rank(item), HD)] + 1, item) for item in here)
    keyed.sort(key=lambda pair: pair[0])
    results[:] = [item for _key, item in keyed] + earlier
    _log('S%02dE%02d: %d single, %d starting here, %d starting earlier' % (
        season, episode, len(singles), len(here), len(earlier)))


def sort_key(item, quality):
    """pov_source_quality_v2's order in the list window, given the source's quality rank (0 4K .. 3 SD): a file that
    starts at an earlier episode last, a file that starts here after the single episodes of its quality (720p at the
    least), every other source as before (quality, then size)."""
    value = item.get('povil_double') or 0
    eff = max(quality, HD) if value == 1 else quality
    return (1 if value == 2 else 0, eff, 1 if value == 1 else 0)


# ---------------------------------------------------------------------------------------------------------------------
# Wizard 0.5.77: the episode's own part of the file (see the module's doc)

META = 'povil_double'               # on POV's meta: {'first', 'last', 'episode'} of the file that plays, + the play's own
PLACE = 'povil_place'               # on POV's meta: where "change source" goes on (source_place)
PROPERTY = 'povil.play.window'      # Window(10000): the part that plays, for the subtitles
LEAD = 3.0                          # percent of the file started before a later part's estimated start
SNAP_EARLY, SNAP_LATE = 6.0, 1.0    # a chapter this many percent before .. after the estimate is the part's start
SHORT = 0.55                        # a file under this share of its episodes' runtime holds one episode (TMDb's runtime
                                    # is often the time slot: 60 for 42-minute episodes, and POV takes the largest)
_VIDEO = re.compile(r'\.(mkv|mp4|m4v|avi|ts|m2ts|wmv|mov|mpg|webm)$', re.I)


def link_name(link):
    """The file name a link ends with, when it names a video file ('' else). Kept in memory only: never logged."""
    try:
        from urllib.parse import unquote, urlsplit
        text = str(link or '').split('|', 1)[0]
        path = urlsplit(text).path if '://' in text else text
        name = unquote(re.split(r'[\\/]', path.rstrip('/\\'))[-1])
        return name if _VIDEO.search(name) else ''
    except Exception:
        return ''


def _searched(meta):
    info = meta.get('search_info') or {}
    return (info.get('season') or meta.get('custom_season') or meta.get('season'),
            info.get('episode') or meta.get('custom_episode') or meta.get('episode'))


def stamp(meta, item, link=None):
    """sources.Sources.play_file, right before POV's player: the episodes the file that plays holds, when more than one
    and the episode asked for is among them -- the source's mark from order(), else the name of the file its link ends
    with. Any earlier play's stamp is dropped first."""
    try:
        meta.pop(META, None)
        unpublish()                 # Wizard 0.5.78: a play that failed may have left its part (the reviewer)
        season, episode = _searched(meta)
        if not season or not episode:
            return
        season, episode = int(season), int(episode)
        sp = None
        if item and item.get('povil_span'):
            sp = tuple(int(x) for x in item['povil_span'])
        elif item:
            sp = span(file_name(item), season)
        if not sp and link:
            sp = span(link_name(link), season)
        if not sp or not sp[0] <= episode <= sp[1]:
            return
        meta[META] = {'first': sp[0], 'last': sp[1], 'episode': episode, 'season': season,
                      'runtime': runtime(meta, season, episode, sp), 'follow': follows(meta, season, episode, sp)}
        _log('S%02dE%02d plays from a file of E%02d-E%02d' % (season, episode, sp[0], sp[1]))
    except Exception as exc:
        _log('stamp failed: %s' % exc)


def follows(meta, season, episode, sp):
    """Wizard 0.5.80: may the player follow the file into its later parts (see the module's doc)? Only where the
    numbers searched are TMDb's own and none of the file's episodes has release numbers of its own -- else a part of
    the file is not one TMDb episode."""
    try:
        if int(meta.get('season') or 0) != season or int(meta.get('episode') or 0) != episode:
            return False
        for key, value in (('custom_season', season), ('custom_episode', episode)):
            if meta.get(key) not in (None, '') and int(meta[key]) != value:
                return False
        import pov_episode_order
        tmdb_id = meta.get('tmdb_id')
        return not any(pov_episode_order.release(tmdb_id, season, n) for n in range(sp[0], sp[1] + 1))
    except Exception:
        return False


def runtime(meta, season, episode, sp):
    """The runtimes of the file's episodes together (seconds), from POV's season metadata -- only where the numbers
    searched are TMDb's own (not pov_episode_order's release numbers) and every one of them has a runtime; else 0 (the
    show's runtime is used: the largest of its episodes', a special's 90 minutes as well -- the reviewer)."""
    try:
        if int(meta.get('season') or 0) != season or int(meta.get('episode') or 0) != episode:
            return 0
        from indexers.metadata import season_episodes_meta
        from modules.settings import metadata_user_info
        got = {}
        for item in season_episodes_meta(season, meta, metadata_user_info()) or []:
            got[int(item.get('episode') or 0)] = float(item.get('duration') or 0)
        values = [got.get(n, 0.0) for n in range(sp[0], sp[1] + 1)]
        return sum(values) if all(v > 0 for v in values) else 0
    except Exception:
        return 0


def part(d):
    """The episode's part of the file as fractions (start, end): the file split evenly among its episodes."""
    n = d['last'] - d['first'] + 1
    k = d['episode'] - d['first']
    return float(k) / n, float(k + 1) / n


class _Item(object):
    """POV's list item, but for the property POV sets on it next: StartPercent. Kodi takes whole percents of it only (up to
    a hundredth of the film before the place), and where it stands, even as 0, Kodi does not look at StartOffset."""

    def __init__(self, item):
        self._item = item

    def __getattr__(self, name):
        return getattr(self._item, name)

    def setProperty(self, key, value):
        if key != 'StartPercent':
            self._item.setProperty(key, value)


def begin(player, bookmark, item):
    """POVPlayer.run, right before it sets StartPercent and plays: the two POV goes on with. A film whose source was
    changed opens at the very second (StartOffset), everything else as start() says."""
    bookmark = start(player.meta, bookmark)
    place = player.meta.get(PLACE)
    if not place:
        return bookmark, item
    play = player.play

    def real(path, _item, *more):
        player.play = play
        return play(path, item, *more)              # (Kodi takes nothing but its own kind of list item)
    player.play = real
    item.setProperty('StartOffset', '%.1f' % place[0])
    return bookmark, _Item(item)


def start(meta, bookmark):
    """player.POVPlayer.run, before POV sets StartPercent: a resume point (the episode's own percent) is put inside the
    episode's part; without one a later part starts LEAD percent before its estimated start. Else POV's value.
    A source picked for "change source" starts where the film stood (Wizard 0.5.108, source_place)."""
    place = None
    try:
        import source_place
        place = source_place.asked(meta.get('tmdb_id'), meta.get('season'), meta.get('episode'), meta.get('povil_part'))
        if place:
            bookmark = str(source_place.percent(place))
            _log('change source: goes on at %d of %d s' % place)
    except Exception:
        pass
    try:
        d = meta.get(META)
        if not d:
            if place:
                meta[PLACE] = place
            return bookmark
        d['handed'] = bool(place)
        # the subtitles may look before the part is placed: the file's episodes now, its part's times once known
        _publish(_identity(meta, d, pending=1))
        a, b = part(d)
        try:
            resume = float(bookmark or 0)
        except (TypeError, ValueError):
            return bookmark
        if resume > 0:
            value = 100.0 * (a + min(resume, 100.0) / 100.0 * (b - a))
            d['resumed'], d['resume'] = True, resume
        elif a > 0:
            value = max(0.0, 100.0 * a - LEAD)
            d['estimated'] = True
        else:
            return bookmark
        d['start_percent'] = round(value, 2)
        return '%.2f' % value
    except Exception:
        return bookmark


def chapters():
    """Kodi's chapter starts of the file that plays, in percent (Player.Chapters lists each chapter's start and end)."""
    try:
        import xbmc
        text = xbmc.getInfoLabel('Player.Chapters') or ''
        return sorted({round(float(x), 3) for x in text.split(',') if x.strip()})
    except Exception:
        return []


def boundary(fraction, marks):
    """A part's start as a fraction of the file: the chapter nearest the even split within SNAP_EARLY before ..
    SNAP_LATE after it, else the even split. (Never later than SNAP_LATE: better a little of the episode before than
    the start of this one missed.)"""
    est = 100.0 * fraction
    near = [m for m in marks if est - SNAP_EARLY <= m <= est + SNAP_LATE]
    if not near:
        return fraction, False
    return min(near, key=lambda m: abs(m - est)) / 100.0, True


def _place(player, d, total):
    """The part in seconds, once the file's length is known; False when the file is too short to hold its episodes."""
    n = d['last'] - d['first'] + 1
    expected = float(d.get('runtime') or 0)          # the file's episodes' own runtimes (stamp), else the show's
    if not expected:
        try:
            expected = n * float((player.meta or {}).get('duration') or 0)
        except (TypeError, ValueError):
            expected = 0.0
    if expected > 0 and total < SHORT * expected:
        _log('E%02d-E%02d is %d min, its episodes %d min together: one episode, played as it is' % (
            d['first'], d['last'], total // 60, expected // 60))
        unpublish()
        try:
            if d.get('estimated'):
                player.seekTime(0)
            elif d.get('resumed'):
                player.seekTime(d['resume'] / 100.0 * total)
        except Exception:
            pass
        return False
    marks = chapters()
    # every part's start, so that the subtitles can join the file's episodes (each where its part begins)
    cuts = [(0.0, False)] + [boundary(float(k) / n, marks) for k in range(1, n)] + [(1.0, False)]
    k = d['episode'] - d['first']
    (s_frac, s_snap), (e_frac, e_snap) = cuts[k], cuts[k + 1]
    s, e = s_frac * total, e_frac * total
    parts = [[round(cuts[i][0] * total, 1), round(cuts[i + 1][0] * total, 1)] for i in range(n)]
    if e - s < 60:
        unpublish()
        return False
    d['spans'] = [(cuts[i][0] * total, cuts[i + 1][0] * total) for i in range(n)]   # the parts the play may follow
    # a chapter moves a started part only back, to before where it began (LEAD before the even split): a chapter after
    # it may be a scene's, not the part's (the reviewer: episode 2 the longer, a chapter at 50.8% skips its opening) --
    # it still marks where the part is counted from. A resume point goes to its place by the chapter, back or forth.
    target = None
    if d.get('estimated') and s_snap:
        began = float(d.get('start_percent') or 0) / 100.0 * total
        if s < began - 2:
            target = s
    elif d.get('resumed') and (s_snap or e_snap or d.get('handed')):
        target = s + d['resume'] / 100.0 * (e - s)
    if target is not None:
        try:
            if abs(float(player.getTime()) - target) > 2:
                player.seekTime(target)
        except Exception:
            pass
    _log('E%02d of E%02d-E%02d: %ds .. %ds of %ds (%s, %s; episodes %d min%s)' % (
        d['episode'], d['first'], d['last'], s, e, total, 'chapter' if s_snap or e_snap else 'even split',
        'resumed' if d.get('resumed') else 'started' if d.get('estimated') else 'from the start', expected // 60,
        ', moved to %ds' % target if target is not None else ''))
    # which title it is too, so that a property a failed play left behind never applies to another (the reviewer)
    value = _identity(player.meta or {}, d)
    value.update({'start': round(s, 1), 'end': round(e, 1), 'total': round(total, 1), 'parts': parts,
                  'cut': 'chapter' if any(c[1] for c in cuts) else 'split'})
    _publish(value)
    return s, e


def _identity(meta, d, **extra):
    """What the published part is of: the title, the season, the file's episodes and the one asked for."""
    value = {'tmdb': str(meta.get('tmdb_id') or ''), 'season': d.get('season'),
             'first': d['first'], 'last': d['last'], 'episode': d['episode']}
    value.update(extra)
    return value


def window(player):
    """player.POVPlayer.check_playback_events, once a second right after POV read the times (the remaining time
    already taken): the times of an episode played from a file holding more than one become its part's -- POV's
    progress, 80% watched mark and resume point, and the Wizard's periodic one, count within the part."""
    try:
        meta = getattr(player, 'meta', None) or {}
        total = float(player.total_time or 0)
        if total > 0 and meta.get(PLACE):
            import source_place
            moved = source_place.go_on(player, meta.pop(PLACE), total)
            if moved is not None:
                _log('change source: moved to %d of %d s' % (moved, total))
        d = meta.get(META)
        if not d:
            return
        if total <= 0:
            return
        w = d.get('window')
        if w is None:
            w = d['window'] = _place(player, d, total)
        if not w:
            return
        s, e = _follow(player, d, w)
        curr = min(max(float(player.curr_time) - s, 0.0), e - s)
        player.curr_time, player.total_time = curr, e - s
        player.current_point = round(curr / (e - s) * 100, 1)
        d['seen'] = (curr, e - s, player.current_point)      # the part's place at this tick (for _switch)
    except Exception:
        pass


def _follow(player, d, w):
    """Wizard 0.5.80: the part that plays now, given the file's time (POV's own, not yet rewritten) -- the episode
    asked for, or a later part the play went on into (see the module's doc). Switches the player's episode when it
    changes."""
    spans = d.get('spans')
    if not d.get('follow') or not spans:
        return w
    raw = float(player.curr_time)
    asked = d['episode'] - d['first']
    k = asked
    for i in range(asked + 1, len(spans)):
        if raw >= spans[i][0] and spans[i][1] - spans[i][0] >= 60:
            k = i
    at = d.get('at', asked)
    if k == at:
        return w
    _switch(player, d, at, k, raw)
    d['at'], d['window'] = k, spans[k]
    return spans[k]


def _switch(player, d, at, k, raw):
    """POV's player plays the file's episode `k` (an index of its parts) instead of `at`: the one it leaves keeps its
    watched mark, or its place when it was left between POV's limits (5% .. 80%); the one it starts is marked already
    when an earlier pass marked it."""
    old, new = d['first'] + at, d['first'] + k
    marked = d.setdefault('marked', [])
    if player.media_marked:
        if old not in marked:
            marked.append(old)
        left = 'watched'
    else:
        last = d.get('seen')                    # (time, length, percent) of the part left, at the tick before
        if last and player.set_resume <= last[2] < player.set_watched:
            _keep_place(player, old, last)
            left = 'its place kept at %s%%' % last[2]
        else:
            left = 'nothing kept'
    as_text = isinstance(player.meta.get('episode'), str)          # POV's own type for it, kept
    player.episode = str(new) if isinstance(player.episode, str) else new
    player.meta['episode'] = str(new) if as_text else new
    player.media_marked = new in marked
    player._povil_saved_time = None             # the Wizard's periodic resume point: a new episode's place
    _log('E%02d of E%02d-E%02d plays now (the file at %ds); E%02d: %s' % (
        new, d['first'], d['last'], raw, old, left))


def _keep_place(player, episode, last):
    """The place of a part left mid-way: the very calls the Wizard's periodic resume point makes (POV's own resume
    points, or Trakt / MDBList), for that episode."""
    try:
        import types
        import pov_periodic_bookmark
        ws, settings = _pov()
        view = types.SimpleNamespace(mediatype=player.mediatype, tmdb_id=player.tmdb_id, title=player.title,
                                     season=player.season, episode=episode, curr_time=last[0], total_time=last[1])
        pov_periodic_bookmark.save(view, ws, settings.watched_indicators())
    except Exception as exc:
        _log('place of E%02d not kept: %s' % (episode, exc))


def _pov():
    """POV's watched cache and settings (POV's own modules: imported in its player only)."""
    from caches import watched_cache as ws
    from modules import settings
    return ws, settings


def segments(player):
    """player.POVPlayer.episode_handler, after IntroDB's answer: its times are the single episode's -- its credits
    (the next episode's popup) are dropped for a file holding more than one, its intro too for a later part."""
    try:
        d = (getattr(player, 'meta', None) or {}).get(META)
        if not d:
            return
        player.credits = None
        if d['episode'] > d['first']:
            player.intro = None
    except Exception:
        pass


def _publish(value):
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty(PROPERTY, json.dumps(value))
    except Exception:
        pass


def unpublish():
    """player.POVPlayer.run, at the end of a play."""
    try:
        import xbmcgui
        xbmcgui.Window(10000).clearProperty(PROPERTY)
    except Exception:
        pass


def _log(text):
    try:
        import xbmc
        xbmc.log('[POV IL double episode] %s' % text, xbmc.LOGINFO)
    except Exception:
        pass
