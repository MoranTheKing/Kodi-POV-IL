# -*- coding: utf-8 -*-
"""Going on at once: Kodi opens on what was being watched, and one press goes on from the same minute (or with the next episode).
living60.py, which follows every film anyway, says here who plays (who) and how far it got (keep); Home.xml asks for (open) when there is something to go on with.
    open       the first thing after Kodi starts, once for every start and profile
Skin.String(Now5) = 1 while there is something; Skin.HasSetting(Now5Off) = never."""
import json, os, re, sys, threading, time
try:
    from urllib.parse import urlencode
except ImportError:
    from urllib import urlencode
import xbmc, xbmcgui, xbmcvfs
import ask62
import more5
from five_about import about
home, get, vis, call = xbmcgui.Window(10000), xbmc.getInfoLabel, xbmc.getCondVisibility, xbmc.executebuiltin
FILE = 'special://profile/addon_data/skin.povil.onyx/now5.json'
CHILD = '[Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)]'
MANY, DAYS, LEAST, OVER, TWICE = 5, 7, 300, .9, 2          # how many are remembered; for how long; less than this is a look, not a film; so much is the whole; so often it is offered


def load():
    try:
        with open(xbmcvfs.translatePath(FILE), encoding='utf8') as f:
            l = json.load(f)
        return [x for x in l if isinstance(x, dict) and x.get('num')] if isinstance(l, list) else []
    except (OSError, ValueError):
        return []


def save(l):
    p = xbmcvfs.translatePath(FILE)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + '.new', 'w', encoding='utf8') as f:
            json.dump(l[:MANY], f, ensure_ascii=False)
        os.replace(p + '.new', p)
    except OSError:
        return
    if bool(l) != vis('!String.IsEmpty(Skin.String(Now5))'):
        call('Skin.SetString(Now5,1)' if l else 'Skin.Reset(Now5)')


def first(*l):
    return next((x for x in (get(a) for a in l) if x), '')


def whole(x):
    return int(x) if str(x).isdigit() else -1


def who():
    """Who plays now; None when it is nothing that can be asked for again."""
    num, ep = get('VideoPlayer.UniqueID(tmdb)'), vis('VideoPlayer.Content(episodes)')
    if not re.match(r'^[1-9]\d{0,9}$', num) or not (ep or vis('VideoPlayer.Content(movies)')):
        return None
    d = dict(kind='tvshow' if ep else 'movie', num=num, imdb=get('VideoPlayer.IMDBNumber'), year=get('VideoPlayer.Year'), title=first('VideoPlayer.TVShowTitle' if ep else 'VideoPlayer.Title'), original=first('VideoPlayer.OriginalTitle', 'VideoPlayer.Title'),
             fanart=first('Player.Art(tvshow.fanart)', 'Player.Art(fanart)'), poster=first('Player.Art(tvshow.poster)', 'Player.Art(poster)'), by=home.getProperty('povil_source_addon'))
    if ep:
        d.update(season=whole(get('VideoPlayer.Season')), episode=whole(get('VideoPlayer.Episode')), name=get('VideoPlayer.Title'))
        if d['season'] < 0 or d['episode'] < 1:
            return None
    return d if d['title'] else None


def keep(d, at, total):
    """How far it got."""
    if not d or total < 300 or at < LEAST and at < total * .1:
        return
    l = [x for x in load() if (x.get('kind'), x['num']) != (d['kind'], d['num'])]
    over = at >= total * OVER
    if d['kind'] != 'movie' or not over:
        l.insert(0, dict(d, at=int(at), total=int(total), when=int(time.time()), over=over, said=0))
    save(l)


