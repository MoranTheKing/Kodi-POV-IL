"""Kodi's favourites as a right-to-left home row (the Onyx skin).

Kodi lists favourites itself (favourites://) with the first one on the left;
the Onyx home starts every row on the right. This route lists the same
favourites -- read from special://profile/favourites.xml, the file Kodi keeps
them in -- last first, each marked povil_rtl=1, so the skin starts the row on
the first favourite, on the right.

Each favourite carries the Onyx soft wash of its picture (povil_rtl.blur_art).

A tap runs the favourite's own command (mode=favourite_run). The row may be
older than the file, so the favourite at that place must still carry the
same name; otherwise the first favourite of that name runs, and with none
left the home is refreshed.

default.py hands both modes here before the Wizard's router: a home row
should not pay for the Wizard's menus. Nothing is listed or run in a kids
profile.
"""
import xml.etree.ElementTree as ET

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

BASE = 'plugin://plugin.program.kodipovilwizard/'
FAVOURITE = 'favourites://'
KODI_SAFE = '-_.!()'          # what Kodi's own URL encoding leaves as it is
FILE = 'special://profile/favourites.xml'


def kodi_url(command):
    """The favourite's address exactly as Kodi writes it: favourites:// + Kodi's URL encoding of the command, and
    nothing after it (Kodi 21, FavouritesURL.cpp; CURL::Encode leaves letters, digits and -_.!() as they are and
    writes every other byte as %xx in LOWER case). Kodi finds the favourite that "remove", "rename" and "move" act on
    by comparing this address as a string (ContextMenus.cpp). Python's quote() writes %3A, %2F: the menu was there,
    and it did nothing on any favourite whose command has a ':' or a '/' -- a film's or a series' always (a viewer,
    Nov 2026: "I press remove and it doesn't remove"; QA Kodi: 36 of 42 favourites). (ListItem.FileNameAndPath shows
    a '/' at the end of every favourites:// address, Kodi's own too: CURL adds it when it shows one -- not in it.)"""
    out = []
    for byte in command.encode('utf-8'):
        char = chr(byte)
        if (char.isascii() and char.isalnum()) or char in KODI_SAFE:
            out.append(char)
        else:
            out.append('%%%02x' % byte)
    return FAVOURITE + ''.join(out)


def read():
    """[(name, thumb, command)] in Kodi's order; [] when there are none."""
    try:
        root = ET.parse(xbmcvfs.translatePath(FILE)).getroot()
    except (OSError, ET.ParseError):
        return []
    favourites = []
    for node in root.iter('favourite'):
        command = (node.text or '').strip()
        if command:
            favourites.append((node.get('name') or '', node.get('thumb') or '', command))
    return favourites


def _child():
    """A kids profile, or no way to tell: then nothing is listed or run."""
    try:
        from resources.libs.patches import profile_age_guard
        return profile_age_guard.active_policy() is not None
    except Exception:
        return True


def _blur(item):
    """The Onyx soft wash of the favourite's picture (povil_rtl.blur_art)."""
    try:
        from resources.libs.patches import povil_rtl
        povil_rtl.blur_art(item)
    except Exception:
        pass


def row(handle):
    items = []
    if not _child():
        favourites = read()
        for index in reversed(range(len(favourites))):
            name, thumb, command = favourites[index]
            item = xbmcgui.ListItem(name, offscreen=True)
            if thumb:
                item.setArt({'thumb': thumb, 'icon': thumb})
                _blur(item)
            item.setProperty('povil_rtl', '1')
            item.setProperty('IsPlayable', 'false')
            # The favourite's own address, as Kodi's favourites list writes it. Kodi then knows the
            # item for the favourite it is: its menu offers "remove from favourites", and a press runs
            # the favourite's command. As a link to this add-on (mode=favourite_run) the item was a
            # stranger: the menu offered "add to favourites" -- a second, broken copy -- and no way
            # to remove the real one (field report with a video, Nov 2026).
            items.append((kodi_url(command), item, False))
    if items:
        xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def run(handle, params):
    if handle >= 0:
        # Kodi may start a non-playable item as media: nothing to play here
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
    if _child():
        return
    favourites = read()
    name = params.get('n', '')
    try:
        index = int(params.get('i', ''))
    except ValueError:
        index = -1
    if not (0 <= index < len(favourites) and favourites[index][0] == name):
        index = next((i for i, fav in enumerate(favourites) if fav[0] == name), -1)
    if index < 0:
        xbmc.executebuiltin('Container.Refresh')
        return
    xbmc.executebuiltin(favourites[index][2])


