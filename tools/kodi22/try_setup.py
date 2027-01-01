"""Tries the Windows installer of the Kodi 22 app the way a person uses it, on a computer that has nothing of ours:
install (no to the question about the old build), open, install over it, remove and keep the viewer's things, install
without a window, remove everything, move an old build in, and one that stands in an ordinary Kodi.

    python -X utf8 try_setup.py <Kodi-POV-IL-22.0-povil.N-Setup.exe>

Windows only, nothing but Python's own library. It refuses to start where somebody has the build or a Kodi. In the end nothing of it
is left on the computer; when it stops with an error at the first thing that is not as it should be, the app stays there.
Anybody can read what it prints: never a line of Kodi's log."""
import contextlib
import ctypes
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import winreg
from ctypes import wintypes
from pathlib import Path

APP = 'Kodi POV IL 22'
KEY, LISTED = r'Software\KodiPOVIL22', r'Software\Microsoft\Windows\CurrentVersion\Uninstall\KodiPOVIL22'
YES, NO, CLOSE, DETAILS = 6, 7, 1, 1027          # the numbers of the buttons (only the window with the progress has the last one)
HOME, PICKER = 10000, 12999          # Kodi's windows
POV, PAGE = 'plugin.video.pov', 'Window.IsActive(extras.xml)'          # (and POV's page of a film)
READY = 'Window(home).Property(inf.seen)'
FILM = 'הסרט ששמרתי'          # a shortcut of the made-up viewer in the old build
SEEN = 'הסרט שראיתי'          # and a film they have seen
BEGAN = time.time()
STRANGE = {}          # when a window was first seen that is neither a question nor the progress

user = ctypes.WinDLL('user32')
EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user.EnumWindows.argtypes = EACH, wintypes.LPARAM
user.EnumChildWindows.argtypes = wintypes.HWND, EACH, wintypes.LPARAM
for name in ('GetWindowTextW', 'GetClassNameW'):
    getattr(user, name).argtypes = wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
user.GetDlgCtrlID.argtypes = user.IsWindowVisible.argtypes = user.IsWindowEnabled.argtypes = (wintypes.HWND,)
user.GetWindowLongW.argtypes = wintypes.HWND, ctypes.c_int
user.PostMessageW.argtypes = wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM


def say(*what):
    print('%6.1f ' % (time.time() - BEGAN), *what, flush=True)


def need(good, what):
    if not good:
        raise SystemExit('::error::' + what)


def warn(good, what):
    if not good:
        print('::warning::' + what, flush=True)


# --- what stands on the screen

def text(window, ask=user.GetWindowTextW):
    room = ctypes.create_unicode_buffer(1000)
    ask(window, room, 1000)
    return room.value


def within(ask, *first):
    found = []
    ask(*first, EACH(lambda window, _: found.append(window) or True), 0)
    return found


def dialogs():
    """(window, title, its words, {number: button}) of every dialog in front of the person."""
    for window in within(user.EnumWindows):
        if user.IsWindowVisible(window) and text(window, user.GetClassNameW) == '#32770':
            inside = [(kid, text(kid, user.GetClassNameW), text(kid)) for kid in within(user.EnumChildWindows, window)]
            yield (window, text(window), ' '.join(words for _, kind, words in inside if kind == 'Static'),
                   {user.GetDlgCtrlID(kid): kid for kid, kind, _ in inside if kind == 'Button'})


def press(window, button, number):
    user.PostMessageW(window, 0x111, number, button)          # WM_COMMAND


def look(answer, asked):
    """Answers a question; stops at any other message; closes the last page."""
    for window, title, words, buttons in dialogs():
        if window in asked or APP not in title:
            continue
        if {YES, NO} <= set(buttons):
            asked[window] = words
            say('it asks:', words)
            need(answer not in (None, []), 'Nobody expected a question here')
            warn(user.GetWindowLongW(window, -20) & 0x400000, 'The question is not written from right to left')
            now = answer.pop(0) if isinstance(answer, list) else answer
            press(window, buttons[now], now)
        elif DETAILS not in buttons:          # (a window that is just closing has lost its buttons already)
            need(time.time() - STRANGE.setdefault(window, time.time()) < 3, 'It says: ' + words)
        elif user.IsWindowEnabled(buttons[CLOSE]):
            press(window, buttons[CLOSE], CLOSE)


# --- programs, the registry, files

def start(command, folder):
    return subprocess.Popen(command, cwd=folder)


