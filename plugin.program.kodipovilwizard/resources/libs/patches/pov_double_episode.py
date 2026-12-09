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
"""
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
    name unless the source is a pack (its name is the pack's)."""
    try:
        own = item.get('povil_file')
        if own:
            return str(own)
        if str(item.get('package') or 'false').strip().lower() in ('false', 'none', '0', ''):
            return str(item.get('name') or '')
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


def _mark(item, value, sp):
    item['povil_double'] = value
    item['povil_span'] = [sp[0], sp[1]]
    tag = label(sp)
    info = str(item.get('extraInfo') or '')
    if not info.startswith(tag):
        item['extraInfo'] = tag + (' | ' + info if info else '')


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
        season, episode = int(season), int(episode)
        singles, here, earlier = [], [], []
        for item in results:
            value, sp = rank(item, season, episode)
            if value:
                _mark(item, value, sp)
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
    except Exception as exc:
        _log('order failed: %s' % exc)


def sort_key(item, quality):
    """pov_source_quality_v2's order in the list window, given the source's quality rank (0 4K .. 3 SD): a file that
    starts at an earlier episode last, a file that starts here after the single episodes of its quality (720p at the
    least), every other source as before (quality, then size)."""
    value = item.get('povil_double') or 0
    eff = max(quality, HD) if value == 1 else quality
    return (1 if value == 2 else 0, eff, 1 if value == 1 else 0)


def _log(text):
    try:
        import xbmc
        xbmc.log('[POV IL double episode] %s' % text, xbmc.LOGINFO)
    except Exception:
        pass
