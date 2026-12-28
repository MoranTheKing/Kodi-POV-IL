"""Right-to-left rows for the Onyx skin (skin.povil.onyx).

Kodi draws a horizontal list from left to right only. For a Hebrew row the
first item has to sit on the right and the next ones to its left, so the
add-on hands the list over reversed, and the skin starts the row on its last
item (the original first one). Each reversed item carries the property
povil_rtl=1: the skin only moves to the end of a list that was reversed.

A list is reversed when:
* its URL carries povil_rtl=1 (the Onyx home rows), or
* POV or Umbrella builds it full screen (Videos window) while Onyx is the
  active skin and the add-on opens that list in one of Onyx's horizontal
  views (51, 55). Umbrella keeps its views per skin; for Onyx they start as
  51 (movies, TV shows, seasons) and 55 (episodes), as POV's do, and a view
  the user picks in Umbrella later is kept.
* Idan Plus builds a content list full screen while Onyx is active: Idan has
  one view setting for every skin, so Onyx's view 51 is set here after the
  list, and a list of folders (a channel's programmes) is marked as TV shows,
  so its pictures show as posters.
An episode sort (POV's season lists) gives way to the add-on's order, which
already is the episode order, so episode 1 ends up on the right. A name sort
(Idan Plus with its A-Z setting) is done here, the way Kodi does it, and then
reversed, so A (א) ends up on the right. A reversed list offers Kodi no sort
but its own order: Kodi saves the sort a user picks per list and applies it
again at every visit, and "by episode" put episode 1 back on the left
(field report, 29 Oct 2026). A list sorted any other way keeps its order and
is not marked. POV season folders in Onyx 2.0.3+ always offer Kodi's numeric
episode sort, whose primary key is season. The skin enforces descending order
on horizontal strips. A switch to a list doesn't ask POV for the folder again.

Each item of a home row (the 200 nearest its start) also gets the art
povil_blur: its picture as Kodi itself shrinks it to 10 pixels wide
(image://<picture>/transform?width=10),
and povil_blurfile: where Kodi keeps that small copy (special://thumbnails/,
named by CTextureCache::GetCacheFile), as .jpg. Kodi keeps a picture with
transparency (a channel's logo) as .png instead: a picture that is not a JPEG
also gets povil_blurpng, and Onyx tries both. Onyx draws the small copy over the
whole screen, a soft wash of the picture's colours, behind an item with no
backdrop of its own (Keshet's posters, a channel's logo) -- a skin cannot
build either address itself. Kodi shows a picture full size the first time it
shrinks it, so Onyx asks for povil_blur out of sight and draws the kept file.

An Idan Plus home row also gets what the Wizard fetched before for the
Onyx hero (hero_details.py): Keshet's summary, picture and title logo
(index.json, by folder path) and Kan's picture (kan_wide.json, by programme
id) go on the items themselves, so the hero shows them at once.

install() runs first thing in the add-on's entry script, on every request.
It wraps xbmcplugin once per interpreter (Idan Plus, and POV with fast
navigation, reuse theirs) and decides again for each request, so lists
served from the build's saved copies are reversed the same way and nothing
changes for any other request or skin.
"""
import re
import sys

FLAG = 'povil_rtl=1'
SKIN = 'skin.povil.onyx'
HORIZONTAL_VIEWS = ('51', '55')
MEDIA = ('movies', 'tvshows', 'seasons', 'episodes')
UMBRELLA_VIEWS = {'movies': '51', 'tvshows': '51', 'seasons': '51', 'episodes': '55'}
SEEDED = 'povil.umbrella_views_seeded'
DETAILS = 'special://profile/addon_data/plugin.program.kodipovilwizard/hero_details/'
KAN_ITEM = re.compile(r'[?&]module=kan(?:&|$)')
KAN_ID = re.compile(r'/p-(\d+)/?')
BLUR_ITEMS = 200
# A ranked row of the Onyx home ("Top 10"): its address says how many titles it shows
TOP = re.compile(r'[?&]povil_top=(\d{1,2})(?:&|$)')


def _query():
    return sys.argv[2] if len(sys.argv) > 2 else ''


def _umbrella_db():
    import xbmcvfs
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.video.umbrella/views.db')


def _view_skin():
    import xbmc
    return 'skin.povil.onyx2' if xbmc.getSkinDir() == 'skin.povil.onyx2' else SKIN


