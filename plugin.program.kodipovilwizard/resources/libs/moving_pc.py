# -*- coding: utf-8 -*-
"""Windows: what moving_talk.py needs to know about this system. The installer of the Kodi 22 app copies the build of Kodi 21 when the app is
new here, and only then. Whoever said no, or whose older build it took (a computer may have several, and installers up to number 13 took
the first one they found), or who had opened the app before, stood there without accounts and had no way to them but a new installation
(a viewer, 1 Jan 2027). So the app looks by itself, as it does on Android: the line in the Wizard's menu brings everything at any time, and when
the accounts are connected there and not here it asks, once.

Windows lets nobody rename a folder while a program has a file in it open. So the copy is laid out beside what is here, Kodi closes, and a few
lines of Windows' own command language wait for its end, exchange the two folders by their names and open Kodi again."""
import os
import re
import subprocess
import time

import xbmc
import xbmcvfs

from resources.libs import moving, own_folder

ELSEWHERE = 'POVIL_OLD_BUILDS'      # in the surroundings: look only in these folders (for tests: a computer's real builds are not theirs)
STORE = ('Packages', 'XBMCFoundation.Kodi_4n2hpmxwrvr6p')
SETTINGS = 'userdata/addon_data/%s/settings.xml'
# Where each of them keeps what it got when somebody connected a service
ACCOUNTS = {
    'plugin.video.pov': {'debrid': ('rd.token', 'pm.token', 'ad.token', 'tb.token', 'oc.token'), 'mdblist': ('mdblist.token',),
                         'trakt': ('trakt.token',), 'tmdb': ('tmdb.account_id',)},
    'script.module.acctmgr': {'debrid': ('realdebrid.token', 'premiumize.token', 'alldebrid.token', 'torbox.token', 'offcloud.token'),
                              'mdblist': ('mdblist.token', 'mdblist.apikey'), 'trakt': ('trakt.token',)},
    'plugin.video.umbrella': {'debrid': ('realdebridtoken', 'premiumizetoken', 'alldebridtoken', 'torboxtoken', 'offcloudtoken', 'easydebridtoken'),
                              'mdblist': ('mdblist.token',), 'trakt': ('trakt.user.token',)},
}
_NOTHING = ('', '0', 'none', 'false', 'empty_setting')
_SETTING = re.compile(r'<setting id="([^"]+)"[^>]*>([^<]*)</setting>')

# What runs when Kodi has ended. Every name comes from the surroundings, so a folder with Hebrew letters or an "&" in it is no harm. An .exe that
# runs cannot be opened for writing: that says when Kodi is gone (nothing is written). Each step may be refused for a moment (a virus scanner).
# Somebody who opens Kodi again before the exchange gets a second one of these that waits: "busy", open for writing, lets one of them work, and
# who finds no copy any more leaves. ("move" puts a folder INTO one that is there already, and calls it done: so it is asked for each time.)
LINES = r'''@echo off
setlocal DisableDelayedExpansion
cd /d "%POVIL_HOME%" || exit /b 1
set /a n=0
:runs
if not exist "moving\new\userdata\" exit /b 0
set /a n+=1
if %n% gtr 120 goto open
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
2>nul (>>"%POVIL_APP%\kodi.exe" echo off) || goto runs
2>nul (9>"moving\busy" call :exchange) || exit /b 0
:open
start "" /d "%POVIL_APP%" "%POVIL_APP%\kodi.exe" -p
exit /b 0
:exchange
if not exist "moving\new\userdata\" exit /b 1
set /a n=0
:aside
if not exist "userdata\" goto lay
move "userdata" "%POVIL_ASIDE%" >nul 2>nul && goto lay
set /a n+=1
if %n% gtr 30 exit /b 0
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
goto aside
:lay
set /a n=0
:again
if exist "userdata\" exit /b 0
move "moving\new\userdata" "userdata" >nul 2>nul && exit /b 0
set /a n+=1
if %n% leq 30 "%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul & goto again
if not exist "userdata\" move "%POVIL_ASIDE%" "userdata" >nul 2>nul
exit /b 0
'''