def ahead(d):
    """The next episode, when there is one that can be seen already."""
    import catalog22
    import onyx21
    read, today = catalog22.provider(onyx21), time.strftime('%Y-%m-%d')
    for s, e in ((d['season'], d['episode'] + 1), (d['season'] + 1, 1)):
        raw = read('/3/tv/%s/season/%d?language=he-IL' % (d['num'], s))
        if not isinstance(raw, dict) or not isinstance(raw.get('episodes'), list):          # (no answer is not "there are no more": the next season would be offered in the middle of this one)
            return None
        for x in raw['episodes']:
            if x.get('episode_number') == e:
                return dict(season=s, episode=e, name=x.get('name') or '', total=60 * int(x.get('runtime') or 0)) if x.get('air_date') and x['air_date'] <= today else None
    return None


def choose():
    now, sleep = time.time(), more5.asleep()
    of = get('Skin.String(Sleep5Of)')
    for d in load():
        if sleep and d['kind'] != 'movie' and of in ('', d['num']):          # (the characters of this one sleep until the morning)
            continue
        if not 0 <= now - d.get('when', 0) < DAYS * 86400 or d.get('said', 0) >= TWICE:
            continue
        if d.get('over'):
            try:
                n = ahead(d)
            except Exception as e:          # (no network yet, or nobody to ask: then the home as always)
                xbmc.log('[Onyx] now: %s' % type(e).__name__, xbmc.LOGINFO)
                n = None
            if not n:
                continue
            return dict(d, at=0, **n)
        return d
    return None


