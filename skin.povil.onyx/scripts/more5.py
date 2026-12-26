# -*- coding: utf-8 -*-
"""One more episode and that's it.  Somebody says how many (for the children, or for oneself at midnight); when the last of them is over the characters go to sleep and nothing starts by itself any more.
For the children it stays so until the morning: whoever wants to wake them has to answer a question for grown-ups.
    ask [kids]   how many? (from the tab of the children, or from the player)
    watch        asked by Timers.xml while something plays and a number was said
    guard        something was started although they sleep
    check        the morning may have come: what was said yesterday is over
Skin.String(More5) = "<how many are left, with the one that plays><k: for the children, a: for the grown-ups><until when it holds>", Skin.String(Sleep5) = until when they sleep (seconds), Skin.String(Sleep5Of) = the number of the series they fell asleep over."""
import json, random, re, sys, threading, time
import xbmc, xbmcgui, xbmcvfs
import ask62
from five_about import about
home, get, vis, call = xbmcgui.Window(10000), xbmc.getInfoLabel, xbmc.getCondVisibility, xbmc.executebuiltin
SKIN = xbmcvfs.translatePath('special://skin/')
TRAIL = 'String.IsEmpty(Window(home).Property(povil.tr.on))'
CHILD = '[Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true) | String.IsEqual(Window(home).Property(povil.tab),kids)]'
PLAYS = 'Player.HasVideo + ' + TRAIL
SEEN, OVER, WAIT, MORNING = .6, .95, 40, 6          # so much of an episode counts as one when another begins; from here on only its credits are left; how long the next one may take to come; when they wake up
BOOK, REST = xbmcvfs.translatePath('special://profile/addon_data/skin.povil.onyx/more5.json'), 180          # what was seen of the last one; after a wrong answer nobody is asked for so long
MOON = 'special://skin/media/povil/five/t/moon_s.png'
say = lambda text, ms=3000: xbmcgui.Dialog().notification('עוד פרק אחד ודי', text, MOON, ms, False)


def morning():
    t = time.localtime()
    d = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + (1 if t.tm_hour >= MORNING else 0), MORNING, 0, 0, 0, 0, -1))
    return int(d)


holds = lambda until: 0 < until - time.time() <= 90000          # (a day, and the hour of the clocks' change)


def state():
    """(how many are left, is it for the children, until when it holds). What somebody said yesterday is nothing any more."""
    s = re.match(r'([1-9])([ka])(\d*)$', get('Skin.String(More5)'))          # (no strokes in it: they would cut the skin's conditions in two)
    if s and s[3] and not holds(int(s[3])):
        keep(0, False)
        s = None
    return (int(s[1]), s[2] == 'k', int(s[3] or 0)) if s else (0, False, 0)


def keep(n, kids, until=0):
    call('Skin.SetString(More5,%d%s%d)' % (n, 'k' if kids else 'a', until or morning()) if n > 0 else 'Skin.Reset(More5)', True)


def asleep():
    s = get('Skin.String(Sleep5)')
    if not s.isdigit():
        return False
    if not holds(int(s)):
        call('Skin.Reset(Sleep5)')
        call('Skin.Reset(Sleep5Of)')
        return False
    return True


def book(d=None):
    """The last one and how much of it was seen, for whoever closes the player in the middle: the same one goes on, another one counts."""
    try:
        if d is None:
            with xbmcvfs.File(BOOK) as f:
                return json.loads(f.read() or '{}')
        with xbmcvfs.File(BOOK, 'w') as f:
            f.write(json.dumps(d))
    except (ValueError, OSError, RuntimeError):
        pass
    return {}