def here():
    return bool(xbmc.getCondVisibility('System.Platform.Windows'))


def _home():
    return os.path.normpath(xbmcvfs.translatePath('special://home/'))


def _places():
    """Where a Kodi keeps its things on this computer (the installer looks in the same places, windows.nsi)."""
    given = os.environ.get(ELSEWHERE)
    if given is not None:
        return [folder for folder in given.split(os.pathsep) if folder]
    look = []
    programs = os.environ.get('ProgramW6432') or os.environ.get('ProgramFiles')
    if programs:
        look.append(os.path.join(programs, 'Kodi POV IL', 'portable_data'))
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Kodi', 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            look.append(os.path.join(winreg.QueryValueEx(key, 'InstallLocation')[0], 'portable_data'))
    except (ImportError, OSError):
        pass
    if os.environ.get('APPDATA'):
        look.append(os.path.join(os.environ['APPDATA'], 'Kodi'))
    if os.environ.get('LOCALAPPDATA'):
        store = os.path.join(os.environ['LOCALAPPDATA'], *STORE)
        look += [os.path.join(store, 'LocalCache', 'Roaming', 'Kodi'), os.path.join(store, 'LocalState')]
    return look


def builds():
    """[(when it was closed, its folder)], the one that was closed last first: Kodi writes its settings whenever it closes."""
    found, seen = [], {os.path.normcase(os.path.realpath(_home()))}
    for home in _places():
        try:
            real = os.path.normcase(os.path.realpath(home))
            if real not in seen and moving.is_build(home):
                found.append((os.path.getmtime(os.path.join(home, 'userdata', 'guisettings.xml')), os.path.normpath(home)))
            seen.add(real)
        except OSError:
            pass
    return sorted(found, reverse=True)


def connected(home):
    """The kinds of services that are connected in this Kodi: some of debrid, mdblist, trakt, tmdb. (Nothing but that leaves this function.)"""
    kinds = set()
    for ident, names in ACCOUNTS.items():
        try:
            with open(os.path.join(home, *(SETTINGS % ident).split('/')), encoding='utf-8', errors='replace') as source:
                has = {name for name, value in _SETTING.findall(source.read()) if value.strip().lower() not in _NOTHING}
        except OSError:
            continue
        kinds |= {kind for kind, which in names.items() if has.intersection(which)}
    return kinds


def waits_there():
    """The build whose accounts are connected while here they are not, or None: what the app asks about by itself."""
    own = connected(_home())
    if 'debrid' in own:
        return None
    for closed, home in builds():
        there = connected(home)
        if 'debrid' in there or there and not own:
            return closed, home
    return None


def day(closed):
    at = time.localtime(closed)
    return '%d.%d.%d' % (at.tm_mday, at.tm_mon, at.tm_year)


def exchange(home):
    """Starts what waits for the end of this Kodi. It has to be there before Kodi is told to close."""
    moving.beside(home)
    script = os.path.join(home, 'moving', 'exchange.cmd')
    lines = LINES.replace('\n', '\r\n').encode('ascii')
    if not os.path.isfile(script) or open(script, 'rb').read() != lines:        # (cmd reads it while it works: never under one that waits)
        with open(script, 'wb') as out:
            out.write(lines)
    shell = os.path.join(os.environ.get('SystemRoot') or r'C:\Windows', 'System32', 'cmd.exe')
    names = own_folder.surroundings(POVIL_HOME=home, POVIL_APP=os.path.dirname(own_folder.program()), POVIL_ASIDE=moving.aside(home))
    waits = subprocess.Popen('"%s" /d /c "moving\\exchange.cmd"' % shell, cwd=home, env=names, close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000 | 0x00000200)      # (no window, on its own)
    try:
        raise OSError('it ended at once: %s' % waits.wait(1.5))
    except subprocess.TimeoutExpired:
        pass
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)       # (the Kodi that opens then may come before the other windows)
    except (ImportError, AttributeError, OSError):
        pass
