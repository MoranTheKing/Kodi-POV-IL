# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# Seed Arctic Fuse 3 with POV-first home widgets.
#
# AF3's upstream defaults point at Kodi library smart-playlists
# (InProgressMovies.xsp, NewMovies.xsp, etc.). This build is a
# streaming/POV build, so those lists are empty on fresh installs and
# the user sees "No Results" everywhere. We write script.skinvariables'
# per-user node files instead of patching AF3 XML directly; that keeps
# the skin updatable while giving existing installs a proper POV home.

import json
import os
import re
import sys
import time
from urllib.parse import quote

try:
    import ast
    import sqlite3
except Exception:
    ast = None
    sqlite3 = None

try:
  import sys, xbmcvfs
  p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')
  sys.path.append(p) if p not in sys.path else None
  import pov_visibility_mgr
except ImportError:
  pov_visibility_mgr = None

try:
    import xbmc
    import xbmcaddon
    import xbmcvfs
except ImportError:
    xbmc = None
    xbmcaddon = None
    xbmcvfs = None


AF3_SKIN_ID = 'skin.arctic.fuse.3'
PATCH_VERSION = '2026-10-04-pov-home-v25'
# Must track wizard.py's AF3_CE_SKIN_VERSION, which is the version actually
# shipped in the pack. It did not: the wizard went to 6.3.2.14 and this stayed
# at 6.3.2.9, so every AF3 user already ON the correct pack was told to
# "upgrade" on every single boot -- a progress dialog and five add-on
# re-registrations, forever, for nothing.
AF3_CE_VERSION = '6.3.2.14'
# AF3's bundled TMDbHelper 6.15.6 imports jurialmunkey.ftools, which only
# exists from script.module.jurialmunkey 0.2.35. Users who switched to AF3
# while an older jurialmunkey (e.g. 0.2.28) was on disk get a TMDbHelper that
# crash-loops its service on every startup -> AF3 widgets/ratings break. If we
# detect an older jurialmunkey we re-trigger the deps-pack install (which now
# has a version gate and overwrites the stale copy).
JURIALMUNKEY_MIN_VERSION = '0.2.35'

BASE_NODES = 'special://profile/addon_data/script.skinvariables/nodes/'
AF3_NODES = BASE_NODES + AF3_SKIN_ID + '/'
# Our merge "baseline" sidecars live in OUR addon_data, NOT in the
# skinvariables nodes folder, so skinvariables never sees/parses them.
POV_BASELINE_DIR = ('special://profile/addon_data/'
                    'service.subtitles.kodipovilai/widget_baselines/')
AF3_FONT_XML = 'special://home/addons/' + AF3_SKIN_ID + '/1080i/Font.xml'
AF3_FONT_DIR = 'special://home/addons/' + AF3_SKIN_ID + '/fonts/'
AF3_NOTO_FONT = AF3_FONT_DIR + 'NotoSans-Regular.ttf'
AF3_XML_DIR = 'special://home/addons/' + AF3_SKIN_ID + '/1080i/'
AF3_INFO_XML = AF3_XML_DIR + 'Includes_Info.xml'
AF3_HEBREW_PO = (
    'special://home/addons/' + AF3_SKIN_ID +
    '/language/resource.language.he_il/strings.po')
POV_MEDIA_BASE = 'special://home/addons/plugin.video.pov/resources/skins/Default/media/'
BUNDLED_NOTO_FONT = os.path.join(
    os.path.dirname(__file__), 'media_assets', 'fonts', 'NotoSans-Regular.ttf')


FONT_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<fonts>

    <fontset id="Default" unicode="true">
        <include content="Font_Default">
            <param name="font_bold">NotoSans-Regular.ttf</param>
            <param name="font_regular">NotoSans-Regular.ttf</param>
            <param name="font_light">NotoSans-Regular.ttf</param>
            <param name="font_bold_spaced">NotoSans-Regular.ttf</param>
            <param name="style_light">light</param>

            <param name="plot_linespacing_head">1.03</param>
            <param name="plot_linespacing_midi">1.45</param>
            <param name="plot_linespacing_main">1.13</param>
            <param name="plot_linespacing_mini">1.20</param>
            <param name="plot_linespacing_tiny">1.11</param>
        </include>
    </fontset>

    <fontset id="Default (Unicode)" unicode="true">
        <include content="Font_Default">
            <param name="font_bold">NotoSans-Regular.ttf</param>
            <param name="font_regular">NotoSans-Regular.ttf</param>
            <param name="font_light">NotoSans-Regular.ttf</param>
            <param name="font_bold_spaced">NotoSans-Regular.ttf</param>
            <param name="style_light">light</param>

            <param name="plot_linespacing_head">1.03</param>
            <param name="plot_linespacing_midi">1.45</param>
            <param name="plot_linespacing_main">1.13</param>
            <param name="plot_linespacing_mini">1.20</param>
            <param name="plot_linespacing_tiny">1.11</param>
        </include>
    </fontset>
</fonts>
'''


HEBREW_STRINGS_PO = '''# Kodi Media Center language file
# Addon Name: Arctic Fuse 3
# Language: Hebrew

msgid ""
msgstr ""
"Project-Id-Version: Arctic Fuse 3 POV IL\\n"
"Language: he_IL\\n"
"MIME-Version: 1.0\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"

msgctxt "#31077"
msgid "More Information"
msgstr "מידע נוסף"

msgctxt "#31600"
msgid "Ends at"
msgstr "מסתיים ב-"

msgctxt "#31016"
msgid "Sort by"
msgstr "מיון לפי"

msgctxt "#31022"
msgid "items"
msgstr "פריטים"

msgctxt "#31281"
msgid "Welcome"
msgstr "ברוכים הבאים"

msgctxt "#31324"
msgid "Content"
msgstr "תוכן"

msgctxt "#31639"
msgid "Custom"
msgstr "מותאם אישית"

msgctxt "#31850"
msgid "Results"
msgstr "תוצאות"

msgctxt "#31851"
msgid "Sources"
msgstr "מקורות"

msgctxt "#31852"
msgid "Decade"
msgstr "עשור"

msgctxt "#31861"
msgid "No results"
msgstr "אין תוצאות"

msgctxt "#31863"
msgid "Search for"
msgstr "חפשו"

msgctxt "#31864"
msgid "movies, TV shows, people and more"
msgstr "סרטים, סדרות, שחקנים ועוד"

