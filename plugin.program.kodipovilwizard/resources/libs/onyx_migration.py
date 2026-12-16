"""Move a loaded preview profile to the unified Onyx, leaving other profiles alone."""
import json
import os
import xml.etree.ElementTree as ET

import xbmc
import xbmcgui
import xbmcvfs

from resources.libs import build_skin, skin_retirement as retirement

PREVIEW = 'skin.povil.onyx2'
ONYX = 'skin.povil.onyx'


def _ready(addons):
    folder = os.path.join(addons, ONYX)
    try:
        root = ET.parse(os.path.join(folder, 'addon.xml')).getroot()
        return (root.get('id') == ONYX and
                tuple(map(int, root.get('version', '').split('.'))) >= (2, 0, 1) and
                os.path.isfile(os.path.join(folder, 'scripts', 'onyx21.py')))
    except (OSError, ValueError, ET.ParseError):
        return False


def _preferences(active):
    """Validate all inputs first. The old preview stays usable as a fallback."""
    base = os.path.join(active, 'addon_data')
    changes = []
    for name in ('settings.xml', 'recaps.json', 'charts.json'):
        src = os.path.join(base, PREVIEW, name)
        dst = os.path.join(base, ONYX, name)
        if not os.path.isfile(src):
            continue
        for path in (src, dst):
            if os.path.realpath(path) != path:
                raise ValueError('unexpected skin data location')
        with open(src, 'rb') as f:
            data = f.read()
        if name == 'settings.xml':
            data = data.replace(PREVIEW.encode(), ONYX.encode())
            if ET.fromstring(data).tag != 'settings':
                raise ValueError('unexpected skin settings')
        else:
            try:
                json.loads(data)
            except ValueError:
                continue
        previous = None
        if os.path.exists(dst):
            with open(dst, 'rb') as f:
                previous = f.read()
        if previous != data:
            changes.append((dst, previous, data))
    return changes


def move(monitor, active, addons):
    window = xbmcgui.Window(10000)

    def quiet():
        return (xbmc.getSkinDir() == PREVIEW and
                active == os.path.realpath(xbmcvfs.translatePath('special://profile/')) and
                xbmc.getCondVisibility('Window.IsActive(home)') and
                not xbmc.getCondVisibility('Player.HasMedia | System.HasModalDialog'))

    if retirement._wait(monitor, lambda: window.getProperty('kodipovil_startup_repairs_done'),
                        0, 300) is None or retirement._wait(monitor, quiet, 6, 1800) is not True:
        return False
    if not _ready(addons):
        from resources.libs import wizard
        if not wizard.ensure_onyx_installed() or not _ready(addons):
            return False
    if not quiet() or not build_skin.enable_skin(ONYX):
        return False
    written = []
    try:
        for path, previous, data in _preferences(active):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if previous is not None and not os.path.lexists(path + '.before-onyx2'):
                retirement._atomic(path + '.before-onyx2', previous)
            retirement._atomic(path, data)
            written.append((path, previous))
        if not quiet() or monitor.abortRequested():
            return False
        build_skin.switch(ONYX)
        return xbmc.getSkinDir() == ONYX
    finally:
        if xbmc.getSkinDir() != ONYX:
            for path, previous in reversed(written):
                if previous is not None:
                    retirement._atomic(path, previous)
                elif os.path.isfile(path):
                    os.unlink(path)
