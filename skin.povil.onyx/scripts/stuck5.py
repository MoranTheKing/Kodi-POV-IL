# -*- coding: utf-8 -*-
"""The film stops all the time?  Three things can be the reason: the internet of the house, the place the file comes from, or the streamer that has to open it. All three are looked at while the film waits,
and one press goes over to a lighter file of the same film, from the same minute.
Nothing about it leaves the device: the internet is measured with pictures the home shows anyway, from the server they always come from; the address of the film is only asked for a piece of the film."""
import _socket, json, os, re, socket, sys, threading, time
from urllib.error import HTTPError
from urllib.request import Request
import xbmc, xbmcgui, xbmcvfs
import ask62
from later62 import opener
home, get, vis, call = xbmcgui.Window(10000), xbmc.getInfoLabel, xbmc.getCondVisibility, xbmc.executebuiltin
LONG, MOST, ENOUGH, EASY = 3., 48 << 20, 1.4, 8          # seconds and bytes one measure may take; so much more than the average of the file has to arrive (a chase needs far more than a talk)
SAY = {'net': ('האינטרנט חלש מדי לקובץ הזה', 'מגיעים אליכם {net} מגה, והקובץ צריך בערך {need}. קובץ קל יותר ירוץ בלי עצירות.'),
       'file': ('המקור של הקובץ איטי כרגע', 'האינטרנט שלכם בסדר, אבל מהמקור מגיעים רק {file} מגה והקובץ צריך בערך {need}.'),
       'mute': ('המקור של הקובץ לא עונה', 'האינטרנט שלכם בסדר, אבל מהמקור של הקובץ לא מגיע כלום כרגע. קובץ ממקור אחר ירוץ.'),
       'part': ('לא מצאנו תקלה', 'האינטרנט והסטרימר בסדר, ואת הקובץ לא הצלחנו לבדוק. אם זה חוזר, כדאי להחליף קובץ.'),
       'box': ('הקובץ כבד מדי לסטרימר', 'האינטרנט בסדר. המכשיר פותח את הקובץ הזה לבד, בלי עזרה מהשבב של הווידאו.'),
       'off': ('אין אינטרנט כרגע', 'כדאי לבדוק את הראוטר או את החיבור של הסטרימר, ואז לבדוק שוב.'),
       'livenet': ('האינטרנט איטי כרגע', 'מגיעים אליכם {net} מגה, וערוץ באיכות גבוהה צריך בערך 6. כדאי לבדוק מי עוד מוריד או רואה משהו בבית.'),
       'live': ('השידור הזה איטי כרגע', 'האינטרנט והסטרימר בסדר. כדאי לחכות רגע או לעבור ערוץ.'),
       'home': ('הכול נראה תקין', 'הקובץ נמצא אצלכם בבית, והסטרימר פותח אותו בלי בעיה. כנראה זה היה רגע חולף.'),
       'none': ('הבדיקה לא הצליחה', 'אפשר לנסות שוב בעוד רגע.'),
       'ok': ('הכול נראה תקין', 'האינטרנט, הקובץ והסטרימר בסדר. כנראה זה היה רגע חולף.')}


def pour(work, stop):
    """work = [(address, headers)]: all that arrives in LONG seconds, over several lines at once. (megabits a second, the size of the whole file where the server tells it, did anybody answer at all)"""
    met, lock, got, whole, began, heard = [], threading.Lock(), [0], [0], [0.], [False]
    ask, left = opener(met.append), list(work)

    def one():
        while not stop():
            with lock:
                if not left:
                    return
                url, head = left.pop(0)
            try:
                with ask.open(Request(url, headers=dict({'User-Agent': 'Kodi'}, **head))) as r:
                    heard[0] = True
                    m = re.search(r'/(\d+)$', r.headers.get('Content-Range') or '')
                    whole[0] = whole[0] or int(m.group(1) if m else 0)
                    while not stop():
                        b = r.read(65536)
                        if not b:
                            break
                        with lock:
                            began[0] = began[0] or time.monotonic()
                            got[0] += len(b)
                        if got[0] > MOST or time.monotonic() - began[0] > LONG:
                            return
            except HTTPError:          # (it answers, only not to us: a source that lets nobody in twice at once)
                heard[0] = True
            except Exception:
                continue
    t, start = [threading.Thread(target=one, daemon=True) for _ in range(min(4, len(work)))], time.monotonic()
    for x in t:
        x.start()
    while any(x.is_alive() for x in t) and not stop() and time.monotonic() - start < 9 and not (began[0] and time.monotonic() - began[0] > LONG):
        xbmc.sleep(50)
    n, took = got[0], time.monotonic() - (began[0] or start)
    for s in met:
        try:
            socket.socket.shutdown(s, socket.SHUT_RDWR)
            if os.name == 'nt':                 # (Windows wakes nobody before it is closed)
                _socket.socket.close(s)
        except OSError:
            pass
    return (n * 8 / 1e6 / max(took, .25) if n > 200000 else 0.), whole[0], heard[0]


