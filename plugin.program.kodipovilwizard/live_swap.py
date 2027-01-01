# -*- coding: utf-8 -*-
"""The moment of a live update in the Kodi 22 app: checked add-ons change places while Kodi goes on running.

RunScript(<a copy of this file>, <plan.json>), written and started by resources/libs/live_update.py. It runs from a copy in
the Wizard's data folder, beside copies of the three modules it needs and as nobody's add-on, because the
Wizard itself may be one of those replaced. The plan stays on the disk until everything runs again: a swap that was cut off
(a power cut) is put right by heal(), which the Wizard calls at its start and the home screen of every skin of the build
calls through profile_bootstrap.py, because the Wizard may be what was left switched off."""
import json
import os
import sys
import time

WIZARD = 'plugin.program.kodipovilwizard'
SUBTITLES = 'service.subtitles.kodipovilai'
GOING = 'povil.live.on'         # of the home window, so it ends together with Kodi, while a plan on the disk does not


def rpc(method, **params):
    import xbmc
    return json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))


def details(ident):
    return (rpc('Addons.GetAddonDetails', addonid=ident, properties=['version', 'enabled', 'path'])
            .get('result') or {}).get('addon') or {}


def switch(ident, on):
    import xbmc
    xbmc.getCondVisibility('true')      # answered when nobody is just leaving the profile: see kodi_command.may_switch()
    return 'error' not in rpc('Addons.SetAddonEnabled', addonid=ident, enabled=on)


def dialog():
    """The question whether somebody has a window open. Onyx's big clock (6199 is its only control that can be chosen) is
    nobody's: it comes by itself when home has been left alone for a while, and that is the best moment there is."""
    import xbmc
    return '[System.HasActiveModalDialog + !Control.HasFocus(6199)]' if xbmc.getSkinDir() == 'skin.povil.onyx' else 'System.HasActiveModalDialog'


def looking(asked=False):
    """Was a title picked that still looks for its sources? For some seconds nothing else on the screen says so (pov_play_guard.py takes its mark
    away when the search is over). asked: whoever wants the update now is not kept waiting by a bar in the corner."""
    import xbmc
    try:
        picked = 0 <= time.time() - float(home().getProperty('povil.play.started') or 0) < 60
    except ValueError:
        picked = False
    return picked or not asked and bool(xbmc.getCondVisibility('Window.IsActive(extendedprogressdialog)'))


