# -*- coding: utf-8 -*-
"""Night mode: whoever speaks is heard, and the explosions wake nobody.
Kodi can do it by itself and hardly anybody knows: 15 dB of amplification lift the quiet parts, while the limiter behind it keeps the loud ones where they were. Then all of it goes down by 12 dB:
the words come out a little louder than before, the loudest moments much weaker.  It stays for the next film too, until it is switched off (Skin.HasSetting(Night5): the button in the player does only that).
    film    asked by Timers.xml while something plays and night mode is on; stays for as long as both are true
    back    Kodi has started and the volume is still the one of the night (it was switched off in the middle of a film)
    day     night mode is off and something plays that was seen with it: Kodi remembers the amplification of every film and channel, so it goes back to nothing here (Skin.HasSetting(Night5Was) while there is one)"""
import hashlib, json, os, re, sys, time
import xbmc, xbmcgui, xbmcvfs
import ask62
home, get, vis, call = xbmcgui.Window(10000), xbmc.getInfoLabel, xbmc.getCondVisibility, xbmc.executebuiltin
MORE, LESS = 15, 20          # dB; points of Kodi's volume (100 of them are 60 dB)
LOW, PASS = 'Night5Low', 'Night5Pass'          # what has to be put back: "<the volume before>a<the one of the night>"; the sound that went to the television untouched
WAS, MOST = 'special://profile/addon_data/skin.povil.onyx/night5.json', 400          # what was lifted (never an address: its fingerprint)
NOW = 'Player.HasVideo + Skin.HasSetting(Night5) + String.IsEmpty(Window(home).Property(povil.tr.on))'
DAY = 'Player.HasVideo + !Skin.HasSetting(Night5) + Skin.HasSetting(Night5Was) + String.IsEmpty(Window(home).Property(povil.tr.on))'
mark = lambda address: hashlib.sha1(address.encode('utf8', 'replace')).hexdigest()[:16]


def ask(method, **params):
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(dict(jsonrpc='2.0', id=1, method=method, params=params)))).get('result')
    except (ValueError, AttributeError):
        return None


def volume(v=None):
    if v is not None:
        return ask('Application.SetVolume', volume=max(0, min(100, int(v))))
    v = (ask('Application.GetProperties', properties=['volume']) or {}).get('volume')
    return v if isinstance(v, int) else None