msgctxt "#31865"
msgid "Enter a search term to begin."
msgstr "הקלידו מילת חיפוש כדי להתחיל."
'''


def _pov(action='', mode='', name='', icon='', extra=''):
    params = []
    if action:
        params.append(('action', action))
    if icon:
        params.append(('iconImage', icon))
    if mode:
        params.append(('mode', mode))
    if name:
        params.append(('name', name))
    # AF3's JSON-side limit controls only what the skin renders. Carry the
    # same budget into POV so hidden items never enter its metadata workers.
    if mode in ('build_movie_list', 'build_tvshow_list',
                'build_next_episode'):
        params.append(('widget_limit', '7'))
    if extra:
        for part in extra.split('&'):
            if part:
                key, _, value = part.partition('=')
                params.append((key, value))
    return 'plugin://plugin.video.pov/?' + '&'.join(
        '{0}={1}'.format(k, v) for k, v in params)


def _shortcut_folder(name, icon='folder.png'):
    return (
        'plugin://plugin.video.pov/?external_list_item=True'
        '&iconImage={0}'
        '&mode=navigator.build_shortcut_folder_list'
        '&name={1}'
        '&shortcut_folder=True'
    ).format(quote(icon, safe=''), quote(name, safe=''))


# Streaming-network rows (Netflix/Disney+/…). FENtastic ships these as
# individual favourites.xml tiles that open a POV tmdb_tv_networks list
# filtered by network_id; AF3 had none, so we generate one POV widget per
# network. These are POV ListItems -> Hebrew + play through POV scrapers.
# (name, tmdb network_id, its picture among the build's, povil_icons)
_NETWORKS = (
    ('Netflix',    '213',  'Shows_Netflix.png'),
    ('Disney+',    '2739', 'Shows_Disney_Plus.png'),
    ('Apple TV+',  '2552', 'Shows_AppleTV.png'),
    ('HBO',        '49',   'Shows_HBO.png'),
    ('HBO Max',    '3186', 'Shows_HBO_Max.png'),
    ('FOX',        '19',   'Shows_FOX.png'),
    ('Amazon',     '1024', 'Shows_Amazon.png'),
    ('Hulu',       '453',  'Shows_Hulu.png'),
    ('The CW',     '71',   'Shows_CW.png'),
)

def _net_widget(name, net_id, icon_file):
    icon_path = ('special://home/media/povil_icons/'
                 + icon_file)
    # _pov() does NOT url-encode its args (the existing tiles pass a
    # pre-encoded iconImage and %20-escaped name), so encode here: the
    # icon contains '://' and '/', and names like "The CW"/"Disney+"
    # contain a space/'+' that would corrupt the query string raw.
    return {
        'label': name,
        'icon': icon_path,
        'path': _pov('tmdb_tv_networks', 'build_tvshow_list',
                     quote(name, safe=''), quote(icon_path, safe=''),
                     extra='network_id=' + net_id),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    }


STREAMING_NETWORK_WIDGETS = [
    _net_widget(name, net_id, icon_file)
    for (name, net_id, icon_file) in _NETWORKS
]


HOME_WIDGETS = [
    {
        'label': 'כלים וחיבורים',
        'icon': 'special://home/media/povil_icons/Connect_Services.png',
        'path': 'plugin://plugin.program.kodipovilwizard/?mode=install&action=af3_tools',
        'target': 'programs',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    },
    {
        'label': 'סרטים חדשים',
        'icon': 'special://home/media/povil_icons/Movies_Popular.png',
        'path': _pov('tmdb_movies_latest_releases', 'build_movie_list', '32461', 'dvd.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        'label': 'סדרות פופולריות',
        'icon': 'special://home/media/povil_icons/Shows_Popular.png',
        'path': _pov('trakt_tv_trending', 'build_tvshow_list', '32458', 'trending.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        'label': 'פרקים להמשך צפייה',
        'icon': 'special://home/media/povil_icons/Episodes_In_Progress.png',
        'path': _pov('', 'build_next_episode', '32483', 'next_episodes.png'),
        'target': 'videos',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    },
    {
        'label': 'סרטים להמשך צפייה',
        'icon': 'special://home/media/povil_icons/Movies_In_Progress.png',
        'path': _pov('in_progress_movies', 'build_movie_list', '32476', 'player.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # POV-LOCAL favorites: reads watched.db -> favorites (the store
        # the in-app "add to favorites" context menu writes to). This is
        # what populates immediately when the user adds a movie, with no
        # dependency on the online TMDB.org account list.
        'label': 'הסרטים שלי',
        'icon': 'special://home/media/povil_icons/My_Movies_TMDB.png',
        'path': _pov('favorites_movies', 'build_movie_list', 'Movie%20Favorites',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # TMDB.org account favorites (the online list, synced across
        # devices). Kept alongside the local one so the user has both.
        'label': 'הסרטים שלי (TMDB)',
        'icon': 'special://home/media/povil_icons/My_Movies_TMDB.png',
        'path': _pov('tmdb_my_movies', 'build_movie_list', 'Movie%20Favorites%20(TMDB)',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # Trakt collection -- movies. Grouped with the other movie tiles:
        # right after 'הסרטים שלי (TMDB)' and above the shows.
        'label': 'הסרטים שלי (Trakt)',
        'icon': 'special://home/media/povil_icons/My_Movies.png',
        'path': _pov('trakt_my_movies', 'build_movie_list', 'Movies',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftrakt.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # Build personal list: merge Watchlist + Collection, including Recently Added.
        'label': 'הסרטים שלי (MDBList)',
        'icon': 'special://home/media/povil_icons/My_Movies_MDBList.png',
        'path': _pov('mdblist_my_movies', 'build_movie_list', 'MDBList%20Watchlist',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2fmdblist.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # POV-LOCAL show favorites (watched.db -> favorites).
        'label': 'הסדרות שלי',
        'icon': 'special://home/media/povil_icons/My_Shows_TMDB.png',
        'path': _pov('favorites_tvshows', 'build_tvshow_list', 'TV%20Show%20Favorites',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # TMDB.org account show favorites (online list).
        'label': 'הסדרות שלי (TMDB)',
        'icon': 'special://home/media/povil_icons/My_Shows_TMDB.png',
        'path': _pov('tmdb_my_tvshows', 'build_tvshow_list', 'TV%20Show%20Favorites%20(TMDB)',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # Trakt collection -- shows. Grouped after 'הסדרות שלי (TMDB)'.
        'label': 'הסדרות שלי (Trakt)',
        'icon': 'special://home/media/povil_icons/My_Shows.png',
        'path': _pov('trakt_my_tvshows', 'build_tvshow_list', 'TV%20Shows',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftrakt.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        # Same combined personal-list route as the movie row above.
        'label': 'הסדרות שלי (MDBList)',
        'icon': 'special://home/media/povil_icons/My_Shows_MDBList.png',
        'path': _pov('mdblist_my_tvshows', 'build_tvshow_list', 'MDBList%20Watchlist',
                     'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2fmdblist.png'),
        'target': 'videos',
        'widget_style': 'Poster',
        'widget_limit': '7',
    },
    {
        'label': 'סרטים לפי ז׳אנר',
        'icon': 'special://home/media/povil_icons/Movies_Genres.png',
        'path': _shortcut_folder('FENtastic - סרטים - זאנרים',
                                 'special://home/media/povil_icons/Movies_Genres.png'),
        'target': 'videos',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    },
    {
        'label': 'סדרות לפי ז׳אנר',
        'icon': 'special://home/media/povil_icons/Shows_Genres.png',
        'path': _shortcut_folder('FENtastic - סדרות - זאנרים',
                                 'special://home/media/povil_icons/Shows_Genres.png'),
        'target': 'videos',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    },
] + STREAMING_NETWORK_WIDGETS + [
    {
        # עידן פלוס -- a CONTENT widget must point at a browsable plugin
        # directory, not a RunAddon() command (that gave "No Results").
        # plugin://plugin.video.idanplus/ lists idanplus's own category
        # menu, so the row shows its categories and clicking browses in.
        'label': 'עידן פלוס',
        'icon': 'special://home/media/povil_icons/idan_plus.png',
        'path': 'plugin://plugin.video.idanplus/',
        'target': 'videos',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    },
]


def _category_widget(label, folder_name, icon):
    """A cheap home row whose items are navigation choices, not catalog
    results.  POV reads the already-local navigator row and returns in a few
    milliseconds; the selected catalogue is fetched only when the user opens
    it.  This is the useful middle ground for 32-bit devices: the capability
    remains on the AF3 home, without starting one Python/TMDb/Trakt job per
    provider during Kodi startup."""
    return {
        'label': label,
        'icon': icon,
        'path': _shortcut_folder(folder_name, icon),
        'target': 'videos',
        'widget_style': 'Landscape',
        'widget_limit': '7',
    }


_PERSONAL_MOVIES_WIDGET = _category_widget(
    'האזור האישי – סרטים',
    'FENtastic - סרטים - איזור אישי',
    'special://home/media/build_icons/Twilight/Movies/My_Movies.png')
_PERSONAL_SHOWS_WIDGET = _category_widget(
    'האזור האישי – סדרות',
    'FENtastic - סדרות - איזור אישי',
    'special://home/media/build_icons/Twilight/Shows/My_Shows.png')
_SERIES_NETWORKS_WIDGET = _category_widget(
    'סדרות לפי שירות',
    'סדרות - לפי רשתות',
    'special://home/media/build_icons/Twilight/Shows/Networks/Shows_Netflix.png')

# Two pre-merge AF3 defaults used POV's old tmdb_favorites action and were
# never part of our later baseline. They are nevertheless build rows (their
# exact paths came from the old canonical), and keeping them would silently
# leave two provider requests in the supposedly compact profile.
_LEGACY_DIRECT_TMDB_WIDGET_PATHS = (
    _pov('tmdb_favorites', 'build_movie_list', 'Movie%20Favorites',
         'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
    _pov('tmdb_favorites', 'build_tvshow_list', 'TV%20Show%20Favorites',
         'special%3a%2f%2fhome%2faddons%2fplugin.video.pov%2fresources%2fskins%2fDefault%2fmedia%2ftmdb.png'),
)


def _home_widgets_for_runtime(is_32bit=None):
    """Return AF3's home plan and the build-owned rows it retires.

    AF3 places all home widgets on one window, so a 32-bit device used to
    launch every personal provider and all nine streaming networks together.
    Keep the four immediately useful live rows (the latest-movie spotlight is
    already a fifth live source) and turn the remaining groups into local
    navigation rows.  64-bit keeps the full rich layout.

    The second return value is deliberate: the generic three-way merge is
    add-only, because an ordinary removed row might be a user customization.
    Here we know exactly which old rows are ours and must be retired once on a
    32-bit profile; user-added rows remain untouched.
    """
    if is_32bit is None:
        is_32bit = sys.maxsize <= 2 ** 32
    if not is_32bit:
        return list(HOME_WIDGETS), ()

    keep_labels = (
        'סדרות פופולריות',
        'פרקים להמשך צפייה',
        'סרטים להמשך צפייה',
        'סרטים לפי ז׳אנר',
        'סדרות לפי ז׳אנר',
        'עידן פלוס',
    )
    by_label = {row.get('label'): row for row in HOME_WIDGETS}
    compact = [by_label[label] for label in keep_labels]
    # Put personal choices and services beside the discovery rows.  Each one
    # is a local 0-network directory whose entries open the real list on click.
    compact[3:3] = [
        _PERSONAL_MOVIES_WIDGET,
        _PERSONAL_SHOWS_WIDGET,
        _SERIES_NETWORKS_WIDGET,
    ]
    compact_keys = {_item_key(row) for row in compact}
    retired = tuple(
        _item_key(row) for row in HOME_WIDGETS
        if _item_key(row) not in compact_keys)
    return compact, retired


HOME_SUBMENU = [
    {
        'label': 'הערב שלי',
        'icon': ('special://home/addons/service.subtitles.kodipovilai/'
                 'resources/media/tonight.png'),
        'path': 'RunScript(service.subtitles.kodipovilai,action=tonight)',
        'target': '',
    },
    {
        'label': 'POV',
        'icon': 'special://home/media/povil_icons/Logo_POV_IL.png',
        'path': 'RunAddon("plugin.video.pov")',
        'target': '',
    },
    {
        'label': 'חיבור שירותים',
        'icon': 'special://home/media/povil_icons/Connect_Services.png',
        'path': 'RunPlugin("plugin://plugin.video.pov/?mode=myservices")',
        'target': '',
    },
    {
        'label': 'הגדרת התראות מנוי',
        'icon': 'special://home/media/povil_icons/Connect_Services.png',
        'path': 'RunScript(service.subtitles.kodipovilai,action=debrid_notice_settings)',
        'target': '',
    },
    # The two Umbrella-era entries. AF3 does not use Kodi's favourites for its
    # home, so the favourites tiles that carry these on the other three skins
    # never appear here -- these are AF3's copy of the same two buttons, which
    # is what keeps all four skins at the same place. Both are dropped from the
    # canonical unless Umbrella is actually installed (see _UMBRELLA_MENU_PATHS
    # and the filter in ensure_patched), so nobody gets a dead row.
    {
        'label': 'מנוע החיפוש - POV / Umbrella',
        'icon': ('special://home/addons/plugin.video.pov/resources/skins/'
                 'Default/media/search.png'),
        'path': 'RunScript(service.subtitles.kodipovilai,action=search_provider)',
        'target': '',
    },
    {
        'label': 'Umbrella',
        'icon': 'special://home/addons/plugin.video.umbrella/icon.png',
        'path': 'RunAddon("plugin.video.umbrella")',
        'target': '',
    },
    {
        'label': 'תרגום AI',
        'icon': 'special://home/addons/service.subtitles.kodipovilai/icon.png',
        'path': 'Addon.OpenSettings(service.subtitles.kodipovilai)',
        'target': '',
    },
    {
        'label': 'החלף סקין',
        'icon': 'special://home/media/povil_icons/switch_skin_pov_il.png',
        'path': 'RunPlugin("plugin://plugin.program.kodipovilwizard/?mode=install&action=build_switch_skin")',
        'target': '',
    },
]


# "שליחת לוג" ran POV's "Changelog & Log Utils" menu (mode=navigator.log_utils), and POV 6.11.03 has no such
# menu: the row opened nothing. It runs the Wizard's own uploader now (the log's address and a QR); a device's old
# row is the same row (_item_key), so the merge gives it the new command where it stands.
SEND_LOG_PATH = 'RunPlugin("plugin://plugin.program.kodipovilwizard/?mode=uploadlog")'
_DEAD_SEND_LOG = 'mode=navigator.log_utils'


POWER_MENU = [
    {
        'label': 'POV',
        'icon': 'special://home/media/povil_icons/Logo_POV_IL.png',
        'path': 'RunAddon("plugin.video.pov")',
        'target': '',
    },
    {
        'label': 'חיבור שירותים',
        'icon': 'special://home/media/povil_icons/Connect_Services.png',
        'path': 'RunPlugin("plugin://plugin.video.pov/?mode=myservices")',
        'target': '',
    },
    {
        'label': 'הגדרת התראות מנוי',
        'icon': 'special://home/media/povil_icons/Connect_Services.png',
        'path': 'RunScript(service.subtitles.kodipovilai,action=debrid_notice_settings)',
        'target': '',
    },
    # The two Umbrella-era entries. AF3 does not use Kodi's favourites for its
    # home, so the favourites tiles that carry these on the other three skins
    # never appear here -- these are AF3's copy of the same two buttons, which
    # is what keeps all four skins at the same place. Both are dropped from the
    # canonical unless Umbrella is actually installed (see _UMBRELLA_MENU_PATHS
    # and the filter in ensure_patched), so nobody gets a dead row.
    {
        'label': 'מנוע החיפוש - POV / Umbrella',
        'icon': ('special://home/addons/plugin.video.pov/resources/skins/'
                 'Default/media/search.png'),
        'path': 'RunScript(service.subtitles.kodipovilai,action=search_provider)',
        'target': '',
    },
    {
        'label': 'Umbrella',
        'icon': 'special://home/addons/plugin.video.umbrella/icon.png',
        'path': 'RunAddon("plugin.video.umbrella")',
        'target': '',
    },
    {
        'label': 'תרגום AI',
        'icon': 'special://home/addons/service.subtitles.kodipovilai/icon.png',
        'path': 'Addon.OpenSettings(service.subtitles.kodipovilai)',
        'target': '',
    },
    {
        'label': 'שליחת לוג',
        'icon': 'special://home/media/povil_icons/twilight_send_log.png',
        'path': SEND_LOG_PATH,
        'target': '',
    },
    {
        'label': 'החלף סקין',
        'icon': 'special://home/media/povil_icons/switch_skin_pov_il.png',
        'path': 'RunPlugin("plugin://plugin.program.kodipovilwizard/?mode=install&action=build_switch_skin")',
        'target': '',
    },
    {
        'label': 'עדכון מהיר',
        'icon': 'special://home/media/povil_icons/fast_update_pov_il.png',
        'path': 'PlayMedia("plugin://plugin.program.kodipovilwizard/?mode=install&action=quick_update&name=Kodi+POV+IL+-+FENtastic&auto_quick_update=false")',
        'target': '',
    },
    {
        'label': 'הגדרות',
        'icon': 'special://skin/extras/icons/settings.png',
        'path': 'ActivateWindow(settings)',
        'target': '',
    },
    {
        'label': 'טעינת סקין מחדש',
        'icon': 'special://skin/extras/icons/arrows-rotate.png',
        'path': 'ReloadSkin()',
        'target': '',
    },
    {
        'label': 'יציאה',
        'icon': 'special://skin/extras/icons/power.png',
        'path': 'Quit()',
        'target': '',
    },
]


# Search rows -> POV. The `path` tokens (DefaultSearch-POVMovies/POVTv)
# are resolved by search_path.xml, into which af3_search_pov_patcher
# injects matching rules (POV search path + single-encoded query). This
# replaces AF3's default Movies/TVShows(library) + TMDb rows so typed
# search returns POV results in Hebrew that play through POV scrapers.
# Search rows -> POV. NOTE the explicit 'guid' on each item: AF3's
# script.skinvariables generator assigns a RANDOM guid to any node item
# that lacks one (node.py assign_guid -> f'guid-{random:08x}'), and it
# generates the selector buttons (container 601) and the result rows from
# SEPARATE template passes. Because we rewrite this node on every boot, the
# selector and the rows ended up with DIFFERENT random guids -- and each
# row's visibility is gated on
#   String.IsEqual(Container(601).ListItem.Property(guid), <row guid>)
# so the focused selector button's guid never matched the row's guid and
# the result tiles stayed permanently invisible (blank), while Discover --
# hardcoded with the literal guid 'discover' on both sides -- worked. We
# pin a STABLE explicit guid per item (assign_guid keeps item.get('guid')),
# so the selector button and its row always share the same guid and the
# rows render. The guids just need to be unique + stable; these are.
SEARCH_WIDGETS = [
    {
        'guid': 'pov-search-movies',
        'label': 'סרטים',
        'icon': 'special://home/media/povil_icons/Movies_Popular.png',
        'path': 'DefaultSearch-POVMovies',
        'target': 'videos',
        'widget_style': 'Poster',
    },
    {
        'guid': 'pov-search-tv',
        'label': 'סדרות',
        'icon': 'special://home/media/povil_icons/Shows_Popular.png',
        'path': 'DefaultSearch-POVTv',
        'target': 'videos',
        'widget_style': 'Poster',
    },
    {
        'guid': 'pov-search-people',
        'label': 'שחקן / במאי',
        'icon': 'special://home/media/povil_icons/Movies_Popular.png',
        'path': 'DefaultSearch-POVPeople',
        'target': 'videos',
        'widget_style': 'Poster',
    },
    {
        'guid': 'pov-search-collections',
        'label': 'קולקציות',
        'icon': 'special://home/media/povil_icons/Movies_Popular.png',
        'path': 'DefaultSearch-POVCollections',
        'target': 'videos',
        'widget_style': 'Poster',
    },
]


FILES = {
    'skinvariables-shortcut-homewidgets.json': HOME_WIDGETS,
    'skinvariables-shortcut-homesubmenu.json': HOME_SUBMENU,
    'skinvariables-shortcut-powermenu.json': POWER_MENU,
    'skinvariables-shortcut-searchwidgets.json': SEARCH_WIDGETS,
}

TOUCH_CLEANUP_FILES = (
    'DialogVideoInfo.xml',
    'DialogContextMenu.xml',
    'Custom_1172_Dialog_InfoOptions.xml',
    'Custom_1190_TMDbHelper.xml',
)

TOUCH_CLEANUP_BLOCK = '''    <!-- POV_AF3_TOUCH_CLEANUP_v1 -->
    <onunload>ClearProperty(InfoPanel.FullSwitch,Home)</onunload>
    <onunload>ClearProperty(SubGroup.IsVisible,Home)</onunload>
    <onunload>ClearProperty(TMDbHelper.ContextMenu,Home)</onunload>
    <onunload>ClearProperty(TMDbHelper.WidgetContainer,Home)</onunload>
    <onunload>ClearProperty(CurrentID)</onunload>