def told(d):
    """What is written: which episode, and how much is left."""
    name = (d.get('name') or '').strip()
    name = name if re.search(u'[\u05d0-\u05ea]', name) and not re.match(u'^פרק \\d+$', name) else ''
    if d['kind'] == 'movie':
        part = u' \u00b7 '.join(x for x in (d.get('year', ''), '%d דקות' % (d.get('total', 0) // 60)) if x)
    else:
        part = 'עונה %d · פרק %d' % (d['season'], d['episode']) + (' · ' + name if name and not d.get('over') else '')
    left = int(round((d.get('total', 0) - d.get('at', 0)) / 60.))
    if d.get('over'):
        return part, 'הפרק הבא מחכה לכם' + (' · %d דקות' % left if left > 1 else '')
    end = time.localtime(time.time() + left * 60)
    return part, ('נשארה דקה' if left < 2 else 'נשארו %d דקות' % left if left < 60 else 'נשארה שעה' + (' ו־%d דקות' % (left - 60) if left > 61 else '') if left < 120 else 'נשארו %d:%02d שעות' % divmod(left, 60)) + ' · מסתיים ב־%02d:%02d' % end[3:5]


class Now(xbmcgui.WindowXMLDialog):
    """6301 go on, 6302 the home; the line 6310 and the one who walks on it 6311 stand where the film was left."""
    d, go, end, X, LONG = {}, False, False, 860, 900

    def onInit(self):
        if self.getProperty('here'):
            return
        part, left = told(self.d)
        for k, v in (('title5', self.d['title']), ('part', part), ('left', left), ('head', 'ממשיכים לפרק הבא?' if self.d.get('over') else 'ממשיכים מאיפה שעצרתם?'), ('next', (self.d.get('name') if re.search(u'[\u05d0-\u05ea]', self.d.get('name') or '') else '') or 'פרק %d' % self.d['episode'] if self.d.get('over') else '')):
            self.setProperty(k, v)
        try:
            w = max(6, int(self.LONG * min(1., self.d.get('at', 0) / float(self.d.get('total') or 1))))
            self.getControl(6310).setWidth(w)
            c = self.getControl(6311)
            c.setPosition(self.X + w - 20, c.getY())
        except (RuntimeError, AttributeError):
            pass
        about(self.setProperty, self.d)
        self.setProperty('here', '1')
        self.setFocusId(6301)
        threading.Thread(target=self.wait, daemon=True).start()

    def wait(self):          # (nobody there: the home, as always)
        mon, t0 = xbmc.Monitor(), time.time()
        while not self.end and not mon.waitForAbort(.3) and not home.getProperty('five.quit'):
            if time.time() - t0 > 30 and vis('System.IdleTime(20)') or vis('Player.HasVideo + String.IsEmpty(Window(home).Property(povil.tr.on))'):
                break
        if not self.end:
            self.close()

    def onClick(self, i):
        if i in (6301, 6302):
            self.go = i == 6301
            self.end = True
            self.close()

    def onAction(self, a):
        if a.getId() in (3, 4, 9, 10, 92, 110):
            self.end = True
            self.close()


def play(d):
    ep = d['kind'] != 'movie'
    if d.get('by') == 'umbrella' and vis('System.HasAddon(plugin.video.umbrella)'):
        meta = dict(title=d.get('name') or d['title'] if ep else d['title'], originaltitle=d.get('original', ''), tmdb=d['num'], imdb=d.get('imdb', ''), year=d.get('year', ''), mediatype='episode' if ep else 'movie')
        p = dict(action='play_Item', title=meta['title'], tmdb=d['num'], imdb=meta['imdb'], year=meta['year'])
        if ep:
            more = dict(season=d['season'], episode=d['episode'], tvshowtitle=d['title'])
            meta.update(more)
            p.update(more)
        call('PlayMedia(plugin://plugin.video.umbrella/?%s)' % urlencode(dict(p, meta=json.dumps(meta, ensure_ascii=False))))
    else:
        p = dict(mode='play_media', mediatype='episode' if ep else 'movie', tmdb_id=d['num'])
        if ep:
            p.update(season=d['season'], episode=d['episode'])
        call('RunPlugin(plugin://plugin.video.pov/?%s)' % urlencode(p))
    at = 0 if d.get('over') else d.get('at', 0)
    if at < 60:
        return
    mon, end, asked = xbmc.Monitor(), time.time() + 180, False
    while time.time() < end and not mon.waitForAbort(.15) and not home.getProperty('five.quit'):
        if not asked and vis('Window.IsActive(progress_media.xml) + Control.HasFocus(10)'):          # "go on from ..., or from the beginning?": it was said already
            asked = True
            mon.waitForAbort(.25)
            if vis('Window.IsActive(progress_media.xml) + Control.HasFocus(10)'):
                call('Action(Select)')
        elif vis('Player.HasVideo + Player.Playing + !Player.Caching + String.IsEmpty(Window(home).Property(povil.tr.on))'):
            x = xbmc.Player()
            mon.waitForAbort(1.5)
            try:
                if get('VideoPlayer.UniqueID(tmdb)') == d['num'] and (not ep or (whole(get('VideoPlayer.Season')), whole(get('VideoPlayer.Episode'))) == (d['season'], d['episode'])) and x.getTotalTime() > at + 60 and x.getTime() < at - 40:
                    x.seekTime(at - 5)
            except RuntimeError:
                pass
            return


def open_():
    me = get('System.ProfileName') or 'x'
    if home.getProperty('five.now5') == me:
        return
    home.setProperty('five.now5', me)
    if vis('Skin.HasSetting(Now5Off) | !Skin.HasSetting(Hello5) | %s | Player.HasMedia' % CHILD):          # (the first time the tour is on: one thing at a time)
        return
    mon, end = xbmc.Monitor(), time.time() + 12
    d = choose()
    if not d:
        return
    still = 0
    while still < 3:          # (the home stands, and nothing else asks for anything)
        if mon.waitForAbort(.15) or time.time() > end or home.getProperty('five.quit') or vis('Player.HasMedia | !Window.IsVisible(home)'):
            return
        still = still + 1 if vis('Window.IsActive(home) + !System.HasActiveModalDialog + !System.HasVisibleModalDialog + !Window.IsActive(busydialog)') else 0
    l = load()
    for x in l:
        if (x.get('kind'), x['num']) == (d['kind'], d['num']):
            x['said'] = x.get('said', 0) + 1
    save(l)
    w = Now('OnyxNow5.xml', xbmcvfs.translatePath('special://skin/'), 'Default', '1080i')
    w.d = d
    w.doModal()
    go = w.go
    del w
    if go:
        play(d)


if __name__ == '__main__' and sys.argv[1:2] == ['open']:
    open_()