def seed_umbrella_views():
    """Umbrella's views for Onyx: the showcase views, unless the user chose others."""
    import os
    import sqlite3
    path = _umbrella_db()
    if not os.path.isdir(os.path.dirname(path)):
        return False
    con = sqlite3.connect(path, timeout=2)
    try:
        con.execute('CREATE TABLE IF NOT EXISTS views (skin TEXT, view_type TEXT, view_id TEXT, UNIQUE(skin, view_type));')
        con.executemany('INSERT OR IGNORE INTO views VALUES (?, ?, ?)',
                        [(_view_skin(), content, view) for content, view in UMBRELLA_VIEWS.items()])
        con.commit()
    finally:
        con.close()
    return True


def _seed_umbrella_once():
    """Seed once per Kodi session and profile: widgets and playback skip the
    database. The mark holds the database's path, which differs per profile."""
    import xbmcgui
    home = xbmcgui.Window(10000)
    path = _umbrella_db() + '|' + _view_skin()
    if home.getProperty(SEEDED) == path:
        return
    if seed_umbrella_views():
        home.setProperty(SEEDED, path)


def _pov_view_key(content, query):
    """POV's view type for this list: episode lists that are not a season's
    episodes (next episodes, in progress, calendars) use view.episodes_lists."""
    from urllib.parse import parse_qs
    mode = (parse_qs(query.lstrip('?')).get('mode') or [''])[0]
    if content == 'episodes' and mode != 'build_episode_list':
        return 'episodes_lists'
    return content


def _view_for(content, addon, query):
    if addon == 'idanplus':
        return '51'           # set by endOfDirectory for Onyx, whatever Idan's setting says
    if addon == 'umbrella':
        import sqlite3
        con = sqlite3.connect(_umbrella_db(), timeout=2)
        try:
            row = con.execute('SELECT view_id FROM views WHERE skin=? AND view_type=?', (_view_skin(), content)).fetchone()
        finally:
            con.close()
        return row[0] if row else ''
    import xbmcgui
    home, kind = xbmcgui.Window(10000), 'view.%s' % _pov_view_key(content, query)
    return home.getProperty('pov_' + kind) or _pov_views(home).get(kind, '')


def _pov_views(home):
    """In which view each kind of POV's lists opens. POV's service writes that down for the whole session, but it begins only
    after the home's first row (home_first.py, Onyx's Custom_1186_First.xml): whoever opened a list sooner got it from left to
    right, in whatever view Kodi had at hand (seen 28 Dec 2026). So the first list of a session looks it up itself."""
    import os
    import sqlite3
    import xbmcvfs
    path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/views.db')
    if not os.path.isfile(path):
        return {}
    con = sqlite3.connect(path, timeout=2)
    try:
        views = {str(kind): str(view) for kind, view in con.execute('SELECT view_type, view_id FROM views')}
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    for kind, view in views.items():
        home.setProperty('pov_' + kind, view)       # POV opens the list in this view a moment later (kodi_utils.set_view_mode)
    return views


def _pov_unwanted():
    """The words in a release's name that nobody wants: POV's search reads them from here, and its service puts them here, at its
    very end. The first film of a session may be chosen before that."""
    import xbmcgui
    home = xbmcgui.Window(10000)
    if home.getProperty('pov_unwanted'):
        return
    import xbmcaddon
    import xbmcvfs
    folder = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.pov').getAddonInfo('path'))
    with open(folder.rstrip('/\\') + '/resources/unwanted.json', encoding='utf-8') as fh:
        home.setProperty('pov_unwanted', fh.read())


def _season_strip_ready():
    import xbmc
    try:
        version = xbmc.getInfoLabel('System.AddonVersion(skin.povil.onyx)')
        return xbmc.getSkinDir() == SKIN and tuple(map(int, version.split('.'))) >= (2, 0, 3)
    except (AttributeError, ValueError, TypeError):
        return False


def _full_screen_view(content, addon, query):
    """The add-on's own view for this list is one of Onyx's horizontal views."""
    import xbmc
    import xbmcgui
    if not addon or xbmc.getSkinDir() not in (SKIN, 'skin.povil.onyx2') or xbmcgui.getCurrentWindowId() != 10025:
        return False
    if content not in MEDIA:
        return False
    return _view_for(content, addon, query) in HORIZONTAL_VIEWS


_FORMATTING = re.compile(r'\[/?(?:B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\]|\[COLOR [^\]]*\]|\[/COLOR\]', re.I)


