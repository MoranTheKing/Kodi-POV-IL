# -*- coding: utf-8 -*-
"""The first opening with the new look: what is new, in the look itself, and the way back.  The home asks for it at every opening until it was answered once in this profile."""
import json, os, threading, time
import xbmc, xbmcgui
import living60 as l
from deep62 import FILMS, known, stem, where
SEEN = 'Skin.HasSetting(DeepHello)'


class Hello(xbmcgui.WindowXMLDialog):
    films, old, end = (), False, False

    def onInit(self):
        if not self.end:
            threading.Thread(target=self.walk, daemon=True).start()

    def walk(self):
        """One film after the other, slowly enough to read."""
        n = 0
        while not self.end and not l.u.mon.abortRequested():
            self.setProperty('now', self.films[n % len(self.films)])
            n += 1
            for _ in range(28 if len(self.films) > 1 else 10 ** 6):
                if self.end or l.u.mon.waitForAbort(.25):
                    return

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 216):
            self.leave()

    def onClick(self, control):
        if control in (6190, 6191):
            self.old = control == 6191
            self.leave()

    def leave(self):
        self.end = True
        self.close()


def clocks():
    """Where a clock could stand behind each of them and still be read: on that side of the picture nobody is."""
    try:
        with open(os.path.join(FILMS, 'clock.json'), encoding='utf8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def films():
    """Up to four of the week's most watched who step out here, all with their words on the same side: the ones first where the words cover nobody."""
    about, free, calm, rest = known(), clocks(), {'R': [], 'L': []}, {'R': [], 'L': []}
    for row in (5011, 5021):
        for n in range(10):
            p = l.get('Container(%d).ListItem(%d).Art(fanart)' % (row, n))
            r = about.get(stem(p)) if p else None
            to = (calm if r and free.get(stem(p), ' ')[:1] == r[0] else rest).get(r[0]) if r else None
            if to is not None and r[2] == '1' and r[1] == '0' and where(stem(p)) and p not in to:
                to.append(p)
        if max(len(x) for x in calm.values()) > 1:
            break
    return max(calm.values(), key=len)[:4] or max(rest.values(), key=len)[:4] or ['povil/deep/o_movies.jpg']


def welcome():
    # the Wizard may still have a message of its own to show first. The home's trailers wait only while the quiet seconds are counted.
    quiet = 0
    for _ in range(480):
        if l.u.mon.waitForAbort(.25) or not l.u.same():
            return
        free = l.vis('Window.IsActive(home)') and not l.vis('System.HasActiveModalDialog') and (not l.vis('Player.HasVideo') or l.p('povil.tr.on'))
        if free != (quiet > 0):
            l.hold(free)
        quiet = quiet + 1 if free else 0
        if quiet >= 60 or quiet >= 24 and l.vis('!String.IsEmpty(Control.GetLabel(9809))'):
            break
    else:
        return
    if l.vis(SEEN):                 # answered while this one waited
        return
    window = Hello('DeepHello62.xml', l.u.tr('special://skin/'), 'Default', '1080i')
    window.films = films()
    window.doModal()
    window.end = True
    old = window.old
    del window
    if not l.u.same():
        return
    l.call('Skin.SetBool(DeepHello)')
    if old:
        import look60
        look60.change('onyx3', False)       # here and not in a script of its own: the trailers wait until it is done


def main():
    if not l.u.allowed() or l.vis(SEEN) or l.p('living.hello'):
        return
    me = '%d.%f' % (os.getpid(), time.time())
    l.setp('living.hello', me)
    try:
        xbmc.sleep(60)
        if l.p('living.hello') == me:
            welcome()
    finally:
        if l.p('living.hello') == me:
            l.hold(False)
            l.u.home.clearProperty('living.hello')


if __name__ == '__main__':
    main()