def pictures():
    try:
        with xbmcvfs.File('special://temp/onyx5/have.json') as f:
            names = [str(h.get('of') or '') for h in json.loads(f.read())['have'].values()]
    except (ValueError, KeyError, AttributeError, TypeError):
        names = []
    names = [n for n in dict.fromkeys(names[::-1]) if re.match(r'^[A-Za-z0-9]{20,40}$', n)][:24]
    more = re.search(r'image\.tmdb\.org(?:/|%2f)t(?:/|%2f)p(?:/|%2f)\w+(?:/|%2f)([A-Za-z0-9]{20,40})\.', get('VideoPlayer.Art(fanart)') + ' ' + get('Player.Art(fanart)'), re.I)
    return names + ([more.group(1)] if more else [])


def playing():
    """(address, headers) of what plays, when it comes over the network."""
    try:
        p = xbmc.Player().getPlayingFile()
    except RuntimeError:
        return None
    u, _, h = p.partition('|')
    if not re.match(r'https?://', u):
        return None
    from urllib.parse import parse_qsl
    return u, {k: v for k, v in parse_qsl(h) if re.match(r'^[A-Za-z-]+$', k)}


def judge(net, file, need, live, hard, near):
    """Whose fault it is. net, file, need: megabits a second, None = not known, 0 = not a word; hard: the device opens the picture without its chip, and it is a big one; near: the film lies on the device or in the house"""
    if not near and not file and (net is not None and net < .3 or net is None and file is not None and not live):
        return 'off'
    if net is None and file is None and not near:
        return 'box' if hard else 'none'
    if live:
        return 'livenet' if net is not None and net < 6 else 'box' if hard else 'live'
    if need and not near:
        if net is not None and net < need * ENOUGH:
            return 'net'
        if file is not None and file < need * ENOUGH:
            return 'file' if file else 'mute'
    if file is not None and not file and not near:
        return 'mute'
    return 'box' if hard else 'home' if near else 'part' if file is None else 'ok'


def box():
    """(what it is, does the chip open it, is it too much without)"""
    h, codec, chip = get('VideoPlayer.VideoResolution'), get('VideoPlayer.VideoCodec').lower(), vis('Player.Process(videohwdecoder)')
    new = 'hevc' in codec or 'h265' in codec or codec.startswith('hvc') or 'av1' in codec or 'av01' in codec or 'vp9' in codec
    big = h.upper() in ('4K', '8K', '2160') or (new and h in ('1080', '1440'))
    name = 'AV1' if 'av1' in codec or 'av01' in codec else 'HEVC' if new and 'vp9' not in codec else 'VP9' if 'vp9' in codec else 'H.264' if '264' in codec or 'avc' in codec else codec.upper()[:6]
    return '%s · %s' % ({'2160': '4K'}.get(h, h + 'p' if h.isdigit() else h) or '?', name or '?'), chip, big and not chip


