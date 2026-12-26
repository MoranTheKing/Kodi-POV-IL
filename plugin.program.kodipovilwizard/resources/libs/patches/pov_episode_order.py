"""A series' episodes by the release order -- the numbers of IMDb, TVDB and the files themselves (S06E17) -- where
TMDb merged two-part episodes into one (Wizard 0.5.72).

A viewer, Dec 2026 (via the owner): "Friends -- some of TMDb's seasons have fewer episodes than IMDb ... I had to
watch them on Telegram". TMDb's Friends has 228 episodes, IMDb's 236: a two-part episode is one on TMDb (S06E15
"The One That Could Have Been", 45 minutes). Two harms: the second parts cannot be chosen at all, and every episode
after a merged one is searched by TMDb's number -- one file early (TMDb's S06E16 "Unagi" is the files' S06E17).

What changes, only for the series and seasons in episode_order.json (tools/episode_order_build.py: TMDb's seasons
aligned with TVmaze's -- the aired order -- by air date; a season that does not align exactly is left out):
* The search (sources.ConfigLoader.apply, every way an episode is played -- a season, "הפרק הבא", the next
  episode's autoplay): the release numbers of the TMDb episode, as POV's own custom_season / custom_episode.
  POV's identity of the episode stays TMDb's: watched marks, resume points, Trakt -- nothing is renumbered.
* A merged episode is played part by part. A part before the last, watched to the end, is noted here (STATE)
  instead of marking the episode watched, and its resume point is cleared: the next press -- the same episode in
  "הפרק הבא" -- plays the next part; the last part marks the episode. The next episode's autoplay after a part is
  the next part. A resume point belongs to the part under way; another part starts from its beginning.
* A season's list shows a merged episode as its parts ("(חלק 2)"). Every item keeps TMDb's number (ListItem.Episode):
  skins play by it (FENtastic's "נגן Pov" builds play_media from ListItem.Season / ListItem.Episode -- the reviewer,
  0.5.72), and it is the number "הפרק הבא" and the player show.
* The subtitles: MoranSubs searches by the playing item's season and episode (TMDb's); the release numbers are
  published for it in RELEASE_PROPERTY while the episode plays.

Wizard 0.5.83 -- seasons TMDb cut otherwise (season_order.json, tools/season_order_build.py). A viewer, Dec 2026: "why
is there no Lupin season 4 in POV? Stremio has it": TMDb's S1 = Netflix's Parts 1+2, S2 = Part 3, S3 = Part 4; IMDb,
Torrentio and the files: four seasons, so TMDb's S03E01 was searched as Part 3's S03E01. Such an episode has ONE
release number in another season (TMDb's S03E01 -> S04E01): searched by it, as above, and published for MoranSubs;
nothing else changes (no parts, TMDb's identity). Umbrella searches by the same numbers (umbrella_release.py).
"""
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, 'episode_order.json')
STATE = 'special://profile/addon_data/plugin.program.kodipovilwizard/episode_parts.json'
STATE_KEEP_S = 120 * 86400
# what MoranSubs reads (kodi_utils.release_numbers, a test keeps them equal): "tmdb|season|episode|rel_season|rel_episode"
RELEASE_PROPERTY = 'povil.play.release'
PART_PARAM = 'povil_part'
PART_SUFFIX = ' (חלק %d)'

_table = None


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def table(path=None):
    """{tmdb_id: {season: {tmdb_episode: [release episodes]}}} -- only the episodes whose numbers differ."""
    global _table
    if path is not None:
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            return data.get('shows', {}) if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}
    if _table is None:
        _table = table(TABLE)
    return _table