def _name_key(listitem, ignore_the=False):
    """Kodi's name sort: formatting ignored, case folded, numbers by value
    (and a leading "The" ignored for SORT_METHOD_LABEL_IGNORE_THE)."""
    try:
        name = listitem.getLabel()
    except Exception:
        name = ''
    name = _FORMATTING.sub('', name or '').strip().casefold()
    if ignore_the and name.startswith('the '):
        name = name[4:]
    return [(0, int(part), '') if part.isdecimal() else (1, 0, part) for part in re.split(r'(\d+)', name) if part]


def _home_links(items):
    """Offer the parent folders on POV episodes, including the Next Episode row."""
    for url, item, _ in items:
        if not isinstance(url, str) or not url.startswith('plugin://plugin.video.pov/?'):
            continue
        ident = re.search(r'[?&]tmdb_id=([1-9][0-9]{0,8})(?:&|$)', url)
        season = re.search(r'[?&]season=(0|[1-9][0-9]{0,3})(?:&|$)', url)
        episode = re.search(r'[?&]mode=play_media(?:&|$)', url)
        if not ident or not season:
            continue
        if episode:
            if not re.search(r'[?&]mediatype=episode(?:&|$)', url):
                continue
        elif not re.search(r'[?&]mode=build_episode_list(?:&|$)', url):
            continue
        prefix = 'RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=favourite_series&tmdb_id=' + ident[1]
        links = []
        if episode:
            title = 'עונה ' + season[1] if season[1] != '0' else 'פרקים מיוחדים'
            links.append(('הוספת ' + title + ' למסך הבית', prefix + '&season=' + season[1] + ')'))
        links.append(('הוספת הסדרה כולה למסך הבית', prefix + ')'))
        try:
            # Kodi numbers menu properties from zero for each call. A second
            # addContextMenuItems would replace POV's options and extras.
            for slot in range(48):
                if not item.getProperty('contextmenulabel(%d)' % slot):
                    for index, (label, command) in enumerate(links, slot):
                        item.setProperty('contextmenulabel(%d)' % index, label)
                        item.setProperty('contextmenuaction(%d)' % index, command)
                    break
        except (AttributeError, RuntimeError, TypeError):
            pass


def _favourite_folder(items, kind, by_name):
    """Run after snapshot replay, before horizontal RTL. Pinned entries keep their ends."""
    import pov_favorites_order
    flip = pov_favorites_order.direction(kind, by_name)
    if by_name:
        label = 'מת׳ עד א׳' if flip else 'מא׳ עד ת׳'
    else:
        label = 'הישנים קודם' if flip else 'החדשים קודם'
    result = []
    for url, item, folder in items:
        # Kodi persists sort state by folder URL. Keep seasons opened here
        # independent from the same series opened in the general catalogue.
        if (kind == 'tvshows' and folder and isinstance(url, str)
                and url.startswith('plugin://plugin.video.pov/?')
                and re.search(r'[?&]mode=build_season_list(?:&|$)', url)
                and '&povil_from=' not in url):
            url += '&povil_from=favorites'
        item.setProperty('povil_fav_dir', label)
        item.setProperty('povil_fav_sort', 'לפי שם' if by_name else 'לפי מועד הוספה')
        result.append((url, item, folder))
    if flip:
        ends = {'top': [], 'bottom': []}
        middle = []
        for entry in result:
            ends.get(_pinned(entry[1]), middle).append(entry)
        result = ends['top'] + middle[::-1] + ends['bottom']
    return result


def _favourites_by_name(query):
    """This list is POV's own favourites and the viewer chose them by name."""
    if 'action=favorites_' not in (query or ''):
        return False
    try:
        import pov_favorites_order
        return pov_favorites_order.current() == pov_favorites_order.BY_NAME
    except Exception:
        return False


def _pinned(listitem):
    """Where the add-on pinned an item (SpecialSort: top / bottom), if anywhere."""
    try:
        return (listitem.getProperty('SpecialSort') or '').lower()
    except Exception:
        return ''


_BIT_REVERSED = bytes(int('{:08b}'.format(i)[::-1], 2) for i in range(256))