'''


def _translate(path):
    return xbmcvfs.translatePath(path) if xbmcvfs else path


def _exists(path):
    try:
        return xbmcvfs.exists(_translate(path)) if xbmcvfs else os.path.exists(path)
    except Exception:
        return False


def _mkdir(path):
    real = _translate(path)
    if not os.path.isdir(real):
        os.makedirs(real)


def _read(path):
    with open(_translate(path), 'r', encoding='utf-8') as fh:
        return fh.read()


def _write(path, content):
    real = _translate(path)
    parent = os.path.dirname(real)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(real, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(content)


def _copy(src, dst):
    real_src = _translate(src)
    real_dst = _translate(dst)
    parent = os.path.dirname(real_dst)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(real_src, 'rb') as fh:
        data = fh.read()
    with open(real_dst, 'wb') as fh:
        fh.write(data)


def _request_ce_skin_upgrade():
    # KODI-POV-IL - NO-OP under the modular architecture.
    #
    # AF3 used to be installed from four static "pack" zips that bundled a
    # specific skin version (6.3.2.9) and a specific script.module.jurialmunkey
    # (>= 0.2.35). This function force-reinstalled those packs whenever the
    # on-disk versions didn't match the bundled ones. AF3 is now installed
    # NATIVELY from repository.jurialmunkey: the skin and all its dependencies
    # are resolved at mutually-compatible upstream versions and keep updating
    # from their own repos via Kodi's normal addon updater. There is no bundled
    # version to pin to and nothing for the wizard to force, so this is a no-op.
    # (ensure_patched() already returns 'no_af3' earlier when the skin is truly
    # missing.) The manual re-install path -- action=install_af3_ce -> native
    # InstallAddon -- is still available if ever needed.
    return False


def _json(data):
    return json.dumps(data, ensure_ascii=False, indent=4) + '\n'


def _write_if_changed(filename, data):
    path = AF3_NODES + filename
    content = _json(data)
    try:
        if _exists(path) and _read(path) == content:
            return False
    except Exception:
        pass
    _write(path, content)
    return True


# Node files the user can reorder/remove/add to via AF3's own widget editor.
# For these we MERGE instead of overwrite, so user customizations survive
# updates while we can still deliver new/changed tiles. ALL of the user-
# curatable shortcut/widget lists are merged -- a user who deletes items in the
# submenu (or search/power menu) must keep that deletion across restarts and
# updates, not have it overwritten back to our defaults every boot.
_MERGE_FILES = (
    'skinvariables-shortcut-homewidgets.json',
    'skinvariables-shortcut-homesubmenu.json',
    'skinvariables-shortcut-searchwidgets.json',
    'skinvariables-shortcut-powermenu.json',
)

# The two Umbrella-era rows, by the same 'path' key the merge uses as identity.
# Kept next to _MERGE_FILES because the filter that drops them and the merge
# that delivers them have to agree on what a row IS.
_UMBRELLA_MENU_PATHS = (
    'RunScript(service.subtitles.kodipovilai,action=search_provider)',
    'RunAddon("plugin.video.umbrella")',
)
_UMBRELLA_MENU_FILES = (
    'skinvariables-shortcut-homesubmenu.json',
    'skinvariables-shortcut-powermenu.json',
)


def _umbrella_installed():
    # Not xbmcaddon.Addon(): Kodi writes "EXCEPTION: Unknown addon id"
    # at ERROR level before it raises, so asking that way leaves a red
    # line in the log of every device that simply does not have it. See
    # addon_presence.
    try:
        from resources.lib import addon_presence
        return addon_presence.installed('plugin.video.umbrella')
    except Exception:
        return False


def _address(path):
    """What makes a row this row, without what may change while it stays the same one: how many titles it asks for (a
    delivery budget), and its picture. The build's pictures moved to another folder once, and whoever had had the rows
    before found eleven of them on the home a second time."""
    path = re.sub(r'(?<=[?&])(?:widget_limit=\d+|iconImage=[^&]*)(?:&|$)', '', path)
    return path.replace('?&', '?').rstrip('?&')


def _item_key(item):
    """Stable identity for a widget item across our updates and user edits.
    'path' is unique per tile and present whether or not the user edited
    the node (the skinvariables editor preserves it)."""
    try:
        path = item.get('path', '') or ''
        if path:
            if _DEAD_SEND_LOG in path:
                return SEND_LOG_PATH
            path = _address(path)
            # The build's two old Watchlist-only defaults are the same tiles,
            # now routed to the combined library. Match both baseline/current
            # so migration preserves positions and deliberate removals.
            for row in HOME_WIDGETS:
                canonical = _address(row.get('path', ''))
                for action in ('mdblist_my_movies', 'mdblist_my_tvshows'):
                    if ('action=' + action) not in canonical:
                        continue
                    legacy = canonical.replace('action=' + action,
                                               'action=mdblist_watchlist', 1)
                    if path == legacy:
                        return canonical
            return path
        return item.get('label', '')
    except Exception:
        return ''


_MISSING = object()


def _merge_item(user, base, ours):
    """A tile we still ship that the user also has. The user's own edits win
    field by field -- AF3's editor writes them into the tile itself: its
    "disable" switch ('disabled': 'True'), a new label, icon, style or number
    of items. Every field the user left as we last wrote it takes our current
    value. 'path' is the tile's identity, always ours (route upgrades)."""
    if not isinstance(user, dict):
        return ours
    merged = dict(ours)
    for field in set(user) | set(base):
        if field == 'path':
            continue
        mine = user.get(field, _MISSING)
        if mine == base.get(field, _MISSING):
            continue
        if mine is _MISSING:
            merged.pop(field, None)
        else:
            merged[field] = mine
    return merged


def _off(row):
    return str(row.get('disabled', '')).lower() == 'true'


def _untouched(row, ours):
    """Nothing in it is the viewer's, but perhaps that it is switched off."""
    return all(row.get(field) == ours.get(field) for field in set(row) | set(ours) if field not in ('disabled', 'guid'))


def _with_its_picture(row):
    """The skin opens these addresses itself, and in the Kodi 22 app the build's add-ons stand inside the app."""
    icon, home = row.get('icon') or '', 'special://home/addons/'
    inside = 'special://xbmc/addons/' + icon[len(home):]
    return dict(row, icon=inside) if icon.startswith(home) and _exists(inside) else row


def _merge_widget_nodes(filename, canonical, retired_keys=(),
                        forced_retired_keys=()):
    """3-way merge for a user-curated widget node, honoring the user's
    intent (keep removals + user-added tiles + their order) while still
    delivering our changes:
      * baseline = what WE last wrote (sidecar .<filename>.povbase).
      * current  = what's on disk now (may be user-edited).
      * canonical= what we ship now.
    Rules per tile keyed by path:
      - in current: keep the USER's copy BUT, if we still ship it, refresh
        the fields the user did not edit to ours (so e.g. limit/style
        updates propagate) while keeping the user's position and edits
        (_merge_item); tiles the user added (not ours) stay.
      - removed by user (in baseline, not in current): do NOT re-add.
      - explicitly retired build rows are removed only when they also occur in
        the previous build baseline. A user-added row with the same historical
        path after the migration therefore stays theirs.
      - forced retired keys are exact legacy build defaults from before a
        baseline existed; they are removed unconditionally.
      - brand-new (in canonical, not in baseline, not in current): append
        so everyone gets new tiles.
    On first run (no baseline) we seed canonical verbatim. Returns True if
    the on-disk node changed. Always (re)writes the baseline: canonical plus
    the tiles of the previous baseline we do not ship right now.
    """
    path = AF3_NODES + filename
    base_path = POV_BASELINE_DIR + filename
    try:
        _mkdir(POV_BASELINE_DIR)
    except Exception:
        pass

    def _load(p):
        try:
            if _exists(p):
                return json.loads(_read(p))
        except Exception:
            pass
        return None

    canon_content = _json(canonical)

    # First run for this device, or node missing -> seed verbatim.
    current = _load(path)
    if current is None or not isinstance(current, list):
        wrote = _write_if_changed(filename, canonical)
        _write(base_path, canon_content)
        return wrote

    baseline = _load(base_path)
    had_baseline = isinstance(baseline, list)
    if not had_baseline:
        # We've written this node before the merge feature existed (or the
        # baseline was lost). Treat the CURRENT on-disk state as the
        # baseline so we never resurrect what the user already removed;
        # only genuinely NEW canonical tiles get added below.
        baseline = current

    canon_by_key = {}
    canon_order = []
    for it in canonical:
        k = _item_key(it)
        if k and k not in canon_by_key:
            canon_by_key[k] = it
            canon_order.append(k)
    base_by_key = {}
    for it in baseline:
        if isinstance(it, dict):
            base_by_key.setdefault(_item_key(it), it)
    base_keys = {_item_key(it) for it in baseline}
    cur_keys = {_item_key(it) for it in current}
    retired_keys = set(retired_keys or ())
    forced_retired_keys = set(forced_retired_keys or ())

    merged, places = [], {}
    # 1) walk the user's current node in order: keep user-added tiles as-is;
    #    for tiles we still ship, refresh fields to ours (keep position).
    #    One that stands there twice is there once from now on, and shown if
    #    either was; a second one that the user changed is the user's own.
    for it in current:
        k = _item_key(it)
        if (k in forced_retired_keys
                or (k in retired_keys and k in base_keys)):
            continue
        if k in canon_by_key:
            # No baseline entry to tell the user's edits from our old values
            # (a row hidden at the last start, a lost baseline): the fields we
            # ship count as ours, the ones only the user's tile has (disabled,
            # guid, widgets of its own) as theirs.
            if had_baseline and k in base_by_key:
                base = base_by_key[k]
            elif isinstance(it, dict):
                base = {f: v for f, v in it.items() if f in canon_by_key[k]}
            else:
                base = {}
            row = _merge_item(it, base, canon_by_key[k])
            if k in places and _untouched(row, canon_by_key[k]):
                if _off(merged[places[k]]) and not _off(row):
                    merged[places[k]] = row
                continue
            places.setdefault(k, len(merged))
            merged.append(row)
        else:
            merged.append(it)  # user-added (or a tile we dropped) -> keep
    # 2) append brand-new canonical tiles: ours, never seen by this device
    #    (not in baseline) and not already present.
    for k in canon_order:
        if k not in base_keys and k not in cur_keys:
            merged.append(canon_by_key[k])

    merged_content = _json(merged)
    # Compare data, not text: AF3's editor writes the file in its own
    # format, and an unchanged node must not cost an AF3 rebuild.
    changed = merged != current
    if changed:
        _write(path, merged_content)
    # Always refresh the baseline to the current canonical so the next
    # update's "brand-new" detection is correct -- and keep the tiles we
    # shipped before but not now (a service disconnected, Umbrella removed):
    # when they come back they are not brand-new, so a tile the user removed
    # meanwhile stays removed. Retired tiles are forgotten on purpose.
    remembered = []
    if had_baseline:
        dropped = set(canon_by_key) | retired_keys | forced_retired_keys
        for it in baseline:
            k = _item_key(it)
            if k and k not in dropped:
                dropped.add(k)
                remembered.append(it)
    _write(base_path, _json(list(canonical) + remembered) if remembered else canon_content)
    return changed


def _patch_font_xml():
    changed = False
    if os.path.isfile(BUNDLED_NOTO_FONT):
        try:
            if (not _exists(AF3_NOTO_FONT)
                    or os.path.getsize(_translate(AF3_NOTO_FONT))
                    != os.path.getsize(BUNDLED_NOTO_FONT)):
                _copy(BUNDLED_NOTO_FONT, AF3_NOTO_FONT)
                changed = True
        except Exception:
            pass
    try:
        if _exists(AF3_FONT_XML) and _read(AF3_FONT_XML) == FONT_XML:
            return changed
    except Exception:
        pass
    _write(AF3_FONT_XML, FONT_XML)
    return True


def _patch_hebrew_language():
    current = ''
    if _exists(AF3_HEBREW_PO):
        try:
            current = _read(AF3_HEBREW_PO)
        except Exception:
            current = ''
    if current == HEBREW_STRINGS_PO:
        return False
    try:
        _write(AF3_HEBREW_PO, HEBREW_STRINGS_PO)
        return True
    except Exception:
        return False


def _patch_touch_cleanup_xml():
    changed = False
    for filename in TOUCH_CLEANUP_FILES:
        path = AF3_XML_DIR + filename
        if not _exists(path):
            continue
        try:
            text = _read(path)
        except Exception:
            continue
        if 'POV_AF3_TOUCH_CLEANUP_v1' in text:
            continue
        if '<window' not in text:
            continue
        marker = text.find('>', text.find('<window'))
        if marker < 0:
            continue
        new_text = text[:marker + 1] + '\n' + TOUCH_CLEANUP_BLOCK + text[marker + 1:]
        try:
            _write(path, new_text)
            changed = True
        except Exception:
            pass
    return changed


def _patch_info_plot_autoscroll_xml():
    # v1 set time=26000 (a 26-second crawl -- far slower than other skins).
    # v2 speeds it up to match the others. Revert any prior version of OUR
    # autoscroll line, then (re)apply the current one, so existing installs that
    # already have the slow v1 get the faster value.
    if not _exists(AF3_INFO_XML):
        return False
    try:
        text = _read(AF3_INFO_XML)
    except Exception:
        return False
    if 'POV_AF3_PLOT_AUTOSCROLL_v2' in text:
        return False  # already at the faster value
    import re as _re
    # Strip any earlier version of our marker + autoscroll line.
    text = _re.sub(
        r'[ \t]*<!-- POV_AF3_PLOT_AUTOSCROLL_v\d+ -->\n'
        r'[ \t]*<autoscroll[^\n]*</autoscroll>\n', '', text)
    needle = (
        '                <height>$PARAM[height]</height>\n'
        '                <left>40</left>\n'
        '                <font>font_main_plot</font>\n'
        '                <nested />')
    repl = (
        '                <height>$PARAM[height]</height>\n'
        '                <left>40</left>\n'
        '                <font>font_main_plot</font>\n'
        '                <!-- POV_AF3_PLOT_AUTOSCROLL_v2 -->\n'
        '                <autoscroll delay="2000" time="8000" repeat="5000">true</autoscroll>\n'
        '                <nested />')
    if needle not in text:
        return False
    try:
        _write(AF3_INFO_XML, text.replace(needle, repl, 1))
        return True
    except Exception:
        return False


def _enable_touch_input():
    # AF3's home was built for a remote: the main menu is an off-screen list
    # driven by an invisible focus-holder button, so taps on the visible menu
    # items do nothing. Enabling Kodi's mouse/pointer support is the safe first
    # step for phones - it makes the *real* controls (widget rows, spotlight,
    # the submenu buttons once visible) respond to taps and lets lists be
    # drag-scrolled. It has no effect on remote/TV navigation.
    if xbmc is None:
        return False
    settings = (
        ('input.enablemouse', True),
        # Show the pointer so users can see where their tap lands.
        ('input.enablepointer', True),
    )
    changed = False
    for setting_id, value in settings:
        payload = json.dumps({
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'Settings.SetSettingValue',
            'params': {'setting': setting_id, 'value': value},
        })
        try:
            xbmc.executeJSONRPC(payload)
            changed = True
        except Exception:
            pass
    return changed


_RUNTIME_COMMANDS = [
    'Skin.SetBool(Textboxes.DisableFakeBox)',
    # NOTE: the Spotlight.* strings AND the Home.Shortcut.Path are NOT seeded
    # here every boot anymore -- they're user-customisable (path/target/
    # label/limit), and re-setting them on every startup reverted the user's
    # change (arctic.fuse 3: edited menu-hub path reverted after restart).
    # They're now seeded once via _seed_af3_spotlight_once().
    # SAME treatment for the HomeSwitcher layout (Vertical/Mode) and the
    # CustomRating rows: they're user-facing skin choices, and forcing them
    # on every rebuild reset a customised AF3 home layout after each
    # quickfix (PATCH_VERSION bump -> rebuild -> layout back to Standard).
    # They're now seeded once via _seed_af3_layout_once(). Only the infra
    # settings the build NEEDS to function stay forced here.
    'Skin.Reset(TMDbHelper.DisableRatings)',
    'Skin.SetBool(TMDbHelper.EnableData)',
    'Skin.SetBool(TMDbHelper.Service)',
    'Skin.SetBool(TMDbHelper.DirectCallAuto)',
    'Skin.SetBool(TMDbHelper.UseLocalWidgetContainer)',
    # Widgets keep their fast per-row limit, but enabling "Show More"
    # makes AF3 append a "More..." tile at the end of every limited
    # widget (browse="auto" via Defs_BrowseLimitedLists). Selecting it
    # opens the FULL list of that widget's POV path (e.g. all 70 Trakt
    # collection shows) -- the quick "view all" the build was missing.
    'Skin.SetBool(Widgets.EnableShowMore)',
    'ClearProperty(InfoPanel.FullSwitch,Home)',
    'ClearProperty(SubGroup.IsVisible,Home)',
    # NOTE: the Discover grid is repointed to POV by patching
    # Custom_1105_Search.xml's onload directly (af3_discover_pov_
    # patcher) -- a deterministic file edit, not a Home-property seed.
    # The earlier SetProperty seed here was unreliable: it sat behind
    # the _is_af3_active() gate and raced the window's own onload.
]


def _set_af3_runtime_defaults():
    if xbmc is None:
        return
    for command in _RUNTIME_COMMANDS:
        try:
            xbmc.executebuiltin(command)
        except Exception:
            pass


_HOME_MARKER = AF3_NODES + '.pov_home_version'
_LAYOUT_MARKER = AF3_NODES + '.pov_layout_seeded'
_LAYOUT_COMMANDS = [
    'Skin.SetString(CustomRating.Movies.Item01,TMDb)',
    'Skin.SetString(CustomRating.Movies.Item02,IMDb)',
    'Skin.SetString(CustomRating.Movies.Item03,RottenTomatoesUser)',
    'Skin.SetString(CustomRating.TVShows.Item01,TMDb)',
    'Skin.SetString(CustomRating.TVShows.Item02,IMDb)',
    'Skin.SetString(CustomRating.TVShows.Item03,Trakt)',
    'Skin.Reset(HomeSwitcher.Vertical)',
    'Skin.SetString(HomeSwitcher.Home.Mode,Standard)',
    'Skin.SetString(HomeSwitcher.1101.Mode,Standard)',
    'Skin.SetString(HomeSwitcher.1102.Mode,Standard)',
]


# Arctic Fuse 3 declares FIVE submenu slots in its generator data --
# homesubmenu, 1101submenu, 1102submenu, 1103submenu, 1104submenu -- but ships
# a stock node file for the first one only. Includes_Home.xml builds the
# include name from the slot at parse time, so reaching a slot whose node was
# never written leaves <include>skinvariables-1102submenu-staticitems</include>
# unresolved. Kodi leaves the unresolved element in the tree rather than
# dropping it, the directory provider then reads the literal string "include"
# as a path, and a user hit exactly that: the submenu dialog opened for the
# first time and Kodi was gone eight milliseconds later.
#
# NOT OUR BUG -- the slots, the generator data and the missing files are all
# stock AF3, and nothing here creates or deletes any of them (established by
# running this module end-to-end against a fake filesystem). But it is our
# users' crash, and a file we can write costs nothing.
#
# THE NODES ARE EMPTY ON PURPOSE. Seeding real entries would put menu items in
# a submenu the user never populated. An empty list resolves the include and
# leaves the slot looking exactly as empty as the user left it. Writing one
# does not make a slot visible either: AF3 gates that on HomeSwitcher.<id>.Toggle,
# which only its own settings screen sets and which this build never touches.
AF3_EMPTY_SUBMENUS = ('1101submenu', '1102submenu', '1103submenu',
                      '1104submenu')


def _seed_af3_empty_submenus():
    """Write an empty node for each AF3 submenu slot that has none.

    Never overwrites: a slot the user has populated through AF3's own Edit Menu
    has a node already, and that is theirs. Returns the number written.
    """
    if xbmcvfs is None:
        return 0
    written = 0
    for slot in AF3_EMPTY_SUBMENUS:
        target = AF3_NODES + 'skinvariables-shortcut-' + slot + '.json'
        try:
            if _exists(target):
                continue
            _mkdir(AF3_NODES)
            _write(target, _json([]))
            written += 1
        except Exception:
            # NO LOGGING HERE. This module has none -- it reports through the
            # status its caller logs -- and reaching for a _log() that does not
            # exist would raise NameError inside this except and take the whole
            # seeding pass down silently. That has happened here before.
            continue
    return written


def _seed_af3_layout_once():
    """Seed the home-layout / rating-row defaults ONCE, then never touch them
    again, so a user who changes the AF3 home layout (switcher mode, vertical
    menu) or the rating rows keeps that across restarts AND quickfix updates
    (every PATCH_VERSION bump used to force these back to Standard). Mirrors
    _seed_af3_spotlight_once: brand-new AF3 installs get the defaults; devices
    that were already seeded before just claim ownership without overwriting."""
    if xbmc is None:
        return
    try:
        if _exists(_LAYOUT_MARKER):
            return  # already decided once -> never re-seed (user owns it now)
        fresh = not _exists(AF3_NODES + '.pov_home_version')
        if fresh:
            for command in _LAYOUT_COMMANDS:
                try:
                    xbmc.executebuiltin(command)
                except Exception:
                    pass
        _write(_LAYOUT_MARKER, PATCH_VERSION + '\n')
    except Exception:
        pass


_SPOTLIGHT_MARKER = AF3_NODES + '.pov_spotlight_seeded'
_LEGACY_DEFAULT_SPOTLIGHT = (
    'plugin://plugin.video.pov/?action=tmdb_movies_latest_releases'
    '&iconImage=dvd.png&mode=build_movie_list&name=32461')
_DEFAULT_SPOTLIGHT = _LEGACY_DEFAULT_SPOTLIGHT + '&widget_limit=7'
_SPOTLIGHT_COMMANDS = [
    'Skin.SetString(HomeSwitcher.Home.Spotlight.Path,{0})'.format(
        _DEFAULT_SPOTLIGHT),
    'Skin.SetString(HomeSwitcher.Home.Spotlight.Target,videos)',
    'Skin.SetString(HomeSwitcher.Home.Spotlight.Label,סרטים חדשים)',
    'Skin.SetString(HomeSwitcher.Home.Spotlight.Limit,7)',
    # The main menu-hub shortcut path: seeded once here (was previously re-set
    # on every boot in _set_af3_runtime_defaults, which reverted a user's edit
    # of the hub path after each restart).
    'Skin.SetString(HomeSwitcher.Home.Shortcut.Path,ActivateWindow(1181))',
]


def _migrate_32bit_default_spotlight():
    """Budget only the exact build-owned legacy spotlight.

    The 32-bit compact home intentionally leaves latest movies to AF3's
    spotlight instead of loading the same catalogue twice. Existing users
    already own their spotlight setting, so never touch a custom value; only
    upgrade the byte-for-byte default that this build previously seeded.
    """
    if sys.maxsize > 2 ** 32 or xbmc is None or not _is_af3_active():
        return False
    try:
        current = xbmc.getInfoLabel(
            'Skin.String(HomeSwitcher.Home.Spotlight.Path)') or ''
        if current != _LEGACY_DEFAULT_SPOTLIGHT:
            return False
        xbmc.executebuiltin(
            'Skin.SetString(HomeSwitcher.Home.Spotlight.Path,{0})'.format(
                _DEFAULT_SPOTLIGHT))
        xbmc.executebuiltin(
            'Skin.SetString(HomeSwitcher.Home.Spotlight.Limit,7)')
        return True
    except Exception:
        return False


def _seed_af3_spotlight_once():
    """Seed the Spotlight defaults ONCE, then never touch them again, so a
    user who changes the spotlight (path, or sets it to None) keeps that across
    restarts/updates. Brand-new AF3 installs (no prior home-version marker) get
    the default spotlight; existing users keep whatever they currently have."""
    if xbmc is None:
        return
    try:
        if _exists(_SPOTLIGHT_MARKER):
            return  # already decided once -> never re-seed (user owns it now)
        # Only seed the default on a TRULY fresh AF3 setup. If AF3 was already
        # seeded before (home-version marker present), the user may have
        # customised the spotlight -> do NOT overwrite it; just claim ownership.
        fresh = not _exists(AF3_NODES + '.pov_home_version')
        if fresh:
            for command in _SPOTLIGHT_COMMANDS:
                try:
                    xbmc.executebuiltin(command)
                except Exception:
                    pass
        _write(_SPOTLIGHT_MARKER, PATCH_VERSION + '\n')
    except Exception:
        pass


def _is_af3_active():
    if xbmc is None:
        return False
    try:
        return (xbmc.getSkinDir() or '').lower() == AF3_SKIN_ID
    except Exception:
        return False


def _wait_for_quick_update_notice(max_seconds=180):
    # KODI-POV-IL - NO-OP. This used to defer the AF3 skinvariables rebuild while
    # the wizard's legacy "quick-update" changelog notification was on screen (so
    # ReloadSkin() wouldn't close it). That whole text-file notification system
    # has been removed with the modular migration, so there is nothing to wait
    # for -- the rebuild proceeds immediately.
    return False


def _rebuild_af3_shortcuts():
    """True when the rebuild actually ran. THE RETURN VALUE IS LOAD-BEARING:
    ensure_patched() must only write the version marker when it is True, or a
    rebuild that did not happen is recorded as done and never retried."""
    if xbmc is None:
        return False
    # Arctic Fuse 3's own route to the same fault FENtastic hit: this rebuilds
    # the shortcut templates and then reloads the skin, so POV's home tiles are
    # redrawn. Doing that while pov_reload has POV disabled leaves every one of
    # them raising "Unknown addon id". Waiting costs a delayed rebuild; not
    # waiting costs the home screen.
    #
    # The wait is computed inside the try and acted on OUTSIDE it. Putting the
    # `return` inside meant any exception in here -- including one from the
    # logging call this module does not actually have -- was swallowed by the
    # except and execution fell straight through to the rebuild. A guard that
    # fails open silently is worse than no guard, because it reads as covered.
    settled = True
    try:
        from resources.lib import pov_reload
        settled = pov_reload.wait_until_settled()
    except Exception:
        settled = True          # no pov_reload here means nothing to wait for
    if not settled:
        return False
    _set_af3_runtime_defaults()
    _seed_af3_spotlight_once()
    _migrate_32bit_default_spotlight()
    _seed_af3_layout_once()
    stamp = '{0}-{1}'.format(PATCH_VERSION, int(time.time()))
    xbmc.executebuiltin('Skin.SetString(Shortcuts.RebuildDateTime,{0})'.format(stamp))
    # Kodi writes what was just set half a second later. The builder below loads
    # the skin anew by itself when it is done, and a skin that is loaded while
    # its settings are being written loses all of them.
    xbmc.sleep(700)
    xbmc.executebuiltin('RunScript(script.skinvariables,action=buildtemplate,force=True,background=true)')
    xbmc.sleep(1200)
    xbmc.executebuiltin('ReloadSkin()')
    _mark_reloaded()
    xbmc.sleep(1800)
    xbmc.executebuiltin('SetFocus(310)')
    xbmc.executebuiltin('AlarmClock(POVAF3FocusSpotlight,SetFocus(310),00:02,silent)')
    return True


# POV's own progress (full screen or background bar) or its results list, and
# the play guard's mark (a time.time() stamp, live for a minute): what an
# autoplay gap between episodes shows (pov_play_guard.POV_WINDOWS/PROPERTY).
_POV_WINDOWS = ('Window.IsVisible(progress_media.xml) | Window.IsVisible(sources_results.xml)'
                ' | Window.IsActive(extendedprogressdialog)')
_PLAY_PROPERTY = 'povil.play.started'


def restore_hebrew_font():
    """Put back only the build's Hebrew font and strings.

    Kodi's update of AF3 replaces the whole skin folder: from then on every
    Hebrew letter is a box and AF3's labels are English until the full repair,
    which waits for the start-up pass and 30 quiet seconds -- about a minute
    on an Android box (field report, 23 Oct 2026). These files are what the
    viewer sees, they are small, and every writer writes the same bytes, so
    this runs at once and ensure_patched() still does the rest. True when a
    file changed; the caller reloads the skin (skin_reload_idle)."""
    if xbmcvfs is None or not _exists('special://home/addons/' + AF3_SKIN_ID + '/addon.xml'):
        return False
    try:
        changed = _patch_font_xml()
        return _patch_hebrew_language() or changed
    except Exception:
        return False


def skin_reload_idle():
    """Nothing playing, no play on its way and no dialog open: a skin reload
    now closes nothing. An autoplay gap between episodes shows POV's progress
    or carries the play guard's mark, so it never counts as idle. Nor do the
    two moments every other reload here waits out: Kodi with AF3 unloaded for
    an install (a reload then drops the profile to Estuary, 22 Oct 2026) and
    POV off for its reload cycle (every POV widget then stays empty for the
    session -- see pov_reload)."""
    if xbmc is None:
        return False
    try:
        if (xbmc.getCondVisibility('Player.HasMedia')
                or xbmc.getCondVisibility('System.HasVisibleModalDialog')
                or xbmc.getCondVisibility('System.HasActiveModalDialog')
                or xbmc.getCondVisibility(_POV_WINDOWS)
                or not xbmc.getCondVisibility('System.HasAddon(' + AF3_SKIN_ID + ')')):
            return False
        import xbmcgui
        started = float(xbmcgui.Window(10000).getProperty(_PLAY_PROPERTY) or 0)
        if 0 <= time.time() - started < 60.0:
            return False
    except Exception:
        return False
    try:
        from resources.lib import pov_reload
        return not pov_reload.is_cycling()
    except Exception:
        return True             # no pov_reload here means no POV cycle to wait out


# time.monotonic() (one clock for every interpreter in Kodi) of the last skin
# reload requested from here: the start-up font restore skips its own reload
# when the rebuild's came after the font went back.
RELOADED_PROPERTY = 'povil.af3_reloaded'


def _mark_reloaded():
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty(RELOADED_PROPERTY, repr(time.monotonic()))
    except Exception:
        pass


def reload_skin():
    """ReloadSkin as the rebuild does (focus back on the spotlight); callers
    wait for skin_reload_idle() first."""
    xbmc.executebuiltin('ReloadSkin()')
    _mark_reloaded()
    xbmc.sleep(1800)
    xbmc.executebuiltin('SetFocus(310)')


_SKIN_COMMAND = re.compile(r'Skin\.(SetBool|SetString|Reset)\(([^,)]+)(?:,(.*))?\)$', re.S)


def _tell_the_file(commands):
    """The same Skin.* commands for an Arctic Fuse 3 that is not on the screen: into its settings file, the way Kodi
    writes it. (Kodi reads the file when it loads the skin. While the skin is loaded Kodi holds them, and writes over it.)"""
    import tempfile
    import xml.etree.ElementTree as ET
    path = _translate('special://profile/addon_data/' + AF3_SKIN_ID + '/settings.xml')
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        root = ET.Element('settings')
    rows = {(row.get('id') or '').lower(): row for row in root.findall('setting')}
    for command in commands:
        said = _SKIN_COMMAND.match(command)
        if not said:
            continue
        what, name, value = said.groups()
        row = rows.get(name.lower())
        if what == 'Reset':
            if row is not None:
                row.text = 'false' if row.get('type') == 'bool' else ''
            continue
        if row is None:
            row = rows[name.lower()] = ET.SubElement(root, 'setting', id=name)
        row.set('type', 'bool' if what == 'SetBool' else 'string')
        row.text = 'true' if what == 'SetBool' else value
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    handle, beside = tempfile.mkstemp(prefix='.povil-', dir=folder)
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(ET.tostring(root, encoding='utf-8'))
        os.replace(beside, path)
    finally:
        if os.path.exists(beside):
            os.remove(beside)


def prepare_unseen():
    """Arctic Fuse 3 has been chosen and is not on the screen yet: its rows, its Hebrew and all else that this build
    changes in it, so that it is right in its first picture.

    It used to come first and be changed afterwards: seven loadings one after the other, and boxes in place of Hebrew
    letters in the first of them. The skin looks at its rows itself whenever its home opens (Home.xml,
    Action_BuildShortcuts_OnLoad) and builds them when the date in Shortcuts.RebuildDateTime is another one: a new date
    is all it needs. False: this is not the moment, or the skin is not here."""
    if xbmcvfs is None or _is_af3_active():
        return False
    status = ensure_patched()
    if status not in ('patched', 'already_patched'):
        return False
    for name in ('af3_dialog_subtitles_patcher', 'af3_osd_tap_close_patcher'):
        try:
            __import__('resources.lib.' + name, fromlist=[name]).ensure_patched()
        except Exception:
            pass                # (the next start of Kodi does it)
    _seed_af3_empty_submenus()
    if status == 'already_patched':
        return True
    fresh, commands = not _exists(_HOME_MARKER), list(_RUNTIME_COMMANDS)
    if fresh and not _exists(_LAYOUT_MARKER):
        commands += _LAYOUT_COMMANDS
    if fresh and not _exists(_SPOTLIGHT_MARKER):
        commands += _SPOTLIGHT_COMMANDS
    commands.append('Skin.SetString(Shortcuts.RebuildDateTime,{0}-{1})'.format(PATCH_VERSION, int(time.time())))
    _tell_the_file(commands)
    for marker in (_LAYOUT_MARKER, _SPOTLIGHT_MARKER, _HOME_MARKER):
        _write(marker, PATCH_VERSION + '\n')
    return True


def was_prepared():
    """Whether prepare_unseen() laid out this version's rows before the skin came."""
    try:
        return _read(_HOME_MARKER).strip() == PATCH_VERSION
    except (OSError, UnicodeDecodeError):
        return False


def _rows_built():
    """The file that the skin's own builder writes holds POV's rows and is not from before they were laid out."""
    folder = _translate(AF3_XML_DIR)
    since = os.path.getmtime(_translate(_HOME_MARKER)) - 10
    for name in os.listdir(folder):
        if name.startswith('script-skinvariables-generator-includes-') and name.endswith('.xml'):
            path = os.path.join(folder, name)
            if os.path.getmtime(path) >= since:
                with open(path, 'rb') as built:
                    if b'plugin.video.pov' in built.read():
                        return True
    return False


def rows_stand(longest=15):
    """After Arctic Fuse 3 came on the screen: it builds its rows two seconds after its home opens. Where nothing came
    of that (another version of it, a builder that was cut off) they are built the old, forced way."""
    monitor = xbmc.Monitor()
    for _ in range(longest * 2):
        try:
            if _rows_built():
                return True
        except OSError:
            pass
        if monitor.waitForAbort(0.5) or not _is_af3_active():
            return False
    return _rebuild_af3_shortcuts()


def ensure_patched():
    if xbmcvfs is None:
        return 'no_kodi'
    if not _exists('special://home/addons/' + AF3_SKIN_ID + '/addon.xml'):
        return 'no_af3'

    upgrade_requested = _request_ce_skin_upgrade()

    _enable_touch_input()

    _mkdir(AF3_NODES)
    changed = False
    umbrella_ok = _umbrella_installed()
    for filename, data in FILES.items():
        retired_keys = ()
        forced_retired_keys = ()
        if filename == 'skinvariables-shortcut-homewidgets.json':
            data, retired_keys = _home_widgets_for_runtime()
            if retired_keys:  # compact 32-bit plan
                forced_retired_keys = tuple(
                    _item_key({'path': path})
                    for path in _LEGACY_DIRECT_TMDB_WIDGET_PATHS)
        # The Umbrella + search-engine rows are opt-in the same way: without
        # Umbrella the search switch has nothing to switch to and the Umbrella
        # row opens an add-on that is not there, so both are dropped from the
        # canonical. Installing Umbrella later appends them on the next boot
        # (brand-new against the baseline); removing Umbrella leaves them,
        # because the 3-way merge is add-only and a row the user has since
        # curated is theirs.
        if not umbrella_ok and filename in _UMBRELLA_MENU_FILES:
            data = [w for w in data
                    if (w.get('path') or '') not in _UMBRELLA_MENU_PATHS]
        if filename == 'skinvariables-shortcut-homewidgets.json' and pov_visibility_mgr is not None:
            data = [w for w in data if pov_visibility_mgr.is_item_visible(w.get('path'))]
        data = [_with_its_picture(w) for w in data]
        if filename in _MERGE_FILES:
            changed = _merge_widget_nodes(
                filename, data, retired_keys=retired_keys,
                forced_retired_keys=forced_retired_keys) or changed
        else:
            changed = _write_if_changed(filename, data) or changed
    changed = _patch_font_xml() or changed
    changed = _patch_hebrew_language() or changed
    changed = _patch_touch_cleanup_xml() or changed
    changed = _patch_info_plot_autoscroll_xml() or changed
    # Inject POV search rules into search_path.xml BEFORE the rebuild, so
    # buildtemplate regenerates the search includes with our POV rows
    # resolving to real POV search paths. Must precede _rebuild_af3_
    # shortcuts (below). Best-effort; never blocks the rest.
    try:
        from resources.lib import af3_search_pov_patcher
        st = af3_search_pov_patcher.ensure_patched()
        if st == 'patched':
            changed = True
    except Exception:
        pass
    # Repoint the DISCOVER GRID (window 1105) from TMDbHelper to POV by
    # patching Custom_1105_Search.xml's onload + stripping the TMDbHelper
    # with_text_query suffix in Includes_Search.xml. Deterministic file
    # edit (no Home-property race). Also before the rebuild.
    try:
        from resources.lib import af3_discover_pov_patcher
        st2 = af3_discover_pov_patcher.ensure_patched()
        if isinstance(st2, str) and '=patched' in st2:
            changed = True
    except Exception:
        pass
    if _is_af3_active():
        _set_af3_runtime_defaults()
        _seed_af3_spotlight_once()
        _migrate_32bit_default_spotlight()
        _seed_af3_layout_once()
        # Every AF3 boot, not only the ones that rebuild: the crash this
        # prevents is reached by opening a submenu, which has nothing to do
        # with whether anything needed patching. It writes only files that are
        # missing, so on all boots after the first it does four existence
        # checks and stops.
        _seed_af3_empty_submenus()

    marker = AF3_NODES + '.pov_home_version'
    marker_changed = True
    try:
        marker_changed = (not _exists(marker)) or (_read(marker).strip() != PATCH_VERSION)
    except Exception:
        pass
    # NOTE: do NOT write the marker yet. Earlier code wrote it here and
    # set changed=True, but then only rebuilt when _is_af3_active() was
    # true at THIS instant. If AF3 wasn't reported active during the
    # boot-time run (skin still loading), the nodes were written but the
    # skin was never rebuilt -- and because the marker had already
    # advanced to the new PATCH_VERSION, every later boot returned
    # 'already_patched' and never rebuilt. So new tiles (networks,
    # idanplus) never surfaced. We now treat a marker bump as a reason to
    # rebuild, and only persist the marker AFTER a rebuild actually runs,
    # so a missed rebuild is retried on the next boot.
    want_rebuild = changed or marker_changed

    if want_rebuild and _is_af3_active():
        if _wait_for_quick_update_notice():
            return 'rebuild_deferred_quick_update_notice'
        # The marker is written ONLY when the rebuild really ran -- the same
        # rule the comment above states, and the one the pov_reload guard
        # inside _rebuild_af3_shortcuts broke by returning early with no way
        # for this caller to tell. Measured before this line: the rebuild was
        # skipped, the marker was written anyway, and the next boot returned
        # 'already_patched' -- so a DEFERRED rebuild became a DROPPED one,
        # permanently, while the log said 'patched_rebuilt'.
        if not _rebuild_af3_shortcuts():
            return 'rebuild_deferred_pov_cycling'
        try:
            _write(marker, PATCH_VERSION + '\n')
        except Exception:
            pass
        return 'patched_rebuilt'
    if upgrade_requested:
        return 'upgrade_requested'
    if want_rebuild:
        # Content/version changed but AF3 wasn't active to rebuild. Leave
        # the marker UNwritten so the next boot (or next AF3 activation)
        # retries the rebuild instead of being suppressed as up-to-date.
        return 'patched'
    return 'already_patched'