def _target(path):
    """A POV folder's identity, independent of parameter order or display options."""
    from urllib.parse import parse_qs, urlsplit
    import re
    try:
        url = urlsplit(path)
        if url.scheme != 'plugin' or url.netloc != 'plugin.video.pov' or url.path != '/':
            return None
        params = parse_qs(url.query, keep_blank_values=True)
        ids = params.get('tmdb_id') or []
        if len(ids) != 1 or not re.fullmatch('[1-9][0-9]{0,8}', ids[0]):
            return None
        if params.get('mode') == ['build_season_list']:
            return ids[0], None
        seasons = params.get('season') or []
        if (params.get('mode') == ['build_episode_list'] and len(seasons) == 1
                and re.fullmatch('0|[1-9][0-9]{0,3}', seasons[0])):
            return ids[0], seasons[0]
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def add_series(params):
    """Use Kodi's own API. A duplicate add would toggle the shortcut off."""
    import json
    import re
    import time
    if _child() or xbmc.getSkinDir() != 'skin.povil.onyx':
        return
    ident, season = params.get('tmdb_id', ''), params.get('season')
    if (not re.fullmatch('[1-9][0-9]{0,8}', ident)
            or season is not None and not re.fullmatch('0|[1-9][0-9]{0,3}', season)):
        return

    def info(key):
        return xbmc.getInfoLabel('ListItem.' + key).strip()

    def tell(text):
        xbmcgui.Dialog().notification('מסך הבית', text, time=2700, sound=False)

    def rpc(method, args):
        payload = dict(jsonrpc='2.0', id=1, method='Favourites.' + method, params=args)
        response = json.loads(xbmc.executeJSONRPC(json.dumps(payload)))
        return response['result']

    title = info('TVShowTitle')
    if (not title or info('UniqueID(tmdb)') != ident or info('DBType') not in ('season', 'episode')
            or season is not None and info('Season') != season):
        tell('בחרו שוב את הסדרה או הפרק')
        return
    if season is None:
        path = 'plugin://plugin.video.pov/?mode=build_season_list&tmdb_id=' + ident
    else:
        path = 'plugin://plugin.video.pov/?mode=build_episode_list&season=' + season + '&tmdb_id=' + ident
        title += ' · ' + ('עונה ' + season if season != '0' else 'פרקים מיוחדים')
    thumb = info('Art(tvshow.poster)') or info('Art(poster)')
    if not thumb.startswith(('https://image.tmdb.org/', 'https://images.tmdb.org/')):
        thumb = ''
    try:
        # Kodi is the owner of favourites.xml, including the in-memory list.
        result = rpc('GetFavourites', {'properties': ['window', 'windowparameter']})
        if not isinstance(result.get('favourites'), list):
            raise ValueError()
        if any(i.get('type') == 'window' and _target(i.get('windowparameter', '')) == (ident, season)
               for i in result['favourites']):
            tell('הקיצור כבר נמצא במועדפים')
            return
        if _child():
            return
        entry = dict(title=title, type='window', window='videos', windowparameter=path)
        if thumb:
            entry['thumbnail'] = thumb
        if rpc('AddFavourite', entry) != 'OK':
            raise ValueError()
        xbmcgui.Window(10000).setProperty('povil.fav.t', str(time.time()))
        tell('נשמר במועדפים · ' + title)
    except (ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        tell('שמירת הקיצור לא הצליחה')