def _kodi_cache_file(url, ext='.jpg'):
    """Kodi's name for the copy it keeps of url: CRC-32/MPEG-2 (no final xor) of the
    lower-case address -- zlib's reflected CRC over bit-reversed bytes, reversed."""
    import zlib
    crc = ~zlib.crc32(url.lower().encode('utf-8').translate(_BIT_REVERSED)) & 0xFFFFFFFF
    name = '{:08x}'.format(int('{:032b}'.format(crc)[::-1], 2))
    return 'special://thumbnails/%s/%s%s' % (name[0], name, ext)


def blur_art(listitem):
    """povil_blur / povil_blurfile / povil_blurpng: the item's picture shrunk by Kodi (see above)."""
    url = ''
    for art in ('thumb', 'poster', 'icon'):
        url = listitem.getArt(art)
        if url:
            break
    if not url or url.startswith('image://') or ('/' not in url and '\\' not in url):
        return      # a skin's own icon name (DefaultFolder.png): nothing Kodi could shrink
    from urllib.parse import quote
    small = 'image://%s/transform?width=10' % quote(url, safe='')
    base = _kodi_cache_file(small, '')
    jpeg = url.lower().split('|')[0].split('?')[0].endswith(('.jpg', '.jpeg'))
    listitem.setArt({'povil_blur': small, 'povil_blurfile': base + '.jpg', 'povil_blurpng': '' if jpeg else base + '.png'})


def _enrich(items):
    """The details hero_details.py fetched before, on Idan Plus's own items (see above)."""
    import json
    import os
    from urllib.parse import unquote_plus
    import xbmcvfs
    folder = xbmcvfs.translatePath(DETAILS)

    def load(name):
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as fh:
                return json.load(fh) or {}
        except (OSError, ValueError):
            return {}
    urls = [entry[0] or '' for entry in items]
    # each file only for a row that has its kind of items (Keshet's index is ~0.5 MB)
    index = load('index.json') if any('module=keshet' in url for url in urls) else {}
    kan = (load('kan_wide.json').get('wide') or {}) if any(KAN_ITEM.search(url) for url in urls) else {}
    if not index and not kan:
        return
    for url, listitem, _folder in items:
        details = index.get(url)
        if not details and kan and url and KAN_ITEM.search(url):
            match = KAN_ID.search(unquote_plus(unquote_plus(url)))
            details = {'fanart': kan.get(match.group(1), '')} if match else None
        if not details:
            continue
        try:
            art = {}
            if details.get('fanart'):
                art['fanart'] = details['fanart']
            if details.get('logo'):
                art['povil_logo'] = details['logo']
            if art:
                listitem.setArt(art)
            if details.get('plot'):
                listitem.getVideoInfoTag().setPlot(details['plot'])
        except Exception:
            pass


def item_id(url, item):
    from urllib.parse import parse_qs, urlsplit
    ident = parse_qs(urlsplit(url).query).get('tmdb_id', [''])[0]
    return str(ident or item.getVideoInfoTag().getUniqueID('tmdb'))


def _rank_moves(query, items):
    """Compare only verified, complete build rows. Never infer a move from Trakt,
    skipped metadata, a different profile, or an individual viewing history."""
    if len(items) != 10 or 'povil_community_' not in query:
        return {}
    try:
        import json
        import time
        import xbmcvfs
        from urllib.parse import parse_qs
        action = parse_qs(query.lstrip('?')).get('action', [''])[0]
        kind = {'povil_community_movies': 'movie', 'povil_community_tvshows': 'tv'}[action]
        path = xbmcvfs.translatePath('special://profile/addon_data/plugin.program.kodipovilwizard/community_top.json')
        with open(path, encoding='utf-8') as stream:
            data = json.loads(stream.read(32768))
        current = data[kind]
        at = data.get(kind + '_at', data.get('at'))
        if kind + '_previous' in data:
            prev = data[kind + '_previous']
        else:
            # Onyx already tracked verified charts for its focused-title badge
            # before the Wizard kept a pair. Reuse that profile's chart on upgrade.
            chart = xbmcvfs.translatePath('special://profile/addon_data/skin.povil.onyx/charts.json')
            with open(chart, encoding='utf-8') as stream:
                saved = json.loads(stream.read(2800))[kind]
            ids = saved['ids']
            if not isinstance(ids, list) or type(saved['at']) is not int or saved['at'] > at:
                return {}
            if ids == [str(i) for i in current]:
                ids, when = saved['before'], saved['since']
                if when >= saved['at']:
                    return {}
            else:
                when = saved['at']
            if not isinstance(ids, list) or len(ids) != 10 or not all(
                    isinstance(i, str) and re.fullmatch('[1-9][0-9]{0,7}', i) for i in ids):
                return {}
            prev = {'ids': [int(i) for i in ids], 'at': when}
        before = prev['ids']
        if type(at) is not int or type(prev['at']) is not int:
            return {}
        if not (0 < prev['at'] < at <= time.time() < prev['at'] + 7 * 86400):
            return {}
        for ids in (before, current):
            if not isinstance(ids, list) or len(ids) != 10 or len(set(ids)) != 10:
                return {}
            if any(type(i) is not int or not 0 < i < 100000000 for i in ids):
                return {}
        for index, (url, item, _) in enumerate(items):
            if item_id(url, item) != str(current[index]):
                return {}
        ranks = {ident: index for index, ident in enumerate(before)}
        return {pos + 1: ranks[ident] - pos if ident in ranks else 'new'
                for pos, ident in enumerate(current) if ranks.get(ident) != pos}
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RuntimeError):
        return {}


