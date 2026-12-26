# -*- coding: utf-8 -*-
"""One film opens out of another, for as long as you like; Back rises through the same films."""
import json, sys
import xbmc, xbmcgui, xbmcvfs
import ask62
import povil_ranked as pr
from urllib.parse import parse_qsl, quote, unquote, urlsplit
home = xbmcgui.Window(10000); SLOW = int(home.getProperty('inf.slow') or 1); get = xbmc.getInfoLabel; vis = xbmc.getCondVisibility
def like(kind, n):
    return pr.POV + 'mode=build_%s_list&action=tmdb_%s_recommendations&tmdb_id=%s&name=inf' % (kind, 'movies' if kind == 'movie' else 'tv', n)
def bare(d):
    """The addresses of its pictures as the rows have them: what was drawn for a row is there on the page at once."""
    plain = lambda v: unquote(v[8:-1]) if isinstance(v, str) and v.startswith('image://http') and v.endswith('/') else v
    return dict(d, art={k: plain(v) for k, v in (d.get('art') or {}).items()}, **{k: plain(d[k]) for k in ('fanart', 'thumbnail') if k in d})
def pick(kind, n, want):
    for d in pr.directory(xbmc, like(kind, n)):
        if str((d.get('uniqueid') or {}).get('tmdb') or '') == want: return bare(d)
def shut():
    xbmc.executebuiltin('Dialog.Close(movieinformation,true)')
    for _ in range(80):
        if not vis('Window.IsVisible(movieinformation)'): return
        xbmc.sleep(10)
def show(d, kind):
    li = pr.tile(xbmcgui, d, 1, kind)[1]; li.clearProperty('povil_rank') if hasattr(li, 'clearProperty') else li.setProperty('povil_rank', ''); li.setPath(d['file'])
    at = '%s%s' % (kind, (d.get('uniqueid') or {}).get('tmdb') or '')
    home.setProperty('five.cov', at if all(xbmcvfs.exists('special://temp/onyx5/' + at + x) for x in ('_w.jpg', '_h.png', '_b.png')) else '')
    home.setProperty('inf.cover', (d.get('art') or {}).get('fanart') or d.get('fanart') or ''); shut(); home.clearProperty('inf.go')
    import threading
    def lift():
        for _ in range(100):
            if vis('Window.IsVisible(movieinformation)'): break
            xbmc.sleep(10)
        xbmc.sleep(500 * SLOW); home.clearProperty('inf.cover')
    t = threading.Thread(target=lift); t.start(); xbmcgui.Dialog().info(li); t.join()
def main():
    kind = get('ListItem.DBType'); n = get('ListItem.UniqueID(tmdb)'); want = get('Container(5201).ListItem.UniqueID(tmdb)'); more = get('Container(5201).ListItem.FolderPath')
    if not want.isdigit() and more.startswith(pr.POV):          # the last one: the whole list
        if home.getProperty('inf.trail'): home.setProperty('inf.leave', '1')
        shut(); xbmc.executebuiltin('ActivateWindow(videos,"%s",return)' % more.replace('&name=inf', '&name=' + quote('סדרות דומות' if kind == 'tvshow' else 'סרטים דומים'))); return
    if kind not in ('movie', 'tvshow') or not n.isdigit() or not want.isdigit(): return
    home.setProperty('inf.go', '1')
    try: d = pick(kind, n, want)
    except Exception as e: d = None; xbmc.log('[Onyx] more like this: %s' % type(e).__name__, xbmc.LOGWARNING)      # no network, or the add-on has nothing to say
    if not d: home.clearProperty('inf.go'); xbmcgui.Dialog().notification('Onyx', 'משהו לא הסתדר, נסו שוב עוד רגע', time=2700, sound=False); return
    xbmc.sleep(420 * SLOW)
    if home.getProperty('inf.trail'):            # a page of this very script is open: hand the next film over and let it swap
        home.setProperty('inf.next', json.dumps([kind, d])); shut(); return
    trail = [(kind, d)]; home.setProperty('inf.trail', '1'); left = False
    try:
        while trail:
            home.clearProperty('inf.next'); show(trail[-1][1], trail[-1][0]); nxt = home.getProperty('inf.next'); left = bool(home.getProperty('inf.leave'))
            if left: break
            if nxt: k, d = json.loads(nxt); trail.append((k, d))
            else: trail.pop()
    finally:
        for p in ('inf.trail', 'inf.next', 'inf.go', 'inf.cover', 'inf.leave'): home.clearProperty(p)
    if not left and vis('Window.IsActive(home)'): xbmc.executebuiltin('Action(Info)')   # and the page it all began from
main()
