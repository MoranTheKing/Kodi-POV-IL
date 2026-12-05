"""מה רואים הערב? -- three titles to choose from, drawn from POV's own lists.

The owner, Dec 2026 (an idea he approved): one button that proposes what to watch. The Onyx home has a chip for it on
the films' and the series' screens. It asks POV for the lists the home already shows (popular, trending, premieres --
through Kodi's JSON-RPC, so the titles come with their Hebrew names, pictures and plots, and through whatever the
build does to POV's lists: a child's profile sees only what it may), leaves out what was already watched, draws three
at random and shows them with their pictures. One more line draws again. A film is started as a press on its poster
starts it; a series opens on its seasons.

Nothing is fetched from anywhere but POV, and nothing is remembered.
"""
import json
import random

POV = 'plugin://plugin.video.pov/'
HEADING = 'מה רואים הערב?'
AGAIN = '[B]הגרילו שוב[/B]'
PICKS = 3
SECOND_LINE = 110               # letters of a title's plot under its picture
LISTS = {
    'movie': ('?mode=build_movie_list&action=tmdb_movies_popular', '?mode=build_movie_list&action=tmdb_movies_trending',
              '?mode=build_movie_list&action=tmdb_movies_premieres'),
    'tv': ('?mode=build_tvshow_list&action=trakt_tv_trending', '?mode=build_tvshow_list&action=tmdb_tv_popular'),
}
FIELDS = ['title', 'year', 'rating', 'plot', 'art', 'playcount', 'genre']


def _rpc(rpc, method, params):
    try:
        return json.loads(rpc(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}))).get('result') or {}
    except Exception:
        return {}


def titles(rpc, kind):
    """The titles of POV's lists for `kind`, each once, without the ones already watched or a "next page" line."""
    seen, found = set(), []
    for query in LISTS.get(kind, ()):
        result = _rpc(rpc, 'Files.GetDirectory', {'directory': POV + query, 'media': 'video', 'properties': FIELDS})
        for item in result.get('files') or []:
            path, name = item.get('file') or '', item.get('title') or item.get('label') or ''
            if not path or not name or 'new_page=' in path or name in seen or (item.get('playcount') or 0) > 0:
                continue
            seen.add(name)
            found.append(item)
    return found


def line(item):
    """(label, second line, picture) of a title in the list of three."""
    name = item.get('title') or item.get('label') or ''
    year = item.get('year') or 0
    rating = item.get('rating') or 0
    # (the rating in the build's gold: the skin's font has no star -- it showed an empty box, QA Kodi)
    label = '[B]%s[/B]' % name + (' (%d)' % year if year else '') + ('  ·  [COLOR FFD9B77E]%.1f[/COLOR]' % rating if rating else '')
    plot = ' '.join((item.get('plot') or '').split())
    genres = ' / '.join((item.get('genre') or [])[:3])
    # (four lines of the dialog's side panel: a longer plot ran over the picture and past the dialog's end, QA Kodi)
    if len(plot) > SECOND_LINE:
        plot = plot[:SECOND_LINE].rsplit(' ', 1)[0].rstrip(' ,.;:-') + '...'
    second = genres + ('  ·  ' if genres and plot else '') + plot
    art = item.get('art') or {}
    return label, second, art.get('poster') or art.get('thumb') or item.get('thumbnail') or ''


def open_action(item):
    """The built-in that opens a title: a folder (a series) in the Videos window, a film as POV starts it."""
    # (quoted, and a quote inside the address written as Kodi's own %22: a comma or a quote in an address would
    # cut the built-in short -- POV encodes its own, this holds for any address; review of 0.5.60)
    path = (item.get('file') or '').replace('"', '%22')
    if item.get('filetype') == 'directory':
        return 'ActivateWindow(Videos,"%s",return)' % path
    return 'RunPlugin("%s")' % path


def run(kind, dialog=None, rpc=None, builtin=None, make_item=None, rng=random, busy=None):
    """Draw and show; returns the title opened, or None."""
    if dialog is None or rpc is None or builtin is None or make_item is None:
        import xbmc
        import xbmcgui
        dialog = dialog or xbmcgui.Dialog()
        rpc = rpc or xbmc.executeJSONRPC
        builtin = builtin or xbmc.executebuiltin

        def _item(label, second, picture):
            entry = xbmcgui.ListItem(label, second)
            if picture:
                entry.setArt({'thumb': picture, 'icon': picture, 'poster': picture})
            return entry
        make_item = make_item or _item
    kind = kind if kind in LISTS else 'movie'
    if busy:
        busy(True)
    try:
        pool = titles(rpc, kind)
    finally:
        if busy:
            busy(False)
    if not pool:
        dialog.ok(HEADING, 'POV לא החזיר רשימות כרגע. נסו שוב בעוד רגע.')
        return None
    shown = []
    while True:
        # titles not shown yet first, so "again" brings new ones until the lists run out
        fresh = [item for item in pool if item not in shown] or pool
        picks = rng.sample(fresh, min(PICKS, len(fresh)))
        shown += picks
        lines = [make_item(*line(item)) for item in picks] + [make_item(AGAIN, 'שלוש הצעות אחרות', '')]
        choice = dialog.select(HEADING, lines, useDetails=True)
        if choice is None or choice < 0:
            return None
        if choice >= len(picks):
            continue
        builtin(open_action(picks[choice]))
        return picks[choice]


def _busy(on):
    try:
        import xbmc
        xbmc.executebuiltin('ActivateWindow(busydialognocancel)' if on else 'Dialog.Close(busydialognocancel)')
    except Exception:
        pass


def main(params):
    run((params or {}).get('kind') or 'movie', busy=_busy)