def which(kids):
    """What plays, when it is something that counts. Never live television; the children's number holds in their profile and for what was begun on their tab, a grown-up's for episodes only.
    An episode is its series and its numbers: the same one from another source is the same one."""
    if vis('VideoPlayer.Content(LiveTV) | Pvr.IsPlayingTV') or not vis(CHILD if kids else '[VideoPlayer.Content(episodes) | !String.IsEmpty(VideoPlayer.TVShowTitle)]'):
        return None
    show, s, e = (get('VideoPlayer.' + k) for k in ('TVShowTitle', 'Season', 'Episode'))
    return [show, s, e] if show and e else [get('Player.FilenameAndPath')]


def tired():
    """Minutes until the next question: somebody guessed wrong a moment ago."""
    s = home.getProperty('five.wrong5')
    left = int(s) - time.time() if s.isdigit() else 0
    return int(left / 60) + 1 if left > 0 else 0


def wrong():
    home.setProperty('five.wrong5', str(int(time.time()) + REST))


def playing():
    """Who plays, for the window: their picture is asked for now, later nobody knows it any more."""
    first = lambda *l: next((x for x in (get(a) for a in l) if x), '')
    return dict(num=get('VideoPlayer.UniqueID(tmdb)') if get('VideoPlayer.TVShowTitle') else '', title=first('VideoPlayer.TVShowTitle', 'VideoPlayer.Title', 'Player.Title'), fanart=first('Player.Art(tvshow.fanart)', 'Player.Art(fanart)'), poster=first('Player.Art(tvshow.poster)', 'Player.Art(poster)', 'Player.Art(thumb)', 'Player.Icon'))


def stop():
    call('PlayerControl(Stop)')          # (never Python's own stop(): with a clip of YouTube Kodi's picture stands still for forty seconds)


class Many(xbmcgui.WindowXMLDialog):
    """How many? The stones 6201 ... 6203, 6204 = as many as one likes."""
    kids, said = False, None

    def onInit(self):
        n = state()[0]
        self.setProperty('kids', '1' if self.kids else '')
        self.setProperty('now', str(n) if n else '')
        self.setFocusId(6200 + (n if 1 <= n <= 3 else 1))

    def onClick(self, i):
        if 6201 <= i <= 6204:
            self.said = i - 6200
            self.close()

    def onAction(self, a):
        if a.getId() in (9, 10, 92, 110):
            self.close()