def _wrap(xbmcplugin, state):
    original = {name: getattr(xbmcplugin, name) for name in
                ('addDirectoryItem', 'addDirectoryItems', 'addSortMethod', 'endOfDirectory', 'setContent')}
    own_order = {getattr(xbmcplugin, n, None) for n in ('SORT_METHOD_UNSORTED', 'SORT_METHOD_NONE')} - {None}
    unsorted = getattr(xbmcplugin, 'SORT_METHOD_UNSORTED', None)
    episode_sort = getattr(xbmcplugin, 'SORT_METHOD_EPISODE', None)
    by_name = {getattr(xbmcplugin, n, None) for n in ('SORT_METHOD_LABEL', 'SORT_METHOD_LABEL_IGNORE_THE')} - {None}
    ignore_the = getattr(xbmcplugin, 'SORT_METHOD_LABEL_IGNORE_THE', None)

    if hasattr(xbmcplugin, 'setProperty'):
        set_property = xbmcplugin.setProperty

        def setProperty(handle, key, value):
            if key == 'povil.saved':
                state['saved'] = value
            return set_property(handle, key, value)

        xbmcplugin.setProperty = setProperty

    def _keep(url, listitem, is_folder):
        state['items'].append((url, listitem, bool(is_folder)))

    def addDirectoryItem(handle, url=None, listitem=None, isFolder=False, totalItems=0, **kwargs):
        if not state['active']:
            return original['addDirectoryItem'](handle, url, listitem, isFolder, totalItems, **kwargs)
        _keep(url if url is not None else kwargs.get('url'),
              listitem if listitem is not None else kwargs.get('listitem'),
              kwargs.get('isFolder', isFolder))
        return True

    def addDirectoryItems(handle, items=None, totalItems=0, **kwargs):
        if not state['active']:
            return original['addDirectoryItems'](handle, items, totalItems, **kwargs)
        for entry in (items if items is not None else kwargs.get('items') or []):
            _keep(entry[0], entry[1], entry[2] if len(entry) > 2 else False)
        return True

    def addSortMethod(handle, sortMethod=None, *args, **kwargs):
        if not state['active']:
            return original['addSortMethod'](handle, sortMethod, *args, **kwargs)
        state['sorts'].append((sortMethod if sortMethod is not None else kwargs.pop('sortMethod', None), args, kwargs))
        return None

    def setContent(handle, content):
        state['content'] = content
        return original['setContent'](handle, content)

    def endOfDirectory(handle, succeeded=True, updateListing=False, cacheToDisc=True):
        if not state['active']:
            return original['endOfDirectory'](handle, succeeded, updateListing, cacheToDisc)
        items, sorts = state['items'], state['sorts']
        state.update(active=False, items=[], sorts=[])
        first = sorts[0][0] if sorts else None
        reverse = False
        if succeeded and items and (first is None or first in own_order or first == episode_sort or first in by_name):
            reverse = state['flagged']
            if not reverse:
                try:
                    reverse = _full_screen_view(state['content'], state['addon'], state['query'])
                except Exception:
                    reverse = False
        named = succeeded and items and _favourites_by_name(state.get('query'))
        if named:
            # POV's own favourites, by name when the viewer chose that (pov_favorites_order.py): by the
            # name on screen. POV's query orders them by the name it stored when the title was saved,
            # which may be the title in another language (seen in the QA Kodi: a film saved under its
            # English name stood first among Hebrew ones).
            try:
                ends = {'top': [], 'bottom': []}
                middle = []
                for entry in items:
                    ends.get(_pinned(entry[1]), middle).append(entry)
                items = ends['top'] + sorted(middle, key=lambda entry: _name_key(entry[1], True)) + ends['bottom']
            except Exception:
                pass                 # never lose a list over a name: POV's own order
        kind = state['content']
        if (succeeded and items and state['addon'] == 'pov' and not state['flagged']
                and kind in ('movies', 'tvshows') and 'action=favorites_' in state['query']):
            try:
                import xbmcgui
                from urllib.parse import parse_qs
                params = parse_qs(state['query'].lstrip('?'))
                if (params.get('action') == ['favorites_' + kind]
                        and params.get('mode') == ['build_' + kind[:-1] + '_list']
                        and xbmcgui.getCurrentWindowId() == 10025):
                    items = _favourite_folder(items, kind, named)
                    sorts = [(unsorted, (), {})] if unsorted is not None else []
                    first = unsorted
            except (AttributeError, ImportError, OSError, RuntimeError, ValueError):
                pass
        if reverse and first in by_name:
            try:
                # items the add-on pinned (a next page) keep their end
                ends = {'top': [], 'bottom': []}
                middle = []
                for entry in items:
                    ends.get(_pinned(entry[1]), middle).append(entry)
                drop_the = first == ignore_the
                middle = sorted(middle, key=lambda entry: _name_key(entry[1], drop_the))
                items = ends['top'] + middle + ends['bottom']
            except Exception:
                reverse = False      # never lose a list over a name: the add-on's own order
        if reverse and state['flagged']:
            # A ranked home row (povil_top=N, Onyx's "Top 10"): the list's first N titles and nothing after them --
            # not the add-on's next-page item either (a tile "more" after the tenth place).
            try:
                top = TOP.search(state.get('query') or '')
                if top and int(top.group(1)) > 0:
                    items = [entry for entry in items
                             if 'new_page=' not in str(entry[0]) and 'Page&url=' not in str(entry[0])][:int(top.group(1))]
            except Exception:
                pass                 # never lose a row over its length: the whole list
        if succeeded and items and state['addon'] == 'pov' and kind in ('episodes', 'seasons'):
            _home_links(items)
        numeric_seasons = (succeeded and items and state['addon'] == 'pov' and state['content'] == 'seasons'
                           and not state['flagged'] and episode_sort is not None and len(sorts) == 1
                           and first in own_order and re.search(r'(?:^|[?&])mode=build_season_list(?:&|$)', state['query']))
        if numeric_seasons:
            import xbmcgui
            numeric_seasons = xbmcgui.getCurrentWindowId() == 10025
            if numeric_seasons and reverse:
                # A skin that did not update yet cannot keep the strip RTL.
                numeric_seasons = _season_strip_ready()
        if reverse:
            query = state.get('query') or ''
            chart = (state['flagged'] and state['addon'] == 'pov' and
                     re.search(r'(?:^|[?&])action=povil_community_(movies|tvshows)(?:&|$)', query))
            moves = _rank_moves(query, items) if chart else {}
            items.reverse()
            # the shrunk picture for the 200 items nearest the row's start (now its
            # end): a row of 663 (Keshet) costs a few milliseconds, not dozens
            blur_from = len(items) - BLUR_ITEMS if state['flagged'] else len(items)
            for index, (_url, listitem, _folder) in enumerate(items):
                try:
                    listitem.setProperty('povil_rtl', '1')
                    if numeric_seasons:
                        listitem.setProperty('povil_season_order', '1')
                    # the item's place in the add-on's own order (the first is 1): Onyx writes it
                    # beside the picture in a row that ranks its titles
                    rank = len(items) - index
                    listitem.setProperty('povil_rank', str(rank))
                    change = moves.get(rank)
                    if change == 'new':
                        listitem.setProperty('povil_change', 'חדש')
                    elif change:
                        arrow = 'rise15' if change > 0 else 'fall15'
                        listitem.setProperty('povil_arrow', 'povil/studio/' + arrow + '.png')
                        listitem.setProperty('povil_change', str(abs(change)))
                    # Kodi would move a pinned item (Umbrella's next page:
                    # SpecialSort=bottom) back to the end, the row's first place
                    listitem.setProperty('SpecialSort', '')
                    if index >= blur_from:
                        blur_art(listitem)
                    if chart and 1 <= rank <= 10:
                        # Attach to the normal long-press menu. Keep all POV actions.
                        import xbmc
                        if xbmc.getSkinDir() == 'skin.povil.onyx':
                            ident = item_id(_url, listitem)
                            if re.fullmatch('[1-9][0-9]{0,7}', ident):
                                kind = 'movie' if chart.group(1) == 'movies' else 'tvshow'
                                cmd = 'RunScript(special://skin/scripts/onyx21.py,weekly,%s,%s)' % (kind, ident)
                                listitem.addContextMenuItems([('מגמת הדירוג בבילד', cmd)])
                except Exception:
                    pass
            # Only the list's own (reversed) order: a sort saved for this list
            # (Kodi keeps the one a user picked) then has nothing to re-apply.
            sorts = [(unsorted, (), {})] if unsorted is not None else []
        if numeric_seasons:
            # The viewer may switch views without another request. Offer a
            # numeric sort even when POV opened the folder in a horizontal view.
            sorts = [(episode_sort, (), {})]
        for method, args, kwargs in sorts:
            original['addSortMethod'](handle, method, *args, **kwargs)
        idan_view = reverse and not state['flagged'] and state['addon'] == 'idanplus'
        if reverse and state['flagged'] and state['addon'] == 'idanplus':
            try:
                _enrich(items)
            except Exception:
                pass
        content = state['content']
        if idan_view and all(folder for _url, _item, folder in items):
            content = 'tvshows'                             # programmes: posters, not 16:9
            original['setContent'](handle, content)
        if succeeded and state['addon'] in ('pov', 'umbrella'):
            query = state['query']
            if any(token in query for token in (
                    'navigator.favorites', 'navigator.my_content', 'navigator.trakt_', 'action=favorites_',
                    'action=trakt_favorites', 'action=trakt_collection', 'action=trakt_watchlist',
                    'action=mdblist_watchlist', 'action=mdblist_collection', 'getFavourites',
                    'favouriteNavigator', 'movieNavigator', 'tvNavigator', 'mymovie', 'mytv',
                    'traktwatchlist', 'traktcollection', 'mdbUser')):
                try:
                    import povil_saved_counts
                    povil_saved_counts.decorate(xbmcplugin, handle, state['addon'], query, items)
                except Exception:
                    pass
            if items and state['flagged'] and state.get('saved') is not None:
                try:
                    items[0][1].setProperty('povil.saved', state['saved'])
                except Exception:
                    pass
        if items:
            original['addDirectoryItems'](handle, items, len(items))
        done = original['endOfDirectory'](handle, succeeded, updateListing, cacheToDisc)
        if idan_view:
            try:
                # POV's own: waits until the list is on screen, then sets the view
                import pov_view_mode
                pov_view_mode.force_view('51', content)
            except Exception:
                pass
        return done

    xbmcplugin.addDirectoryItem = addDirectoryItem
    xbmcplugin.addDirectoryItems = addDirectoryItems
    xbmcplugin.addSortMethod = addSortMethod
    xbmcplugin.setContent = setContent
    xbmcplugin.endOfDirectory = endOfDirectory


def install(pov=False, umbrella=False):
    """Decide for this request; wrap xbmcplugin the first time only."""
    try:
        import xbmc
        import xbmcplugin
    except ImportError:
        return False
    state = getattr(xbmcplugin, '_povil_rtl_state', None)
    if state is None:
        state = {}
        _wrap(xbmcplugin, state)
        xbmcplugin._povil_rtl_state = state
    query = _query()
    addon = 'umbrella' if umbrella else ('pov' if pov else '')
    if not addon and sys.argv and 'plugin.video.idanplus' in sys.argv[0]:
        addon = 'idanplus'     # its hook (default.py) passes no flag
    flagged = FLAG in query
    onyx = xbmc.getSkinDir() in (SKIN, 'skin.povil.onyx2')
    state.update(items=[], sorts=[], content='', query=query, addon=addon, flagged=flagged,
                 saved=None, verified_empty=set(),
                 active=flagged or bool(addon and onyx))
    if umbrella and onyx:
        try:
            _seed_umbrella_once()
        except Exception:
            pass
    if pov and 'mode=play_media' in query:
        try:
            _pov_unwanted()
        except Exception:
            pass
    return state['active']