def release(tmdb_id, season, episode, data=None, moved=None):
    """The release numbers [(season, episode), ...] of TMDb's episode when they differ from its own, else None: the
    two-part table (episode_order.json, the same season), else the season table (season_order.json, Wizard 0.5.83:
    TMDb cut the seasons otherwise -- Lupin's TMDb S03E01 is the files' S04E01)."""
    data = table() if data is None else data
    try:
        rel = data[str(int(tmdb_id))][str(int(season))][str(int(episode))]
    except (KeyError, TypeError, ValueError):
        rel = None
    if isinstance(rel, list) and rel:
        return [(int(season), int(e)) for e in rel]
    moved = seasons() if moved is None else moved
    try:
        rel = moved[str(int(tmdb_id))][str(int(season))][str(int(episode))]
        return [(int(rel[0]), int(rel[1]))]
    except (KeyError, TypeError, ValueError, IndexError):
        return None


SEASONS = os.path.join(HERE, 'season_order.json')
_seasons = None


def total_seasons(tmdb_id, total, season=None):
    """sources.MetaBuilder.build, the search's total_seasons (the scrapers read show packs -- "S01-S04" -- up to it and
    POV keeps a show pack only when its last season reaches the season searched): the release's last season for a
    series of season_order.json (Lupin: 4, TMDb says 3 -- the reviewer, 0.5.83), else as it was."""
    try:
        moved = seasons().get(str(int(tmdb_id)))
        if not moved or not _int(season):          # a film (no season) of the same TMDb number: left as it was
            return total
        last = max(int(r[0]) for s in moved.values() for r in s.values())
        return max(_int(total) or 0, last, _int(season) or 0)
    except Exception:
        return total


def seasons(path=None):
    """{tmdb_id: {season: {episode: [release season, release episode]}}} of season_order.json (tools/
    season_order_build.py: TMDb's aired episodes paired in order with IMDb's -- Cinemeta, the numbers Torrentio,
    Comet and AIOStreams look up by -- by air date, kept when the files are named by IMDb's numbers)."""
    global _seasons
    if path is not None:
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            return data.get('shows', {}) if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}
    if _seasons is None:
        _seasons = seasons(SEASONS)
    return _seasons


# ------------------------------------------------------------------------------------------- parts under way --
def _state_path():
    import xbmcvfs
    return xbmcvfs.translatePath(STATE)


def _key(tmdb_id, season, episode):
    return '%s:%s:%s' % (int(tmdb_id), int(season), int(episode))


def read_state(path=None):
    try:
        with open(path or _state_path(), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state, path=None, now=None):
    now = time.time() if now is None else now
    kept = {}
    for k, v in state.items():
        try:
            if isinstance(v, list) and len(v) == 2 and now - float(v[1]) < STATE_KEEP_S:
                kept[k] = [int(v[0]), int(v[1])]
        except (TypeError, ValueError):
            pass                               # a damaged note is dropped, never the part logic
    path = path or _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(kept, f)
        os.replace(path + '.tmp', path)
    except OSError:
        pass


def done_part(tmdb_id, season, episode, state=None):
    """The last part of a merged episode watched to its end (0: none)."""
    state = read_state() if state is None else state
    try:
        return int(state.get(_key(tmdb_id, season, episode), [0])[0])
    except (TypeError, ValueError):
        return 0


def current_part(tmdb_id, season, episode, parts, state=None):
    """The part the next press plays: the one after the last watched (1 when none)."""
    return min(done_part(tmdb_id, season, episode, state) + 1, parts)


def _meta_part(meta):
    """(part, parts) of what plays (meta['povil_part'] = "2/2"), else None."""
    try:
        part, parts = (int(x) for x in str(meta.get('povil_part') or '').split('/'))
    except (TypeError, ValueError):
        return None
    return (part, parts) if 1 <= part <= parts else None


