"""The wall of places: where every place of the build stands on it. It follows the viewer's own menu: the order, what was
taken off it, and buttons of their own. A place is told as a row and a column, which every.py turns into a move."""
BAR = ('movies', 'tv', 'continue', 'israeli', 'live', 'kids', 'favourites', 'search', 'settings')
MINE = ('own1', 'own2')
FIRST = 5301            # the button of the first cell


def seats(n):
    """n places in rows of three, from right to left. A row that is not full stands in the middle, and so do two rows, or one.
    With more than nine (the viewer added buttons of their own) all of them are a little smaller, in rows of four."""
    if n > 9:
        return [r + c for r, m in zip('678', (4, 4, n - 8)) for c in ('', 'l', 'gh', 'jlk', 'fghi')[m]]
    rows = [min(3, n - k) for k in range(0, n, 3)]
    lines = ('', '2', '45', '123')[len(rows)]
    return [lines[r] + c for r, m in enumerate(rows) for c in ('', 'c', 'bd', 'ace')[m]]


def menu(text, true):
    """The places that are on the menu, in its order. text, true: what Kodi says of a label and of a condition."""
    got = BAR
    if true('Skin.HasSetting(POVILBarOrdered)'):
        got = [text('Skin.String(POVILBar_%d)' % p) for p in range(len(BAR + MINE))]
    out = []
    for t in got:
        if t in out or t not in BAR + MINE:
            continue
        if t in MINE and not any(text('Skin.String(POVILTabOwn_%s_%s)' % (t[3:], k)) for k in ('path', 'cmd')):
            continue
        if t in ('movies', 'settings') or not true('Skin.HasSetting(POVILHideTab_%s)' % t):
            out.append(t)
    return out


def told(names):
    """What the skin reads: the seat and the button of every place, and which cells there are."""
    at = seats(len(names))
    out = {'inf.lines': str((len(names) + 2) // 3 if len(names) < 10 else 3), 'inf.many': '1' if len(names) > 9 else ''}
    for t in BAR + MINE:
        k = names.index(t) if t in names else -1
        out['inf.at.' + t] = at[k] if k >= 0 else ''
        out['inf.key.' + t] = str(FIRST + k) if k >= 0 else ''
    for k in range(len(BAR + MINE)):
        out['inf.cell.%d' % k] = at[k] if k < len(at) else ''
    return out