def lifted(address=None, before=None):
    """What was lifted, and from how many dB: {fingerprint: dB}. With an address: it is noted (once: what it had before the first night), or crossed out."""
    p, d = xbmcvfs.translatePath(WAS), {}
    try:
        with open(p, encoding='utf8') as f:
            d = {k: int(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    m = mark(address) if address else ''
    if not m or (m in d) == (before is not None):
        return d
    if before is None:
        d.pop(m)
    else:
        d[m] = int(before)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + '.new', 'w', encoding='utf8') as f:
            json.dump(dict(list(d.items())[-MOST:]), f)
        os.replace(p + '.new', p)
    except OSError:
        return d
    call('Skin.SetBool(Night5Was)' if d else 'Skin.Reset(Night5Was)')
    return d


def number():
    """What Kodi's own slider says now (it opens with every step; the skin does not show it meanwhile)."""
    if not vis('Window.IsActive(sliderdialog)'):
        return None
    try:
        w = xbmcgui.Window(10145)          # (held: a control forgets what it is when its window's object goes)
        return round(w.getControl(11).getFloat(), 1)
    except (RuntimeError, AttributeError, TypeError):
        return None


def lift(want, mon, tell=lambda before: None):
    """The amplification of the film that plays goes to so many dB, whatever it was: a step first, to hear from Kodi where it stands (tell: and where it stood)."""
    if vis('Player.Passthrough'):
        return False
    def step(up):
        call('Action(VolAmp%s)' % ('Up' if up else 'Down'), True)
    step(want > 0)
    for k in range(5):
        mon.waitForAbort(.2)          # (the slider opens with the number it had the last time: only then with its own)
        at = number()
        if at is None:          # (it does not say: down to nothing first, from there it is known)
            for _ in range(60):
                step(False)
            at = 0.
        if not k:
            tell(max(0, int(round(at)) - 1) if want > 0 else 0)
        n = int(abs(want - at) + .5)
        if not n:
            break
        for _ in range(n):
            step(want > at)
            mon.waitForAbort(.02)
    end = number()
    xbmc.log('[Onyx] night: %s dB' % (end if end is not None else '?'), xbmc.LOGINFO)
    call('Dialog.Close(sliderdialog,true)')
    return end is None or abs(end - want) < .6


def quiet(work):
    home.setProperty('five.night', '1')          # (neither the slider nor the volume bar is shown)
    try:
        return work()
    finally:
        xbmc.sleep(250)
        home.clearProperty('five.night')


def back():
    """The volume as it was; whoever changed it during the film keeps the change, but it never gets louder than it was before."""
    m, was = re.match(r'(\d+)a(\d+)$', get('Skin.String(%s)' % LOW)), get('Skin.String(%s)' % PASS)
    if m:
        call('Skin.Reset(%s)' % LOW, True)
        before, night, v = int(m[1]), int(m[2]), volume()
        if v is not None and v < before:
            quiet(lambda: volume(min(before, v + before - night)))
    if was:
        call('Skin.Reset(%s)' % PASS, True)
        ask('Settings.SetSettingValue', setting='audiooutput.passthrough', value=True)


def film():
    mon = xbmc.Monitor()
    if home.getProperty('five.nightrun'):
        return False
    home.setProperty('five.nightrun', '1')
    on = lambda: vis(NOW) and not home.getProperty('five.quit')
    was, told = None, False
    try:
        if not get('Skin.String(%s)' % LOW):
            v = volume()
            if v:
                call('Skin.SetString(%s,%da%d)' % (LOW, v, max(1, v - LESS)), True)
                quiet(lambda: volume(max(1, v - LESS)))
        while on() and not mon.abortRequested():
            now = get('Player.FilenameAndPath')
            if now and now != was and get('Player.Time') and not vis('Player.Caching'):
                if vis('Player.Passthrough'):          # (sound that goes to the television as it is cannot be changed: for the night Kodi opens it itself)
                    if not get('Skin.String(%s)' % PASS):
                        call('Skin.SetString(%s,1)' % PASS)
                        ask('Settings.SetSettingValue', setting='audiooutput.passthrough', value=False)
                    for _ in range(30):
                        if mon.waitForAbort(.1) or not vis('Player.Passthrough'):
                            break
                ok = quiet(lambda: lift(MORE, mon, lambda before: lifted(now, before)))
                was = now
                if not told:
                    told = True
                    xbmcgui.Dialog().notification('מצב לילה', 'הדיבור חזק, הפיצוצים חלשים' if ok else 'הסאונד הזה עובר ישר לטלוויזיה, אי אפשר לשנות אותו', 'special://skin/media/povil/five/t/moon_s.png', 3500, False)
            mon.waitForAbort(.7)
        if vis('Player.HasVideo') and not home.getProperty('five.quit'):          # it was switched off while the film goes on
            now = get('Player.FilenameAndPath')
            if quiet(lambda: lift(lifted().get(mark(now), 0), mon)):
                lifted(now)
            xbmcgui.Dialog().notification('מצב לילה', 'כבוי', 'special://skin/media/povil/five/t/moon_s.png', 2000, False)
    finally:
        if not home.getProperty('five.quit'):          # (Kodi is closing: it may have written down its settings already. All of it is put back at the next start)
            back()
        home.clearProperty('five.nightrun')
    return True


def day():
    """Something that was lifted plays with night mode off."""
    mon = xbmc.Monitor()
    if home.getProperty('five.nightrun'):
        return False
    home.setProperty('five.nightrun', '1')
    try:
        done = None
        while vis(DAY) and not home.getProperty('five.quit') and not mon.waitForAbort(.7):
            now = get('Player.FilenameAndPath')
            if now and now != done and get('Player.Time') and not vis('Player.Caching'):
                done, d = now, lifted()
                if mark(now) in d and quiet(lambda: lift(d[mark(now)], mon)):
                    lifted(now)
    finally:
        home.clearProperty('five.nightrun')
    return True


def go():
    """By night or by day, for as long as something plays: the button may be pressed at any moment. One script at a time, whoever comes second goes."""
    while not home.getProperty('five.quit') and (film() if vis(NOW) else vis(DAY) and day()):
        pass


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else ''
    if what == 'back' and not home.getProperty('five.nightrun'):
        back()
    elif what in ('film', 'day'):
        go()
