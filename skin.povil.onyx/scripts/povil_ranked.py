# -*- coding: utf-8 -*-
"""Onyx's three ranked widgets when the Wizard is absent. One local Kodi directory read per row."""
import json
import re
import sys
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

POV = 'plugin://plugin.video.pov/?'
ROWS = {'movies': 5011, 'tv': 5021, 'hub': 5091}
WEEK = {'movies': ('movie', 'trakt_movies_most_watched', '10 הנצפים ביותר השבוע'),
        'tv': ('tvshow', 'trakt_tv_most_watched', '10 הנצפות ביותר השבוע')}
HUB = {'all': ('movie', 'הסרטים המובילים'), 'movie': ('movie', 'המובילים עכשיו'), 'tv': ('tvshow', 'המובילות עכשיו')}
PROPERTIES = ['title', 'originaltitle', 'year', 'genre', 'plot', 'plotoutline', 'tagline', 'mpaa',
              'runtime', 'premiered', 'studio', 'country', 'director', 'writer', 'art', 'thumbnail',
              'fanart', 'rating', 'votes', 'playcount', 'resume', 'uniqueid', 'imdbnumber', 'cast',
              'trailer', 'tag', 'customproperties']


def source(args):
    """Reconstruct only known read-only POV widgets. No arbitrary plug-in paths or actions."""
    row = args['row']
    if row in WEEK:
        media, action, name = WEEK[row]
        params = dict(mode='build_%s_list' % media, action=action, povil_top=10, name=name)
    elif row == 'hub':
        media, name = HUB[args['kind']]
        provider = args['provider']
        if not re.fullmatch('[0-9]{1,8}', provider):
            raise ValueError('provider')
        query = ('discover/' + ('tv' if media == 'tvshow' else 'movie') +
                 '?language=en-US&region=US&watch_region=US&with_watch_monetization_types=flatrate'
                 '&with_watch_providers=' + provider + '&sort_by=popularity.desc&page=%s')
        params = dict(mode='build_%s_list' % media, action='tmdb_media_discover', povil_hub=1, name=name, query=query)
    else:
        raise ValueError('row')
    # A dormant Wizard can still have its hooks in POV. Do not ask POV to reverse this list.
    return media, POV + urlencode(params, quote_via=quote)


def ordered(files, weekly):
    """Number in source order. A next-page tile belongs at the far left, without a rank."""
    titles, more = [], []
    # Some installations retain the POV hook after disabling the Wizard. Recover the
    # source order before taking the top ten if it has already reversed this page.
    if files and str((files[0].get('customproperties') or {}).get('povil_rtl')) == '1':
        files = reversed(files)
    for item in files:
        path = item.get('file', '')
        if item.get('label') == '..':
            continue
        if not path.startswith(POV):
            raise ValueError('unrecognized POV list item')
        params = dict(parse_qsl(urlsplit(path).query))
        if 'new_page' in params or params.get('mode') == 'build_navigate_to_page' or 'Page&url=' in path:
            if not weekly:
                more.append((item, None))
            continue
        titles.append((item, len(titles) + 1))
        if weekly and len(titles) == 10:
            break
    return reversed(titles + more)


def directory(xbmc, path):
    params = {'directory': path, 'media': 'video', 'properties': PROPERTIES}
    request = {'jsonrpc': '2.0', 'id': 1, 'method': 'Files.GetDirectory', 'params': params}
    result = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    if 'error' in result:
        raise RuntimeError('directory')
    return result['result'].get('files', [])


def tile(xbmcgui, data, rank, media):
    li = xbmcgui.ListItem(label=data['label'], offscreen=True)
    # Kodi exposes the original POV menu actions and progress here. Keep the skin in
    # charge of placement and never pin the "more" folder back onto the right.
    li.setProperties({key: str(value) for key, value in (data.get('customproperties') or {}).items()
                      if key.lower() not in ('specialsort', 'povil_rtl', 'povil_rank', 'povil_rank_origin')
                      and value is not None})
    li.setProperty('povil_rtl', '1')
    art = dict(data.get('art') or {})
    for prop, key in (('thumbnail', 'thumb'), ('fanart', 'fanart')):
        if data.get(prop):
            art.setdefault(key, data[prop])
    li.setArt(art)
    if rank is not None:
        li.setProperty('povil_rank', str(rank))
        tag = li.getVideoInfoTag(offscreen=True)
        tag.setMediaType(media)
        tag.setTitle(data.get('title') or data['label'])
        for name, setter in [('year', tag.setYear), ('genre', tag.setGenres), ('plot', tag.setPlot),
                             ('originaltitle', tag.setOriginalTitle), ('plotoutline', tag.setPlotOutline),
                             ('mpaa', tag.setMpaa), ('runtime', tag.setDuration), ('studio', tag.setStudios),
                             ('country', tag.setCountries), ('director', tag.setDirectors), ('writer', tag.setWriters),
                             ('premiered', tag.setPremiered), ('tagline', tag.setTagLine), ('playcount', tag.setPlaycount),
                             ('trailer', tag.setTrailer), ('tag', tag.setTags)]:
            if data.get(name):
                setter(data[name])
        ids = {k: str(v) for k, v in (data.get('uniqueid') or {}).items() if v}
        if (data.get('imdbnumber') or '').startswith('tt'):
            ids.setdefault('imdb', data['imdbnumber'])
        if ids:
            default_id = next((key for key, value in ids.items() if value == data.get('imdbnumber')), next(iter(ids)))
            tag.setUniqueIDs(ids, default_id)
        if data.get('cast'):
            import xbmc
            tag.setCast([xbmc.Actor(p['name'], p.get('role', ''), p.get('order', -1), p.get('thumbnail', ''))
                         for p in data['cast'] if p.get('name')])
        if data.get('rating'):
            votes = str(data.get('votes') or '').replace(',', '')
            tag.setRating(float(data['rating']), int(votes) if votes.isdecimal() else 0)
        resume = data.get('resume') or {}
        if resume.get('position'):
            tag.setResumePoint(resume['position'], resume.get('total') or data.get('runtime') or 0)
    return data['file'], li, data['filetype'] == 'directory'


def main():
    import xbmc
    import xbmcgui
    import xbmcplugin
    handle = int(sys.argv[1])
    args = dict(parse_qsl(sys.argv[2].lstrip('?'))) if len(sys.argv) > 2 else {}
    try:
        media, path = source(args)
    except (ValueError, KeyError):
        xbmcplugin.endOfDirectory(handle, False, cacheToDisc=False)
        return
    try:
        files = directory(xbmc, path)
        items = [tile(xbmcgui, data, rank, media) for data, rank in ordered(files, args['row'] in WEEK)]
        if items and args['row'] == 'hub':
            items[0][1].setProperty('povil_rank_origin', args['provider'] + '-' + args['kind'])
        if files and not items:
            raise ValueError('unrecognized row')
        xbmcplugin.setContent(handle, media + 's')
        xbmcplugin.addDirectoryItems(handle, items)
    except Exception as exc:
        # Keep the ordinary POV row if this Kodi version cannot export its metadata.
        xbmc.log('Onyx ranked row: using native directory (%s)' % type(exc).__name__, xbmc.LOGWARNING)
        xbmcgui.Window(10000).setProperty('povil.rank.native.%d' % ROWS[args['row']], '1')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


if __name__ == '__main__':
    main()
