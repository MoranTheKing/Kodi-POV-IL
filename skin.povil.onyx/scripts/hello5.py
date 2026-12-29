# -*- coding: utf-8 -*-
"""The first opening with Onyx 5: what is new, a page for each thing, and the way back.  Home.xml asks for it at every opening until it was seen once in this profile (Skin.HasSetting(Hello5))."""
import os, sys, threading, time
import xbmc, xbmcgui, xbmcvfs
import living60 as l
SEEN, SEP = 'Skin.HasSetting(Hello5)', u'\u00a6'
PAGES = (          # what stands there, in which light, its name, what is said
    ('', '', 'אוניקס 5', 'הבילד נראה עכשיו אחרת לגמרי.[CR]לכל סרט ולכל סדרה יש עולם משלהם, והדמויות עומדות ממש מולכם.'),
    ('compass', 'steel', 'איפה אני?', 'אור זהב מראה תמיד איפה עומדים.[CR]למטה מהלשונית נמצאים הסרטים,[CR]ומתחתם הכפתורים. "חזור" מחזיר ללשונית.'),
    ('home', 'teal', 'כבר בבית?', 'סרט שיצא לקולנוע? רואים אם כבר יש לו עותק טוב, או מתי יהיה.[CR]בסדרה רואים מתי יוצא הפרק הבא.'),
    ('continue', 'red', 'ממשיכים מיד', 'קודי נפתח על מה שהתחלתם לראות.[CR]לחיצה אחת וממשיכים מאותה דקה,[CR]או עוברים לפרק הבא.'),
    ('net', 'blue', 'נתקע?', 'הסרט נעצר? לוחצים אישור ובוחרים "נתקע?".[CR]תוך כמה שניות יודעים אם זה האינטרנט, הקובץ או הסטרימר, ואפשר לעבור לקובץ קל יותר מאותה דקה.'),
    ('moon', 'violet', 'מצב לילה', 'הדיבור נשאר ברור,[CR]והפיצוצים כבר לא מעירים את הבית.[CR]מדליקים ומכבים מתוך הנגן.'),
    ('kids', 'green', 'עוד פרק אחד ודי', 'בוחרים כמה פרקים עוד רואים.[CR]בסוף הדמויות הולכות לישון,[CR]ושום פרק לא מתחיל לבד.'),
    ('star', 'amber', 'מתחילים?', 'הדירוגים, הרשימות, הכפתורים וההגדרות נשארו.[CR]אפשר לחזור לעיצוב הקודם עכשיו,[CR]או בכל רגע מההגדרות.'),
)

FIRST = ('', '', 'אוניקס 5', 'ברוכים הבאים![CR]לכל סרט ולכל סדרה יש כאן עולם משלהם, והדמויות עומדות ממש מולכם.')
LAST = ('star', 'amber', 'מתחילים?', 'נשאר רק לחבר את השירותים שלכם,[CR]כמו Real-Debrid, TorBox ו־Trakt.[CR]אפשר עכשיו, ואפשר בכל רגע מההגדרות.')
NEW = 'Skin.HasSetting(PovilNew)'          # (somebody whose first Kodi POV IL this is: inside_app.py of the Wizard)


def newcomer():
    """Is this somebody's first Kodi POV IL?  In the Kodi 22 app the greeting stands there before the Wizard has said so (NEW): whoever brought nothing along from Kodi 21 is new."""
    return bool(l.vis(NEW)) or xbmcvfs.exists('special://xbmc/system/povil-inside.json') and not xbmcvfs.exists(
        'special://profile/addon_data/plugin.program.kodipovilwizard/kodi21_settings.json')