class Stuck(xbmcgui.WindowXMLDialog):
    end, busy, then, limit = False, False, None, {}

    def put(self, **k):
        for n, v in k.items():
            self.setProperty(n, v)

    def onInit(self):
        if not self.busy:
            self.look()

    def look(self):
        self.busy = True
        for n in ('n1', 'n2', 'n3', 'say', 'why', 'more', 'need'):
            self.setProperty(n, '')
        self.put(s1='wait', s2='', s3='', done='')
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        stop = lambda: self.end or home.getProperty('five.quit') != ''
        mbit = lambda x: '%d' % round(x) if x >= 10 else '%.1f' % x
        try:
            live, what, chip, hard = vis('VideoPlayer.Content(LiveTV) | Pvr.IsPlayingTV'), *box()
            url, total = playing(), 0.
            try:
                total = xbmc.Player().getTotalTime()
            except RuntimeError:
                pass
            want = [('https://image.tmdb.org/t/p/original/%s.jpg' % n, {}) for n in pictures()]
            fake = home.getProperty('qa.stuck')          # (a test says how fast everything is)
            fake = json.loads(fake) if fake else {}
            net = fake.get('net') if fake else pour(want, stop)[0] if want else None
            if stop():
                return
            file, size = None, 0
            if fake:
                file, size = fake.get('file'), fake.get('size', 0)
                xbmc.sleep(700)
            self.put(n1=mbit(net) + ' מגה' if net else 'אין חיבור' if net is not None else 'לא ידוע', s2='wait')
            if url and not live and not fake:
                try:
                    at = xbmc.Player().getTime() / total if total > 60 else 0
                except RuntimeError:
                    at = 0
                file, size, heard = pour([(url[0], dict(url[1], Range='bytes=0-0'))], stop)          # (how long it is)
                if size > 5e6:          # (less is no film but a list of its pieces: nothing to be measured)
                    file, _, _ = pour([(url[0], dict(url[1], Range='bytes=%d-' % int(size * min(.9, at + .02))))], stop)
                else:
                    file, size = (file or None) if heard else 0., 0          # (no word at all from there is an answer too: it must never read as "all is well")
                if file and net is not None:
                    net = max(net, file)          # (what came through one line came through the internet as well)
            elif fake:
                xbmc.sleep(700)
            if stop():
                return
            need = size * 8 / 1e6 / total if size and total > 60 else None
            near = not url and not fake and not live
            self.put(n1=mbit(net) + ' מגה' if net else 'אין חיבור' if net is not None else 'לא ידוע', n2=mbit(file) + ' מגה' if file else 'בבית' if near else 'שידור חי' if live else 'לא עונה' if file is not None else 'לא ידוע', s3='wait')
            if need:
                self.put(need='הקובץ הזה צריך בערך %s מגה' % mbit(need))
            xbmc.sleep(600)
            v = judge(net, file, need, live, hard or fake.get('hard', False), near)
            self.put(s1='bad' if v in ('net', 'livenet', 'off') else 'dim' if not net else 'good', s2='bad' if v in ('file', 'live', 'mute') else 'dim' if not file and not near else 'good', s3='bad' if v == 'box' else 'good', n3=what, more='השבב של המכשיר פותח אותו' if chip else 'נפתח בלי שבב הווידאו')
            say, why = SAY[v]
            self.put(say=say, why=why.format(net=mbit(net or 0), file=mbit(file or 0), need=mbit(need or 0)))
            gb = size / 1e9 or float(fake.get('gb', 0))          # (how big it is, nobody may have said: then what EASY megabits a second make of a film of this length)
            fast = min(x for x in (net or 1e9, file or 1e9) if x)
            self.limit = {'gb': round(min(x for x in (gb * .6 if gb else EASY * total / 8e3 if total > 60 else 4, fast * .55 * total / 8e3 if v in ('net', 'file', 'mute') and total > 60 and fast < 1e9 else 1e9)), 2), 'px': 1080 if v == 'box' else 2160, 'v': v}
            light = not live and v != 'off' and vis('[VideoPlayer.Content(movies) | VideoPlayer.Content(episodes)] + !String.IsEmpty(VideoPlayer.UniqueID(tmdb)) + System.AddonIsEnabled(plugin.program.kodipovilwizard) + !Skin.HasSetting(POVILChild)') and home.getProperty('POVIL.ChildProfile') != 'true'
            self.put(light='1' if light else '', verdict=v, done='1')
            xbmc.sleep(120)
            self.setFocusId(5001 if light and v not in ('ok', 'home', 'part', 'none') else 5004 if v in ('off', 'none') else 5003)
        except Exception as e:
            xbmc.log('[Onyx] stuck: %s' % type(e).__name__, xbmc.LOGWARNING)
            self.put(say='הבדיקה לא הצליחה', why='אפשר לנסות שוב בעוד רגע.', done='1', s1='', s2='', s3='')
        finally:
            self.busy = False

    def onClick(self, i):
        if i == 5004:
            if not self.busy:
                self.look()
            return
        self.then = {5001: 'light', 5002: 'other'}.get(i)
        self.over()

    def onAction(self, a):
        if a.getId() in (9, 10, 92, 110):
            self.over()

    def over(self):
        self.end = True
        self.close()


