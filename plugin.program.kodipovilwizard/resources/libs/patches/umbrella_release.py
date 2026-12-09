"""Umbrella searches an episode by the release's numbers (Wizard 0.5.83): what pov_episode_order does for POV.

A viewer, 9 Dec 2026: "why is there no Lupin season 4 in POV? Stremio has it". TMDb cut Lupin into 3 seasons (S1 =
Netflix's Parts 1+2, S2 = Part 3, S3 = Part 4); IMDb, Torrentio and the files into 4. So POV and Umbrella list Part 4
as "season 3" and their search asks for S03E01 -- Part 3's files. The release numbers come from pov_episode_order
(season_order.json: TMDb's season cut otherwise; episode_order.json: a two-part episode TMDb merged, of which only
the episodes with ONE release number are searched here -- a merged one is POV's alone, played part by part).

- variants(): Sources.getEpisodeSource, right after Umbrella's own scrape_variants (its Monster / Bake Off /
  Derry mapping): an episode Umbrella does not map itself is searched by its release numbers, the same way Umbrella
  searches its own mapped shows (a variant tagged _scrape_tmdb / _scrape_convention, so tag_sources marks the sources
  and the provider cache keeps them apart). Umbrella's identity of the episode -- its watched marks, resume points,
  scrobbles, next episode -- stays TMDb's.
- coordinates(): Sources.sourcesResolve, right after source_coordinates: a season pack resolves the release's file
  (Umbrella's own rule keeps TMDb's episode number).
- publish() / unpublish(): play_source: the release numbers for MoranSubs (povil.play.release, as POV's player).
"""
import pov_episode_order as eo

CONVENTION = 'povil_release'


def _numbers(tmdb, season, episode):
    """(release season, release episode) when they differ from TMDb's and are one episode, else None."""
    try:
        s, e = int(season), int(episode)
        rel = eo.release(tmdb, s, e)
    except (TypeError, ValueError):
        return None
    if not rel or len(rel) != 1 or tuple(rel[0]) == (s, e):
        return None
    return int(rel[0][0]), int(rel[0][1])


def variants(tmdb, data, found, custom_query=''):
    """The searches of one episode: `found` (Umbrella's own) unless Umbrella mapped nothing and the release numbers
    differ (see the module's doc)."""
    try:
        if str(custom_query) == 'true' or len(found) != 1 or found[0] is not data or not tmdb:
            return found
        rel = _numbers(tmdb, data.get('season'), data.get('episode'))
        if not rel:
            return found
        variant = dict(data, season=str(rel[0]), episode=str(rel[1]), _scrape_tmdb=str(tmdb),
                       _scrape_convention=CONVENTION)
        # a show pack is read up to the release's last season (Lupin: 4, TMDb says 3)
        moved = eo.seasons().get(str(tmdb))
        if moved:
            variant['_scrape_total_seasons'] = max(int(r[0]) for s in moved.values() for r in s.values())
        eo._log('Umbrella: tmdb %s S%02dE%02d searched as S%02dE%02d' % (
            tmdb, int(data['season']), int(data['episode']), rel[0], rel[1]))
        return [variant]
    except Exception:
        return found


def coordinates(item, season, episode):
    """The file a pack resolves: the release's, for a source this module's search found."""
    try:
        if item.get('scrape_convention') == CONVENTION and item.get('scrape_season') and item.get('scrape_episode'):
            return str(item['scrape_season']), str(item['scrape_episode'])
    except Exception:
        pass
    return season, episode


def publish(player):
    """play_source, before it plays: the release numbers for MoranSubs, or none."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        rel = None
        if getattr(player, 'media_type', None) == 'episode':
            rel = _numbers(player.tmdb, player.season, player.episode)
        if rel:
            win.setProperty(eo.RELEASE_PROPERTY, '%d|%d|%d|%d|%d' % (
                int(player.tmdb), int(player.season), int(player.episode), rel[0], rel[1]))
        else:
            win.clearProperty(eo.RELEASE_PROPERTY)
    except Exception:
        pass


def unpublish():
    eo.unpublish()
