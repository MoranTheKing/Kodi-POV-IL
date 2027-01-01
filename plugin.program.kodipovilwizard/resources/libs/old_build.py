# -*- coding: utf-8 -*-
"""The build of Kodi 21 that stands beside the app on Android, asked and told through Kodi's own door for other programs (JSON-RPC, port 9090).

The app opens the old build and waits for its answer (moving_talk.py). But on Android a Kodi that somebody has left lives on behind the others,
for days, with the Wizard it was started with: one that has never heard of the app, or one whose update waits for a restart. Opening it
brings it to the front as it is, and there it stands and says nothing (a viewer's television, 1 Jan 2027: "it goes over to the old build
and does nothing, both are open"). Such a one has to end and to begin anew, and no app can end another: but its own Wizard can, at once, as
after every update (router.py, action=force_close, in every Wizard there is). Kodi's own way out is the second choice: it waits for each
service in turn, and where one of them never ends (seen on the test Android) the old build can not be opened any more until Android ends it.

The app itself answers at another door (9022, inside_dress.py), and whoever answers here is asked first who it is.

And the two give each other their files themselves where the shared Music folder does not do it. On that same television the old build read the
app's note, asked, and laid its package there, three times in one evening, and the app never saw it: Android lets an app lay a file into that
folder and may still not let another one open it. hand() and fetch() are for that: one file, to whoever knows the word, on this device only.
Any app of the device can stand at such a door, so whoever fetches asks the folder, or Kodi's own door, whether it was the right one (moving_talk.py).
There is no Kodi in this module: the tests run every line of it."""
import codecs
import errno
import json
import re
import socket
import time

PORT = 9090
WIZARD = 'plugin.program.kodipovilwizard'
EAR = 'povil.hears'                 # the home property of an old build that looks for the app's note right now: 1, or <note>:<length> of what it gives
SINCE = (0, 5, 132)                 # the first Wizard that says so
QUESTION, WORKS, PICKER = 10100, 10101, 10029       # Kodi's windows: yes or no, something is being done, who is watching
ANSWER, NOTE = 9023, 9024           # here the old build gives its package, and here the app its note
MOST = 2 * 1000 * 1000 * 1000


def call(method, seconds=4, **params):
    """What that Kodi answers, or None. Its news for everybody come through the same line, before the answer and after it."""
    end, text, read = time.monotonic() + seconds, '', codecs.getincrementaldecoder('utf-8')('replace')
    try:
        with socket.create_connection(('127.0.0.1', PORT), 2) as line:
            line.sendall(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode())
            while True:
                line.settimeout(max(.05, end - time.monotonic()))
                more = line.recv(65536)
                if not more or time.monotonic() > end:
                    return None
                text = (text + read.decode(more)).lstrip()
                while text:
                    try:
                        one, cut = json.JSONDecoder().raw_decode(text)
                    except ValueError:
                        break
                    text = text[cut:].lstrip()
                    if isinstance(one, dict) and one.get('id') == 1:
                        return one.get('result')
    except OSError:
        return None


def there(package):
    """The old build, when it is open: {'version': its Wizard's, as that Kodi has read it, 'window': the one in front, 'hears': does it look for a note?,
    'gives': what it gives at its own port, <note>:<length>}"""
    try:
        addon = call('Addons.GetAddonDetails', addonid=WIZARD, properties=['path', 'version'])['addon']
        if '/%s/' % package not in addon['path'].replace('\\', '/'):
            return None                                     # (another Kodi, or this one)
        version = tuple(int(part) for part in re.findall(r'\d+', addon['version'])[:3])
    except (TypeError, KeyError, AttributeError):
        return None
    try:
        window = call('GUI.GetProperties', properties=['currentwindow'])['currentwindow']['id']
    except (TypeError, KeyError):
        window = 0
    word = ''
    if version >= SINCE:        # (Kodi 21 can fall over a question nobody has asked it before: from then on known_labels.py names this one)
        label = 'Window(10000).Property(%s)' % EAR
        word = (call('XBMC.GetInfoLabels', labels=[label]) or {}).get(label) or ''
    return {'version': version, 'window': window, 'hears': bool(word), 'gives': word if ':' in word else ''}


def hand(port, word, path, stays, given=lambda: None):
    """Gives this file to whoever says the word at this port, as long as stays() wants it (it is asked once a second).
    OSError when the port belongs to somebody else. (Kodi gives each service five seconds when it closes: nobody is waited for longer.)"""
    with socket.create_server(('127.0.0.1', port)) as door:
        door.settimeout(1)
        while stays():
            try:
                line, _ = door.accept()
            except socket.timeout:
                continue
            with line:
                try:
                    line.settimeout(3)
                    if line.recv(100).strip() != word.encode():
                        continue
                    with open(path, 'rb') as source:        # (piece by piece: Android's shared folder is no ordinary disk for sendfile)
                        for piece in iter(lambda: source.read(1 << 16), b''):
                            line.sendall(piece)
                    line.shutdown(socket.SHUT_WR)
                    whole = line.recv(10)
                except OSError:                 # (the other one was ended in the middle: it asks again)
                    continue
            if whole:
                given()


def fetch(port, word, path, most=MOST):
    """What hand() gives at that port, into this file. False when nobody is there, or it broke off. (A full device is no silence: that is raised.)"""
    size = 0
    try:
        with socket.create_connection(('127.0.0.1', port), 2) as line:
            line.settimeout(3)                  # (Android may have put the other one to sleep behind its open door)
            line.sendall(word.encode() + b'\n')
            with open(path, 'wb') as out:
                while True:
                    piece = line.recv(1 << 16)
                    if not piece:
                        break
                    line.settimeout(5)
                    size += len(piece)
                    if size > most:
                        return False
                    out.write(piece)
            if size:
                line.sendall(b'ok')
    except OSError as error:
        if error.errno == errno.ENOSPC:
            raise
        return False
    return size > 0


def listens():
    try:
        socket.create_connection(('127.0.0.1', PORT), 1).close()
        return True
    except OSError:
        return False


def _first_profile():
    """In a child's profile the Wizard only says that the build is managed in the first one, and this door is shut until somebody has read that."""
    try:
        return call('Profiles.GetCurrentProfile')['label'] == call('Profiles.GetProfiles')['profiles'][0]['label']
    except (TypeError, KeyError, IndexError):
        return True


def close(wait, patience=15, most=40):
    """It is told to end. wait(seconds): lets that time pass, and may raise. True when its door is shut."""
    if _first_profile():
        call('Files.GetDirectory', .5, directory='plugin://%s/?action=force_close' % WIZARD)
    else:
        patience = 0
    for second in range(most):
        if second == patience:
            call('Application.Quit', 1)
        wait(1)
        if not listens():
            wait(2)
            return True
    return False