def save(path, plan):
    with open(path + '.tmp', 'w', encoding='utf-8') as out:
        json.dump(plan, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(path + '.tmp', path)


def home():
    import xbmcgui
    return xbmcgui.Window(10000)


def viewer():
    import xbmcvfs
    return xbmcvfs.translatePath('special://profile/')


def heal(path):
    """After a swap that was cut off: what it had stopped is started again. Returns those."""
    if home().getProperty(GOING):
        return []                       # it is going on right now
    try:
        with open(path, encoding='utf-8') as source:
            plan = json.load(source)
    except (OSError, ValueError):
        return []
    back = [i for i in reversed(plan.get('stopped') or []) if details(i).get('enabled') is False and switch(i, True)]
    finish(path, plan)
    return back


def finish(path, plan):
    """The plan leaves the disk when everything it had stopped runs again; until then the next start goes on with it, ten
    times at most (what cannot start any more, or was switched off by the viewer since, is left alone)."""
    left = [i for i in plan.get('stopped') or [] if details(i).get('enabled') is False]
    tries = plan.get('tries', 0) + 1
    if left and tries < 10:
        return save(path, dict(plan, stopped=left, tries=tries))
    try:
        os.remove(path)
    except FileNotFoundError:           # (the Wizard's start and the home screen may both have looked)
        pass


def put_the_clock_away(command, monitor):
    """The window of Onyx's clock belongs to a script that waits for its end, and Kodi taking the skin away does not tell
    it: the clock would never come again. So it is closed as with the remote, and stays away until the skin is back."""
    import xbmc
    if not xbmc.getCondVisibility('Control.HasFocus(6199)'):
        return False
    command.finish('Action(Back)', 5)
    for _ in range(60):
        if not home().getProperty('inf.rest'):
            break
        if monitor.waitForAbort(.05):
            break
    home().setProperty('inf.rest', '1')
    return True


def swap(path, monitor, staged, loaded_skin, command):
    import xbmc
    import xbmcvfs
    with open(path, encoding='utf-8') as source:
        plan = json.load(source)
    if looking(plan.get('asked')) or xbmc.getCondVisibility('Player.HasMedia | ' + dialog() + ('' if plan.get('asked') else ' | !System.IdleTime(3)')):      # (they pressed OK while this began)
        os.remove(path)
        return {'done': [], 'refused': {'': 'somebody began something'}, 'later': True}
    began, folder, whose = time.time(), xbmcvfs.translatePath('special://home/addons/'), viewer()
    goods = {a['id']: a for a in plan['addons']}
    skin = xbmc.getSkinDir() if xbmc.getSkinDir() in goods else None
    # the Wizard last, so that it stands as long as it can, and first on the way back
    order = sorted(goods, key=lambda i: (i == WIZARD, i == SUBTITLES, i))
    stop = sorted(set(order) | set(plan.get('restart') or ()), key=lambda i: (i == WIZARD, i == SUBTITLES, i))
    plan.update(stopped=[i for i in stop if i != skin and details(i).get('enabled')])
    save(path, plan)                    # before anything stops
    times, done, refused = {}, [], {}
    unloaded = clock = False
    try:
        clock = bool(skin) and put_the_clock_away(command, monitor)
        for ident in plan['stopped']:
            t = time.time()
            switch(ident, False)
            times[ident] = round(time.time() - t, 2)
        # Windows keeps the texture file of the skin on the screen open: its folder moves only once the skin is put away
        unloaded = bool(skin and loaded_skin.windows() and os.path.isdir(os.path.join(folder, skin)))
        if unloaded:
            command.finish('UnloadSkin()')
        for ident in order:
            for turn in range(10):
                try:
                    staged.activate_prepared(folder, ident, goods[ident]['version'], goods[ident]['sha256'])
                    done.append(ident)
                    break
                except PermissionError as error:        # a scanner, or Kodi letting go of the file
                    refused[ident] = str(error)
                    if monitor.waitForAbort(.3):
                        break
                except Exception as error:
                    refused[ident] = '%s: %s' % (type(error).__name__, error)
                    break
        xbmc.executebuiltin('UpdateLocalAddons')
        for ident in done:
            for _ in range(200):
                if details(ident).get('version') == goods[ident].get('stands', goods[ident]['version']) or monitor.waitForAbort(.05):
                    break
    finally:
        # What is switched on and off belongs to a profile. Another one by now: this one's plan waits for its next start
        same = viewer() == whose
        for ident in reversed(plan['stopped'] if same else []):
            switch(ident, True)
        if unloaded:
            loaded_skin.load(skin)
        elif skin in done:
            xbmc.executebuiltin('ReloadSkin()')
        if clock:                       # handed to Kodi behind the skin: before that the old home could open it once more
            xbmc.executebuiltin('ClearProperty(inf.rest,home)')
        if same:
            finish(path, plan)
    return {'done': done, 'refused': {i: why for i, why in refused.items() if i not in done},
            'stopping': times, 'seconds': round(time.time() - began, 2)}


def main(path):
    import xbmc
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import kodi_command
    import loaded_skin
    import staged_addon_install
    report = {'done': [], 'refused': {'': 'not started'}}
    home().setProperty(GOING, 'going')
    try:
        report = swap(path, xbmc.Monitor(), staged_addon_install, loaded_skin, kodi_command)
    finally:
        xbmc.log('[LiveUpdate] %s' % json.dumps(report), xbmc.LOGINFO)
        home().setProperty('povil.live.report', json.dumps(report))
        home().clearProperty(GOING)


if __name__ == '__main__':
    main(sys.argv[1])
