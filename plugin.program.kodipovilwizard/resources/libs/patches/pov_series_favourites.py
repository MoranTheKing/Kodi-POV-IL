"""POV's favourites line inside a series: on a season, and on an episode of a season's list.

A viewer (Nov 2026): "in POV's search, when you find a series you cannot add it to POV's favourites". He had
found the series, opened it, and long-pressed a SEASON: that menu had POV's options, extras and the watched mark,
and no favourites line at all -- POV offers "ניהול מועדפים" on the series' own poster only. He found it in the end
("it works, but you have to add the whole series"), after asking.

POV's favourites are per series; there is no favourite season. So the line POV shows on the series is shown on
its seasons and episodes too, and does there exactly what it does on the series: POV's own favorites_choice for
the whole series, with POV's own question ("<the series>: להוסיף למועדפים של POV?") -- which says what is added.
A series with one season opens as its episodes (POV's "all episodes" setting), so the episodes get it as well.

The line follows POV's setting for it (context.favorites: 0 hides it on the series, and here), read once per
list. Called from POV's menus/seasons.py by the Wizard's patches; anything unexpected leaves the menu as POV
built it.
"""

FAVOURITES_LABEL = 32197        # POV's "Favorites Manager" ("ניהול מועדפים" in the build)


def _wanted(menu):
    """(show the line?, its label), worked out once per list and kept on POV's list object."""
    known = getattr(menu, '_povil_series_fav', None)
    if known is None:
        from modules import kodi_utils, settings
        try:
            shown = bool(int(settings.context_menu_sort().get('favorites', 5)))
        except (TypeError, ValueError):
            shown = True
        known = (shown, kodi_utils.local_string(FAVOURITES_LABEL))
        try:
            menu._povil_series_fav = known
        except AttributeError:
            pass
    return known


def append(menu, cm_append, show, build_url, run_plugin):
    """Add the series' favourites line to the menu POV is building for one of its seasons or episodes."""
    tmdb_id, title = getattr(show, 'tmdb_id', None), getattr(show, 'title', None)
    if not tmdb_id or not title:
        return False
    shown, label = _wanted(menu)
    if not shown or not label:
        return False
    cm_append((label, run_plugin % build_url({'mode': 'favorites_choice', 'mediatype': 'tvshow',
                                              'tmdb_id': tmdb_id, 'title': title})))
    return True