def running(name):
    told = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace').stdout
    return [int(number) for number in re.findall(r'(?m)^"%s","(\d+)"' % re.escape(name), told)]


def value(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as opened:
            return winreg.QueryValueEx(opened, name)[0]
    except OSError:
        return None


def files(folder):
    return {str(path.relative_to(folder)): path.stat().st_size for path in folder.rglob('*') if path.is_file()}


def shortcuts():
    desktop = subprocess.run(['powershell', '-NoProfile', '-Command', "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True).stdout.strip()
    menu = Path(os.environ['APPDATA'], 'Microsoft/Windows/Start Menu/Programs')
    return [(place / (APP + '.lnk')).is_file() for place in (Path(desktop), menu)]


def shell(*lines):
    return subprocess.run(['powershell', '-NoProfile', '-Command', '; '.join(lines)], capture_output=True, text=True).stdout.strip()


def shortcut(path, program):
    shell("$made = (New-Object -ComObject WScript.Shell).CreateShortcut('%s')" % path, "$made.TargetPath = '%s'" % program, '$made.Save()')


def handed_on(path):
    return shell("(New-Object -ComObject WScript.Shell).CreateShortcut('%s').Arguments" % path)


# --- the installer, its remover, and Kodi

def install(setup, *options, answer=None, over=None):
    """over: the folder of a build that is open when the installer starts. It is closed a little later, and nobody comes back to the installer."""
    asked, began, leave = {}, time.time(), time.time() + 6
    many = len(answer) if isinstance(answer, list) else answer is not None
    program = start('"%s"%s' % (setup, ''.join(' ' + option for option in options)), str(setup.parent))
    while program.poll() is None:
        need(time.time() - began < 600, 'The installer does not come to an end')
        look(answer, asked)
        if over and time.time() > leave:
            here = running('kodi.exe')
            need(not here or (over / 'system/rest.txt').exists(), 'The installer did not wait for Kodi to close')
            if here:
                rpc('Application.Quit')
            over, leave = here and over, time.time() + 4          # (once more, should Kodi not have heard it)
        time.sleep(.1)
    need(program.poll() == 0, 'The installer ended with %s' % program.poll())
    need(len(asked) == many, 'The installer asked %d questions' % len(asked))
    say('installed in %.0f s' % (time.time() - began), *options)


def remove(folder, *options, answer=None):
    asked, began = {}, time.time()
    start('"%s"%s' % (folder / 'uninstall.exe', ''.join(' ' + option for option in options)), str(folder.parent))
    while value(LISTED, 'DisplayName') or any(APP in d[1] for d in dialogs()):          # (the last thing it takes away)
        need(time.time() - began < 300, 'It still stands in the list of programs')
        look(answer, asked)
        time.sleep(.1)
    need(not (folder / 'system').exists() and not (folder / 'uninstall.exe').exists(), 'The app is still there')
    need(shortcuts() == [False, False], 'A shortcut stayed behind')
    say('removed in %.0f s' % (time.time() - began), *options)


def rpc(method, **given):
    with contextlib.suppress(OSError), socket.create_connection(('127.0.0.1', 9090), .5) as line:
        line.settimeout(5)
        line.sendall(json.dumps({'jsonrpc': '2.0', 'id': 9, 'method': method, 'params': given}).encode())
        heard = b''
        while True:
            more = line.recv(65536)
            if not more:
                return None
            heard += more
            words = heard.decode('utf-8', 'ignore')
            with contextlib.suppress(ValueError):          # (Kodi's own news stand in the same line, and half an answer is none)
                return json.JSONDecoder().raw_decode(words, words.index('{"id":9'))[0].get('result')


def open_ports(number):
    """What this program would take calls on from other computers."""
    told = subprocess.run(['netstat', '-ano'], capture_output=True, text=True, errors='replace').stdout
    for words in map(str.split, told.splitlines()):
        if len(words) > 3 and words[-1] == str(number) and (words[0] == 'UDP' or words[2] in ('0.0.0.0:0', '[::]:0')):
            if not words[1].startswith(('127.', '[::1]')):
                yield words[0] + ' ' + words[1]


def opened(number):
    """(a place for whoever tries it on a computer of their own)"""
    return number


def where():
    """The number of the window that Kodi shows."""
    return ((rpc('GUI.GetProperties', properties=['currentwindow']) or {}).get('currentwindow') or {}).get('id')


def open_it(folder):
    """The build as the person opens it, until there is something to see."""
    began = time.time()
    start('"%s" -p' % (folder / 'kodi.exe'), str(folder))
    while not (rpc('XBMC.GetInfoLabels', labels=[READY]) or {}).get(READY) and where() != PICKER:
        need(time.time() - began < 120, 'Kodi did not open')
        time.sleep(.3)


def home_again():
    """Back, until nothing lies over the home."""
    for _ in range(8):
        if where() == HOME:
            return
        rpc('Input.Back')
        time.sleep(1)


def a_window():
    """Behind the windows of POV stand its list of sources and with it every film: apps 7 to 9 went out with a home full of films, and none of them
    could be opened (29 Dec 2026)."""
    for _ in range(3):          # (it asks TMDb about the film first)
        home_again()
        rpc('Addons.ExecuteAddon', addonid=POV, params={'mode': 'extras_menu_choice', 'mediatype': 'movie', 'tmdb_id': '603'})
        until = time.time() + 40
        while time.time() < until:
            if (rpc('XBMC.GetInfoBooleans', booleans=[PAGE]) or {}).get(PAGE):          # (its own: a note of the build is a script's window too)
                home_again()
                return True
            time.sleep(.3)
    return False


def kodi(folder, picker=False):
    """The Kodi that the installer opens: its home, a window of POV's, what it opens towards the network, and that it closes."""
    began = time.time()
    while not running('kodi.exe'):
        need(time.time() - began < 30, 'Kodi did not open')
        time.sleep(.1)
    number, ports, films = opened(running('kodi.exe')[0]), set(), 0
    ready, count, answered, version = READY, 'Container(5011).NumItems', 'Window(home).Property(povil.rows.last)', 'System.BuildVersion'
    while True:
        need(time.time() - began < 300, 'The home does not come')
        need(running('kodi.exe') == [number], 'Kodi fell')
        told = rpc('XBMC.GetInfoLabels', labels=[ready, count, answered, version]) or {}
        window = where()
        ports |= set(open_ports(number))
        films = max(films, int(told.get(count) or 0))
        if picker and window == PICKER or told.get(ready) and films:
            break
        if told.get(ready) and told.get(answered) and window not in (None, HOME):
            say('window %s lies over the home: back' % window)          # (the greeting of a new installation: through it nobody can count)
            rpc('Input.Back')
        time.sleep(.3)
    say('%s after %.1f s, %d films in its first row, %s' % ('who is watching' if window == PICKER else 'the home', time.time() - began, films, told.get(version)))
    if window != PICKER:
        need(a_window(), 'No window of POV opens: no film can be watched')
        say('a window of POV opens')
    until = time.time() + 45
    while time.time() < until:          # (its services come after the home)
        need(running('kodi.exe') == [number], 'Kodi fell')
        ports |= set(open_ports(number))
        time.sleep(3)
    need(not ports, 'Other computers can call it: %s' % sorted(ports))
    began = time.time()
    rpc('Application.Quit')
    while running('kodi.exe'):
        need(time.time() - began < 40, 'Kodi does not close')
        time.sleep(.1)
    say('closed in %.1f s' % (time.time() - began))
    warn(time.time() - began < 14, 'Kodi did not close by itself: the app has to end it after 15 s')
    log = (folder / 'portable_data/kodi.log').read_text('utf-8', 'replace')
    fell = re.findall(r"Error Type: <class '([\w.]+)'>", log)
    if fell:
        say('   %d scripts fell: %s, in %s' % (len(fell), sorted(set(fell)), sorted(set(re.findall(r'File "[^"\n]*[\\/]addons[\\/]([\w.-]+)[\\/]', log)))))
    need('XML File for Window is missing' not in log, 'An add-on did not find a window of its own')
    need(not list((folder / 'portable_data').glob('*.dmp')), 'Kodi left the picture of a crash')


def seen(place, film=None):
    """The films that somebody has seen, as POV keeps them (it deletes what it does not know from its folder); `film` is one more."""
    path = place / 'userdata/addon_data/plugin.video.pov/watched.db'
    if film:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.exists():
        return []
    with contextlib.closing(sqlite3.connect(path)) as base, base:
        if film:
            base.execute('CREATE TABLE IF NOT EXISTS watched_status (db_type TEXT, media_id TEXT, season INTEGER, episode INTEGER, '
                         'last_played TEXT, title TEXT, UNIQUE (db_type, media_id, season, episode))')
            base.execute('INSERT OR REPLACE INTO watched_status VALUES (?, ?, ?, ?, ?, ?)', ('movie', '603', '', '', '2026-12-28 12:00:00', film))
        return [title for title, in base.execute('SELECT title FROM watched_status')]


STAYS = 'addons/packages/large.zip', 'cache/large.bin', 'temp/kodi.log', 'kodi_crashlog-21.3.dmp'          # (Kodi makes them again by itself)


MARK = 'userdata/kodipovil.provisioned'          # the Wizard writes it when the whole build is there


def an_old_build(place):
    for name, words in {'userdata/guisettings.xml': '<settings version="2"></settings>', MARK: '1',
                        'userdata/favourites.xml': '<favourites><favourite name="%s">ActivateWindow(10025,&quot;plugin://plugin.video.pov/?mode=mine&quot;,return)</favourite></favourites>' % FILM,
                        'addons/plugin.video.pov/addon.xml': '<addon id="plugin.video.pov" version="99.0.0" name="POV" provider-name="x"></addon>',
                        **dict.fromkeys(STAYS, 'x' * 9)}.items():
        (place / name).parent.mkdir(parents=True, exist_ok=True)
        (place / name).write_text(words, 'utf-8')
    seen(place, SEEN)
    return place


def main(setup):
    folder = Path(os.environ['LOCALAPPDATA'], 'Programs', APP)
    need(not value(KEY, 'Folder') and not value(LISTED, 'DisplayName') and not folder.exists(), 'Somebody has the build on this computer')
    need(str(folder).isascii(), 'The installer takes another folder where the name of the user is not in English')
    need(not running('kodi.exe'), 'A Kodi is open')
    usual = Path(os.environ['APPDATA'], 'Kodi')
    need(not usual.exists(), 'Somebody has a Kodi on this computer')
    data, version = folder / 'portable_data', re.search(r'22\.0-povil\.\d+', setup.name)[0]
    with tempfile.TemporaryDirectory() as room:
        old = an_old_build(Path(room, 'old'))
        before = files(old)

        say('1. A new installation, beside an old build that stays where it is')
        install(setup, '/OLD=%s' % old, answer=NO)
        need(value(LISTED, 'DisplayVersion') == version, 'The list of programs says %s' % value(LISTED, 'DisplayVersion'))
        need(shortcuts() == [True, True], 'A shortcut is missing')
        kodi(folder)
        need(SEEN not in seen(data), 'It took the accounts of the old build without a yes')

        say('2. The same over it, as an update. The build is open, and is closed while the installer waits')
        seen(data, SEEN)
        for rest in ('addons/rest.txt', 'system/rest.txt'):
            (folder / rest).write_text('of the version before', 'utf-8')
        open_it(folder)
        install(setup, '/OLD=%s' % old, over=folder)
        need(SEEN in seen(data), 'An update took the viewer\'s own things')
        need(not list(folder.glob('*/rest.txt')), 'Something of the version before stayed')
        kodi(folder, picker=True)

        say('3. Removed, and the viewer\'s things stay')
        remove(folder, answer=NO)
        need(SEEN in seen(data) and [path.name for path in folder.iterdir()] == ['portable_data'], 'There is more or less than the viewer\'s things')

        say('4. Without a window: nobody is asked and nothing is opened')
        install(setup, '/S', '/OLD=%s' % old)
        time.sleep(3)
        need(SEEN in seen(data) and not running('kodi.exe'), 'It is not as it was, or Kodi is open')

        say('5. Everything is removed')
        remove(folder, answer=YES)
        need(not folder.exists() and value(KEY, 'Folder') is None, 'Something stayed behind')

        say('6. The old build moves in')
        install(setup, '/OLD=%s' % old, answer=YES)
        need(SEEN in seen(data) and not [name for name in STAYS if (data / name).exists()], 'The old build did not move in as it should')
        need(not (data / 'addons/plugin.video.pov').exists(), 'An add-on that the app carries came along from the old build')
        kodi(folder)
        need(SEEN in seen(data), 'What was seen in the old build was lost at the first start')
        need(FILM in (data / 'userdata/favourites.xml').read_text('utf-8'), 'A shortcut of the old build was lost at the first start')
        need(files(old) == before, 'The old build was touched')
        remove(folder, '/S')
        need(SEEN in seen(data), 'Without a question nothing of the viewer\'s may go')
        install(setup, '/S', '/OLD=%s' % old)
        remove(folder, answer=YES)
        need(not folder.exists(), 'Something stayed behind')

        say('7. An ordinary Kodi: asked about only when the build is in it')
        an_old_build(usual)
        (usual / MARK).unlink()
        install(setup)
        kodi(folder)
        need(SEEN not in seen(data), 'It took the accounts of somebody\'s Kodi without a question')
        remove(folder, answer=YES)
        (usual / MARK).write_text('1', 'utf-8')
        before = files(usual)
        install(setup, answer=YES)
        need(SEEN in seen(data), 'The build in an ordinary Kodi did not move in')
        kodi(folder)
        need(files(usual) == before, 'The ordinary Kodi was touched')

        say('8. kodi.exe itself, without what the shortcut hands on: the app opens on its own folder, and shortcuts like that are put right')
        pin = Path(os.environ['APPDATA'], 'Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar/Kodi.lnk')
        pin.parent.mkdir(parents=True, exist_ok=True)
        shortcut(pin, folder / 'kodi.exe')
        need(handed_on(pin) == '', 'The made-up shortcut is another one')
        # Choices that equal the app's own, as Kodi 21 keeps them. Kodi 22 writes "default" beside them, and its file as version 4: Kodi 21 refuses it.
        choices = {'lookandfeel.skin': 'skin.povil.onyx', 'locale.language': 'resource.language.he_il', 'subtitles.fontsize': '52', 'subtitles.bordersize': '25',
                   'videoplayer.adjustrefreshrate': '2'}
        (usual / 'userdata/guisettings.xml').write_text('<settings version="2">%s</settings>' % ''.join('<setting id="%s">%s</setting>' % one for one in choices.items()), 'utf-8')
        noted = usual / 'userdata/addon_data/plugin.program.kodipovilwizard/kodi21_settings.json'
        noted.parent.mkdir(parents=True, exist_ok=True)
        noted.write_text(json.dumps(choices), 'utf-8')
        start('"%s"' % (folder / 'kodi.exe'), str(folder))
        until = time.time() + 30
        while not (usual / 'kodi.log').exists() and time.time() < until:
            time.sleep(.2)
        need((usual / 'kodi.log').exists(), 'It did not open on the ordinary folder: nothing was tried')
        first, until = running('kodi.exe'), time.time() + 60
        while set(running('kodi.exe')) & set(first) and time.time() < until:
            time.sleep(.2)
        need(not set(running('kodi.exe')) & set(first), 'The app stays open on the folder of an ordinary Kodi')
        kodi(folder)
        need(handed_on(pin) == '-p', 'The shortcut still opens it on another folder')
        need(SEEN in seen(data) and SEEN in seen(usual), 'Something of the viewer\'s was lost')
        need(not (usual / 'userdata/kodipovil.inside').exists(), 'The app settled in the folder of an ordinary Kodi')
        now = (usual / 'userdata/guisettings.xml').read_text('utf-8')
        say('the settings of that Kodi: %d, of them at their default %d' % (now.count('<setting id='), now.count('default="true"')))
        need('<settings version="2">' in now, 'Kodi 21 refuses the settings that the app left in its folder')
        for ident, chosen in choices.items():
            need('<setting id="%s">%s</setting>' % (ident, chosen) in now, 'The next Kodi 21 loses what was chosen in it: ' + ident)
        pin.unlink()
        remove(folder, answer=YES)

        say('9. Two old builds: the one that was closed last is asked about first, and after a no the other one')
        earlier = an_old_build(Path(os.environ['LOCALAPPDATA'], 'Packages/XBMCFoundation.Kodi_4n2hpmxwrvr6p/LocalCache/Roaming/Kodi'))
        (earlier / 'userdata/favourites.xml').write_text('<favourites></favourites>', 'utf-8')
        month = time.time() - 30 * 86400
        for place, when in ((earlier, month), (usual, time.time())):
            os.utime(place / 'userdata/guisettings.xml', (when, when))
        install(setup, answer=YES)
        need(FILM in (data / 'userdata/favourites.xml').read_text('utf-8'), 'The one that nobody uses any more came along')
        kodi(folder)
        remove(folder, answer=YES)
        install(setup, answer=[NO, YES])
        need(FILM not in (data / 'userdata/favourites.xml').read_text('utf-8'), 'After a no the other one does not come')
        kodi(folder)
        remove(folder, answer=YES)
        shutil.rmtree(earlier.parents[2])
        shutil.rmtree(usual)
    say('Everything is as it should be')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