class Hello(xbmcgui.WindowXMLDialog):
    """6401 on, 6402 enough (on the last page: the look as it was)."""
    page, old, end, film, pages, new = 0, False, False, ('', ''), PAGES, False

    def onInit(self):
        if not self.getProperty('page'):
            self.show(0)

    def show(self, n):
        self.page = max(0, min(len(self.pages) - 1, n))
        thing, world, name, text = self.pages[self.page]
        side = 'b' if self.getProperty('side') == 'a' else 'a'
        put = self.setProperty
        if thing:
            put('thing' + side, thing)
            put('world' + side, world)
            put('said', SEP.join(('hello', '8896', 'hello%d' % self.page, '', '', name, '', thing, world)))
        else:
            put('fivep', self.film[0])
            put('fiveq', self.film[1])
            put('said', SEP.join(('film', '8894', 'draw', name) + self.film))
            put('fang', name + SEP + self.film[0])
        put('name', name)
        put('text', text)
        put('new', '1' if self.new else '')
        put('last', '1' if self.page == len(self.pages) - 1 else '')
        put('first', '' if self.page else '1')
        put('side', side if thing else '')
        put('page', str(self.page + 1))
        self.setFocusId(6401)

    def onAction(self, a):
        if a.getId() in (9, 10, 92, 110, 216):
            self.leave()

    def onClick(self, i):
        if i == 6402 and self.page == len(PAGES) - 1:
            self.old = True
        if i == 6402 or i == 6401 and self.page == len(PAGES) - 1:
            self.leave()
        elif i == 6401:
            self.show(self.page + 1)

    def leave(self):
        self.end = True
        self.close()


def whom():
    """Whoever stands in the middle of the home (the first of the ranking) stands on the first page too: he is drawn already."""
    for row in (5011, 5021, 5012):
        a = 'Container(%d).ListItem.Art(%%s)' % row
        if l.get(a % 'fanart'):
            return l.get(a % 'fanart'), l.get(a % 'poster')
    return '', ''


def ends(w):
    """Kodi waits for whoever still has a window open when it closes: this one goes at once."""
    while not w.end:
        if l.u.mon.waitForAbort(.3):
            w.close()
            return


def main():
    if not l.u.allowed() or l.vis(SEEN) or l.p('living.hello'):
        return
    me = '%d.%f' % (os.getpid(), time.time())
    l.setp('living.hello', me)
    try:
        xbmc.sleep(60)
        quiet, new = 0, newcomer()
        waited, app = 0, l.vis('System.Platform.Android') and xbmcvfs.exists('special://xbmc/system/povil-inside.json')
        while waited < 480:           # (the Wizard may still have something to say first; the trailers wait meanwhile)
            # The Kodi 22 app on Android asks first whether to bring here what the build of Kodi 21 beside it has, and says at once
            # whether it will (the Wizard's moving_talk.py): 1 it asks, 0 it does not, nothing: it has not come so far yet.
            asks = l.p('povil.asks')
            waited += asks != '1'
            first = asks == '1' or app and not asks and waited < 120
            if l.p('living.hello') != me or l.u.mon.waitForAbort(.25) or not l.u.same() or l.vis(SEEN):
                return
            free = bool(l.p('inf.seen')) and l.vis('Window.IsActive(home) + !System.HasActiveModalDialog') and (not l.vis('Player.HasVideo') or bool(l.p('povil.tr.on')))
            free = free and not first
            if free != (quiet > 0):
                l.hold(free)
            quiet = quiet + 1 if free else 0
            if quiet >= 40 or quiet >= (4 if new else 12) and whom()[0]:          # (somebody new sees the home for a moment, and is welcomed)
                break
        else:
            return
        w = Hello('OnyxHello5.xml', l.u.tr('special://skin/'), 'Default', '1080i')
        w.film = whom()
        w.new = new
        if w.new:
            w.pages = (FIRST,) + PAGES[1:-1] + (LAST,)
        threading.Thread(target=ends, args=(w,), daemon=True).start()
        w.doModal()
        w.end = True
        old, new = w.old, w.new
        del w
        if not l.u.same():
            return
        l.call('Skin.SetBool(Hello5)')
        if new:
            l.call('Skin.Reset(PovilNew)')
            if old:
                l.call('RunPlugin(plugin://plugin.video.pov/?mode=myservices)')
        elif old:
            import look60
            look60.change('onyx4', False)
    finally:
        if l.p('living.hello') == me:
            l.hold(False)
            l.u.home.clearProperty('living.hello')


if __name__ == '__main__':
    main()
