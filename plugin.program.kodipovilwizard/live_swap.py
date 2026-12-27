# -*- coding: utf-8 -*-
"""The moment of a live update in the Kodi 22 app: checked add-ons change places while Kodi goes on running.

RunScript(<a copy of this file>, <plan.json>), written and started by resources/libs/live_update.py. It runs from a copy in
the Wizard's data folder, beside copies of staged_addon_install.py and loaded_skin.py and as nobody's add-on, because the
Wizard itself may be one of those replaced. The plan stays on the disk until everything runs again: a swap that was cut off
(a power cut) is put right by heal(), which the Wizard calls at its start and Onyx's home calls when no Wizard started."""
import json
import os
import sys
import time

WIZARD = 'plugin.program.kodipovilwizard'
SUBTITLES = 'service.subtitles.kodipovilai'


def rpc(method, **params):
    import xbmc
    return json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))


def details(ident):
    return (rpc('Addons.GetAddonDetails', addonid=ident, properties=['version', 'enabled', 'path'])
            .get('result') or {}).get('addon') or {}


def switch(ident, on):
    return 'error' not in rpc('Addons.SetAddonEnabled', addonid=ident, enabled=on)


def save(path, plan):
    with open(path + '.tmp', 'w', encoding='utf-8') as out:
        json.dump(plan, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(path + '.tmp', path)


def heal(path):
    """After a swap that was cut off: what it had stopped is started again. Returns those."""
    try:
        with open(path, encoding='utf-8') as source:
            plan = json.load(source)
        if plan.get('pid') == os.getpid():
            return []                   # it is going on right now
    except (OSError, ValueError):
        return []
    back = [i for i in reversed(plan.get('stopped') or []) if details(i).get('enabled') is False and switch(i, True)]
    os.remove(path)
    return back


def swap(path, monitor, staged, loaded_skin):
    import xbmc
    import xbmcvfs
    with open(path, encoding='utf-8') as source:
        plan = json.load(source)
    began, home = time.time(), xbmcvfs.translatePath('special://home/addons/')
    goods = {a['id']: a for a in plan['addons']}
    skin = xbmc.getSkinDir() if xbmc.getSkinDir() in goods else None
    # the Wizard last, so that it stands as long as it can, and first on the way back
    order = sorted(goods, key=lambda i: (i == WIZARD, i == SUBTITLES, i))
    stop = sorted(set(order) | set(plan.get('restart') or ()), key=lambda i: (i == WIZARD, i == SUBTITLES, i))
    plan.update(pid=os.getpid(), stopped=[i for i in stop if i != skin and details(i).get('enabled')])
    save(path, plan)                    # before anything stops
    times, done, refused = {}, [], {}
    unloaded = False
    try:
        for ident in plan['stopped']:
            t = time.time()
            switch(ident, False)
            times[ident] = round(time.time() - t, 2)
        # Windows keeps the texture file of the skin on the screen open: its folder moves only once the skin is put away
        unloaded = bool(skin and loaded_skin.windows() and os.path.isdir(os.path.join(home, skin)))
        if unloaded:
            xbmc.executebuiltin('UnloadSkin()', True)
        for ident in order:
            for turn in range(10):
                try:
                    staged.activate_prepared(home, ident, goods[ident]['version'], goods[ident]['sha256'])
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
        for ident in reversed(plan['stopped']):
            switch(ident, True)
        if unloaded:
            loaded_skin.load(skin)
        elif skin in done:
            xbmc.executebuiltin('ReloadSkin()')
        os.remove(path)
    return {'done': done, 'refused': {i: why for i, why in refused.items() if i not in done},
            'stopping': times, 'seconds': round(time.time() - began, 2)}


def main(path):
    import xbmc
    import xbmcgui
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import loaded_skin
    import staged_addon_install
    report = {'done': [], 'refused': {'': 'not started'}}
    try:
        report = swap(path, xbmc.Monitor(), staged_addon_install, loaded_skin)
    finally:
        xbmc.log('[LiveUpdate] %s' % json.dumps(report), xbmc.LOGINFO)
        xbmcgui.Window(10000).setProperty('povil.live.report', json.dumps(report))


if __name__ == '__main__':
    main(sys.argv[1])