# ----------------------------------------------------------------------------------------------- the search --
def apply(source):
    """sources.ConfigLoader.apply, after POV read the request: an episode asked for by TMDb's numbers is searched by
    its release numbers. POV's own custom numbers (its "Scrape From Episode Group") are left as they are."""
    try:
        source.povil_part = None
        if not source.episode or source.custom_season or source.custom_episode:
            return
        rel = release(source.tmdb_id, source.season, source.episode)
        if not rel:
            return
        asked = _int(source.params.get(PART_PARAM))
        if asked is not None and 1 <= asked <= len(rel):
            part = asked
        elif len(rel) == 1:
            part = 1                     # one release number (season_order.json, a shifted episode): no parts state
        else:
            part = current_part(source.tmdb_id, source.season, source.episode, len(rel))
        source.custom_season, source.custom_episode = rel[part - 1]
        if len(rel) > 1:
            source.povil_part = (part, len(rel))
        _log('tmdb %s S%02dE%02d searched as S%02dE%02d%s' % (
            source.tmdb_id, int(source.season), int(source.episode), source.custom_season, source.custom_episode,
            ' (part %d of %d)' % (part, len(rel)) if len(rel) > 1 else ''))
    except Exception:
        pass


def _log(text):
    try:
        import xbmc
        xbmc.log('[POV IL episode order] %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


def stamp_meta(source, meta):
    """sources.MetaBuilder.build: the part travels with the episode's meta to the player and the next episode.
    (Its name gets the part's suffix only in the player, publish(): the search reads ep_name -- the reviewer.)"""
    try:
        part = getattr(source, 'povil_part', None)
        if part:
            meta['povil_part'] = '%d/%d' % part
        else:
            meta.pop('povil_part', None)
    except Exception:
        pass


# ----------------------------------------------------------------------------------------------- the player --
def publish(meta):
    """Player.run, before it plays: the release numbers for MoranSubs (RELEASE_PROPERTY), or none; a part's name
    says which part plays."""
    try:
        part = _meta_part(meta)
        if part:
            name = meta.get('ep_name') or ''
            if not name.endswith(PART_SUFFIX % part[0]):
                meta['ep_name'] = name + PART_SUFFIX % part[0]
    except Exception:
        pass
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        cs, ce = _int(meta.get('custom_season')), _int(meta.get('custom_episode'))
        s, e, tmdb_id = _int(meta.get('season')), _int(meta.get('episode')), _int(meta.get('tmdb_id'))
        if meta.get('mediatype') == 'episode' and None not in (cs, ce, s, e, tmdb_id) and (cs, ce) != (s, e):
            win.setProperty(RELEASE_PROPERTY, '%d|%d|%d|%d|%d' % (tmdb_id, s, e, cs, ce))
        else:
            win.clearProperty(RELEASE_PROPERTY)
    except Exception:
        pass


def unpublish():
    try:
        import xbmcgui
        xbmcgui.Window(10000).clearProperty(RELEASE_PROPERTY)
    except Exception:
        pass


def playing_part(tmdb_id, season, episode):
    """The part of a merged episode that plays now, by the release numbers publish() said (none said: they are TMDb's own),
    or None. For "change source" (player_styles): the same part is looked for again, also one that was picked by hand or
    is just being noted as watched."""
    try:
        parts = release(tmdb_id, season, episode) or ()
        if len(parts) < 2:
            return None
        import xbmcgui
        said = [_int(x) for x in xbmcgui.Window(10000).getProperty(RELEASE_PROPERTY).split('|')]
        title = [int(tmdb_id), int(season), int(episode)]
        return parts.index(tuple(said[3:]) if said[:3] == title else tuple(title[1:])) + 1
    except Exception:
        return None


def _handed_over(meta):
    try:
        import source_place
        return source_place.asked(meta.get('tmdb_id'), meta.get('season'), meta.get('episode'),
                                  meta.get('povil_part')) is not None
    except Exception:
        return False


def no_resume(meta, state=None):
    """Player.check_bookmarks: the episode's resume point belongs to the part under way -- another part starts from
    its beginning. And a source picked for "change source" starts where the film stood (source_place, by way of
    pov_double_episode.start): POV's own place is an older one, and there is nothing to ask."""
    try:
        if _handed_over(meta):
            return True
        part = _meta_part(meta)
        if not part:
            return False
        return part[0] != current_part(meta['tmdb_id'], meta['season'], meta['episode'], part[1], state)
    except Exception:
        return False


def part_watched(player, ws, state_path=None):
    """Player.media_watched_marker, watched to the end: a part before the last does not mark the episode -- it is
    noted, and the episode's resume point cleared (True: POV marks nothing); the last part marks it as always."""
    try:
        part = _meta_part(player.meta)
        if not part:
            return False
        key = _key(player.tmdb_id, player.season, player.episode)
        state = read_state(state_path)
        if part[0] < part[1]:
            state[key] = [part[0], int(time.time())]
            write_state(state, state_path)
            try:
                ws.erase_bookmark('episode', player.tmdb_id, player.season, player.episode)
            except Exception:
                pass
            return True
        if key in state:
            state.pop(key)
            write_state(state, state_path)
    except Exception:
        pass
    return False


def next_part(meta):
    """episode_tools.nextep_playback_info: after a part before the last, the next episode is the next part.
    (meta, url_params) as POV's own answer, or None."""
    try:
        part = _meta_part(meta)
        if not part or part[0] >= part[1]:
            return None
        season, episode = int(meta['season']), int(meta['episode'])
        title = meta.get('custom_title') or meta.get('title')
        name = (meta.get('ep_name') or '').replace(PART_SUFFIX % part[0], '')
        meta.update({'mediatype': 'episode', 'rootname': '%s - %dx%.2d' % (title, season, episode),
                     'ep_name': name + PART_SUFFIX % (part[0] + 1)})
        url_params = {'mode': 'play_media', 'mediatype': 'episode', 'season': season, 'episode': episode,
                      'tmdb_id': meta.get('tmdb_id'), 'tvshowtitle': meta.get('rootname'), PART_PARAM: part[0] + 1}
        if meta.get('custom_title'):
            url_params['custom_title'] = meta['custom_title']
        return meta, url_params
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ the lists --
def expand(tmdb_id, episodes_data, data=None):
    """seasons.Episodes.build_season_list: a merged episode is listed as its parts; each item knows its release
    number (povil_rel) and part (povil_part / povil_parts)."""
    try:
        data = table() if data is None else data
        if str(int(tmdb_id)) not in data:
            return episodes_data
        out = []
        for item in episodes_data:
            rel = release(tmdb_id, item.get('season'), item.get('episode'), data)
            if not rel:
                out.append(item)
            elif len(rel) == 1:
                out.append(dict(item, povil_rel=rel[0][1]))
            else:
                # (each part its share of TMDb's running time: the merged episode is 45 minutes, a part 22)
                duration = _int(item.get('duration'))
                for n, (_s, e) in enumerate(rel, 1):
                    part = dict(item, povil_rel=e, povil_part=n, povil_parts=len(rel),
                                title='%s%s' % (item.get('title') or '', PART_SUFFIX % n))
                    if duration:
                        part['duration'] = duration // len(rel)
                    out.append(part)
        return out
    except Exception:
        return episodes_data


def part_url(url, item):
    """A part's item plays that part (PART_PARAM); every other item as it was."""
    try:
        if item.get('povil_part'):
            return '%s&%s=%d' % (url, PART_PARAM, int(item['povil_part']))
    except Exception:
        pass
    return url


def stamp(infotag, item, tmdb_id, playcount=0, state=None):
    """A part already watched shows as watched. (The item's number stays TMDb's -- see the module's note.)"""
    try:
        if item.get('povil_part') and not playcount and \
                done_part(tmdb_id, item.get('season'), item.get('episode'), state) >= int(item['povil_part']):
            infotag.setPlaycount(1)
    except Exception:
        pass


def label(display, tmdb_id, season, episode, state=None):
    """episodes.py ("הפרק הבא", episodes in progress): a merged episode's label names the part the press plays."""
    try:
        rel = release(tmdb_id, season, episode)
        if rel and len(rel) > 1:
            return display + PART_SUFFIX % current_part(tmdb_id, season, episode, len(rel), state)
    except Exception:
        pass
    return display