class Night(xbmcgui.WindowXMLDialog):
    """They sleep. 6211 good night; 6212 one more (for the children: a question first, 6221 ... 6223)."""
    kids, who, more, right, end, lost, again = False, {}, False, 0, False, False, False

    def onInit(self):
        if self.getProperty('here'):
            return
        late = not 5 <= time.localtime().tm_hour < 18
        for k, v in (('head', 'לילה טוב' if late else 'די להיום'), ('bye', 'לילה טוב' if late else 'להתראות'), ('small', 'נגמרו הפרקים להיום' if self.kids else 'הפרק האחרון נגמר'), ('kids', '1' if self.kids else ''),
                     ('text', 'הדמויות הלכו %s.[CR]%s' % ('לישון' if late else 'לנוח', 'הן יחזרו מחר בבוקר.' if self.kids else 'הפרק הבא יחכה לכם כאן.'))):
            self.setProperty(k, v)
        about(self.setProperty, self.who)
        self.setProperty('here', '1')
        threading.Thread(target=self.still, daemon=True).start()

    def still(self):          # (the next episode may come by itself now: not tonight)
        mon, t0, lay, seen, off = xbmc.Monitor(), time.time(), 0., False, 0.
        while not self.end and not mon.waitForAbort(.2) and not home.getProperty('five.quit'):
            t, there = time.time() - t0, vis('Window.IsVisible(OnyxNight5.xml)')
            seen = seen or there
            if seen and not there:          # an add-on that starts a film closes every window, and doModal() doesn't notice: this one has to come back, or nobody could ever play anything again
                self.lost = True
                return self.over()
            if t > off and vis(PLAYS):
                off = t + 1
                stop()
            if self.again and not lay:
                lay = t
                self.setProperty('sleep', '1')
                self.setProperty('deep', '1')
            elif not lay and (t > 1.6 and home.getProperty('five.gs') or t > 6):          # (they stand there: now the light goes out)
                lay = t
                self.setProperty('sleep', '1')
            elif lay and t > lay + 5.4 and not self.getProperty('deep'):
                self.setProperty('deep', '1')

    def question(self):
        if tired():
            self.setProperty('no', '')
            xbmc.sleep(120)
            return self.setProperty('no', 'אפשר לנסות שוב בעוד %s' % ('דקה' if tired() == 1 else '%d דקות' % tired()))
        q, l, right = riddle()
        self.right = 6221 + right
        self.setProperty('q', q)
        for k, x in enumerate(l):
            self.setProperty('a%d' % (k + 1), str(x))
        self.setProperty('ask', '1')
        xbmc.sleep(80)
        self.setFocusId(6222)

    def onClick(self, i):
        if i == 6211:
            self.over()
        elif i == 6212:
            if self.kids:
                self.question()
            else:
                self.more = True
                self.over()
        elif 6221 <= i <= 6223:
            if i == self.right:
                self.more = True
                self.over()
            else:
                wrong()
                self.setProperty('ask', '')
                self.setProperty('no', 'זאת לא התשובה. אפשר לנסות שוב בעוד %d דקות' % (REST // 60))
                xbmc.sleep(60)
                self.setFocusId(6211)

    def onAction(self, a):
        if a.getId() in (9, 10, 92, 110):
            if self.getProperty('ask'):
                self.setProperty('ask', '')
                self.setFocusId(6211)
            else:
                self.over()

    def over(self):
        self.end = True
        self.close()


def night(who, kids):
    if home.getProperty('five.night5'):
        return
    home.setProperty('five.night5', '1')
    try:
        keep(0, kids)          # (at once: whoever switches the box off under "good night" begins the next day with nothing left over)
        book({})
        if kids and not asleep():
            call('Skin.SetString(Sleep5,%d)' % morning(), True)
            call('Skin.SetString(Sleep5Of,%s)' % who['num'] if str(who.get('num') or '').isdigit() else 'Skin.Reset(Sleep5Of)', True)
        for k in range(40):          # (the picture of the film has to be gone first)
            if not vis('[%s] | Window.IsActive(fullscreenvideo)' % PLAYS):
                break
            if k % 10 == 0:
                stop()
            xbmc.sleep(100)
        for k in range(12):
            w = Night('OnyxNight5.xml', SKIN, 'Default', '1080i')
            w.kids, w.who, w.again = kids, who, k > 0
            w.doModal()
            more, lost = w.more, w.lost
            w.end = True
            del w
            if not lost or home.getProperty('five.quit') or xbmc.Monitor().waitForAbort(.4):
                break
        if more:
            call('Skin.Reset(Sleep5)', True)
            call('Skin.Reset(Sleep5Of)', True)
            keep(1, kids)
            say('ואחריו הולכים לישון')
    finally:
        home.clearProperty('five.night5')


def riddle():
    """A sum for the grown-ups: what is asked, three answers, which of them is right."""
    a, b = random.randint(6, 9), random.randint(6, 9)
    l = [a * b] + random.sample([x for x in (a * b - a, a * b + a, a * b - b, a * b + b, a * b + 1, a * b - 2) if x != a * b], 2)
    random.shuffle(l)
    return 'כמה זה %d × %d?' % (a, b), l, l.index(a * b)


def ask(kids):
    if home.getProperty('five.ask5'):          # (two quick presses)
        return
    home.setProperty('five.ask5', '1')
    try:
        call('Dialog.Close(videoosd,true)')          # (asked from the player: its buttons would lie over the stones)
        n, k, _ = state()
        kids = kids or k          # (what was said for the children stays theirs, whoever presses)
        if kids and n:          # (a limit is set: a child doesn't move it)
            if tired():
                return say('אפשר לנסות שוב בעוד %s' % ('דקה' if tired() == 1 else '%d דקות' % tired()))
            q, l, right = riddle()
            k = xbmcgui.Dialog().select('רק למבוגרים: ' + q, [str(x) for x in l])
            if k != right:
                return k < 0 or wrong() or say('לא נכון. המגבלה נשארת')
        w = Many('OnyxMore5.xml', SKIN, 'Default', '1080i')
        w.kids = kids
        about(w.setProperty, playing() if vis(PLAYS) else {})
        w.doModal()
        said = w.said
        del w
        if said is None:
            return
        book({})
        if said == 4:
            keep(0, kids)
            return say('בלי הגבלה', 2500)
        keep(said, kids)
        say(('אחרי הפרק הזה' if vis(PLAYS) else 'אחרי פרק אחד') + ' הולכים לישון' if said == 1 else 'אחרי %d פרקים הולכים לישון' % said, 3500)
    finally:
        home.clearProperty('five.ask5')


def watch():
    if home.getProperty('five.more'):
        return
    home.setProperty('five.more', '%.6f' % time.time())
    mon, who, gone, told = xbmc.Monitor(), {}, 0., 0.
    b = book()
    b = b if b.get('until') == state()[2] else {}
    cur, share, carry = b.get('who'), float(b.get('share') or 0), float(b.get('carry') or 0)          # the one that is seen, how much of it, and what the ones left in the middle come to together
    note = lambda: book(dict(who=cur, share=round(share, 3), carry=round(carry, 3), until=state()[2]))
    try:
        while not mon.waitForAbort(.4) and not home.getProperty('five.quit'):
            left, kids, until = state()
            if not left:
                return
            if told and time.time() > told:
                told = home.clearProperty('five.last') or 0.
            if vis(PLAYS):
                gone, now = 0., which(kids)
                if not now or not now[-1]:
                    continue
                if now != cur:
                    if cur:
                        carry += 1. if share >= SEEN else share
                        n = int(carry + .05)
                        carry = max(0., carry - n)
                        if n:
                            left -= n
                            keep(left, kids, until)
                            if left <= 0:
                                stop()
                                return night(who or playing(), kids)
                    cur, share, who = now, 0., {}
                    if left == 1:          # said once, when it begins
                        home.setProperty('five.last', '1')
                        told = time.time() + 9
                    note()
                who = who if who.get('fanart') else playing()
                try:
                    p = xbmc.Player()
                    t, all_ = p.getTime(), p.getTotalTime()
                except RuntimeError:
                    continue
                if all_ > 60 and not vis('Player.Seeking'):
                    share = max(share, t / all_)
                    if left == 1 and share >= OVER and all_ - t < 1.6:
                        stop()
                        return night(who, kids)
            elif cur and share >= OVER and left == 1 and who:
                return night(who, kids)
            elif cur:
                if not gone:
                    gone = time.time()
                    note()
                if time.time() - gone > WAIT:          # (nothing comes after it. Whoever stopped in the middle may go on with the same one; another one will count it then)
                    if share >= OVER:
                        keep(left - 1, kids, until)
                        cur, share = None, 0.
                        note()
                    return
            else:
                return
    finally:
        home.clearProperty('five.more')
        home.clearProperty('five.last')


def guard():
    """They sleep: not in the children's profile or tab, and not the series they fell asleep over anywhere else either."""
    if asleep() and vis(PLAYS) and (vis(CHILD) or get('Skin.String(Sleep5Of)') and get('Skin.String(Sleep5Of)') == get('VideoPlayer.UniqueID(tmdb)') and get('VideoPlayer.TVShowTitle')):
        who = playing()
        stop()
        night(who, True)


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'ask'
    if what == 'ask':
        if asleep() and vis(CHILD):
            night(playing() if vis(PLAYS) else {}, True)
        else:
            ask(sys.argv[2:3] == ['kids'] or vis('[Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)]'))
    elif what == 'watch':
        watch()
    elif what == 'guard':
        guard()
    elif what == 'check':
        state(), asleep()