def lighter(limit):
    """The list of sources opens as with "change source"; engine43.hook puts the best file within the limit first and says so; then it is chosen, and the film goes on where it was."""
    who = lambda: [get('VideoPlayer.' + k) for k in ('UniqueID(tmdb)', 'Season', 'Episode')]
    mon, was, same = xbmc.Monitor(), get('Player.FilenameAndPath'), who()
    try:
        at = xbmc.Player().getTime()
    except RuntimeError:
        return
    learnt = vis('Skin.HasSetting(StudioLearn43)')
    home.setProperty('five.lighter', json.dumps(dict(limit, t=int(time.time()))))
    try:
        if not learnt:
            call('Skin.SetString(Stuck5Learn,1)', True)          # (Kodi may be closed before we are done: five5.py puts it back at the next start)
            call('Skin.SetBool(StudioLearn43)', True)
        call('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=player_change_source)')
        end, listed, asked = time.time() + 100, 0, False
        while time.time() < end and not mon.waitForAbort(.12) and not home.getProperty('five.quit'):
            s = home.getProperty('five.lighter')
            if s == 'none':
                xbmcgui.Dialog().notification('לא נמצא קובץ קל יותר', 'אפשר לבחור מהרשימה', 'special://skin/media/povil/five/t/reel_s.png', 4000, False)
                return
            w = 'sources_results.xml' if vis('Window.IsActive(sources_results.xml)') else 'source_results.xml' if vis('Window.IsActive(source_results.xml)') else ''
            if s.startswith('found') and w and not listed:
                c = next((n for n in (2000, 2002, 2004) if vis('Control.HasFocus(%d) + Integer.IsEqual(Container(%d).CurrentItem,1)' % (n, n))), 0)
                if c:
                    listed = 1
                    if mon.waitForAbort(1.1) or not vis('Window.IsActive(%s) + Control.HasFocus(%d) + Integer.IsEqual(Container(%d).CurrentItem,1)' % (w, c, c)):
                        return          # (somebody chooses by hand: it is theirs)
                    call('Action(Select)')
            elif listed and not asked and vis('Window.IsActive(progress_media.xml) + Control.HasFocus(10)') and home.getProperty('five.lighter'):          # "go on from ..., or from the beginning?"
                asked = True
                call('Action(Select)')
            new = get('Player.FilenameAndPath')
            if new and new != was and vis('Player.Playing + !Player.Caching'):
                p = xbmc.Player()
                mon.waitForAbort(1.5)
                try:
                    if who() == same and at > 60 and abs(p.getTime() - at) > 25 and p.getTotalTime() > at + 60:
                        p.seekTime(max(0, at - 5))
                except RuntimeError:
                    pass
                return
            if listed and not w and not vis('Player.HasVideo') and time.time() > end - 20:
                return
    finally:
        if not learnt:
            call('Skin.Reset(StudioLearn43)')
            call('Skin.Reset(Stuck5Learn)')
        home.clearProperty('five.lighter')


def main():
    if home.getProperty('five.stuck') or not vis('Player.HasVideo'):
        return
    home.setProperty('five.stuck', '1')
    call('Dialog.Close(videoosd,true)')
    ran = vis('Player.Playing')
    if ran:
        call('PlayerControl(Play)')
    try:
        w = Stuck('OnyxStuck5.xml', xbmcvfs.translatePath('special://skin/'), 'Default', '1080i')
        w.doModal()
        then, limit = w.then, w.limit
        del w
    finally:
        home.clearProperty('five.stuck')
        home.clearProperty('five.stalls')
    if then == 'light':
        lighter(limit)
    elif then == 'other':
        call('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=player_change_source)')
    elif ran and vis('Player.Paused'):
        call('PlayerControl(Play)')


if __name__ == '__main__':
    main()
