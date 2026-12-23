"""Subtitles that never appear with Kodi 22 on a Mali-4xx graphics chip (Wizard 0.5.102).

A viewer, 23 Dec 2026 (Mi Box S -- "Mali-450 MP", OpenGL ES 2.0, Android 12, Kodi 22.0-BETA1): "no subtitles at all,
automatic or picked by hand ... only on the TV with the Xiaomi streamer". His log is that of a playback with subtitles:
found, downloaded, opened by the player, a libass track made, their timing confirmed -- and nothing on the screen.

Kodi 22 gives everything it draws a depth ("front to back rendering", xbmc PR 22919), and subtitles the furthest one:
OverlayRendererGLES.cpp, COverlayGlyphGLES::Render, glUniform1f(depthLoc, -1.0f). That is the very edge of what a chip
draws, and the Mali Utgard family (Mali-400/450/470) is known to leave out what lies on it: LibreELEC ships a patch for
exactly this ("Workaround for subtitles on Mali Utgard (lima) devices": the depth of text times 0.99, "so that the
outmost layers are pushed into the rendering area"). Kodi 22's code of Dec 2026 still has the line; Kodi 21 gives
subtitles no depth. LibreELEC uses another driver for that family than Android does: that it is the same on a Mi Box S
fits all of the above, and was not yet seen on one when this was written.

The depth goes through two small text files that Kodi reads each time it starts, the vertex shaders of its text:
system/shaders/GLES/2.0/gles_shader_simple.vert and gles_shader_clip.vert, word for word the same from Kodi 22 beta 1
to its latest code. On Android they lie unpacked in Kodi's own folder, so the same 0.99 fits there. The depth decides
nothing else unless advancedsettings.xml turns on "fronttobackrendering" (Kodi's default: off); with it on, text could
fall behind the picture under it, and nothing is changed. A new Kodi version unpacks its own files over them; the next
start puts the 0.99 back.

Only on Android, only on that chip family (as Kodi's log names it), and only where the line is Kodi's own, once. The
rest of the file is kept byte for byte.
"""
import os
import re
import shutil
import tempfile
import time

MARKER = 'WIZARD_MALI_SUBTITLES_v1'
FOLDER = ('system', 'shaders', 'GLES', '2.0')
FILES = ('gles_shader_simple.vert', 'gles_shader_clip.vert')
KODIS = b'gl_Position.z = m_depth * gl_Position.w;'
OURS = b'gl_Position.z = 0.99 * m_depth * gl_Position.w; // ' + MARKER.encode('ascii')
HEAD = 512 * 1024       # of the log: Kodi names the chip as it starts, before its add-ons
ASKED = 'mali_subtitles_asked'        # the Kodi version closing was offered for
# On the home window (10000):
CHANGED = 'povil.mali.changed'        # a file was changed since Kodi started (gone when Kodi closes, as is the need)
TRAILER = 'povil.tr.on'               # the trailer behind the home plays (trailers.py: ON)
OPENING = 'povil.tr.opening'          # ... or is being opened (trailers.py: OPENING)
PICKED = 'povil.play.started'         # when a title was picked: it looks for its sources (pov_play_guard.py: PROPERTY)
PICKED_S = 60.0                       # ... for no longer than this (pov_play_guard.py: WINDOW_S)
# Seconds without a press before the question. The mark of a pick is there a moment after the press, but
# profile_service.py takes it off as soon as anything plays, and the trailer is something: a longer rest then. (That
# viewer's box, his log: 5 to 11 seconds from the press to the window of the sources.)
REST_S, REST_TRAILER_S = 8, 20

_CHIP = re.compile(r'GL_RENDERER = (Mali-?4\d\d\b[^\r\n]*)')
# (Kodi writes the advancedsettings.xml it read into the log, just before)
_DEPTH_TEST = re.compile(r'<fronttobackrendering>\s*true', re.I)


def chip(folder):
    """The Mali-4xx Kodi says it draws with, or '' (also where the depth of what is drawn counts: see above). From the
    head of this start's log."""
    try:
        names = sorted(name for name in os.listdir(folder)
                       if name.lower().endswith('.log') and not name.lower().endswith('.old.log'))
    except OSError:
        return ''
    for name in names:
        try:
            with open(os.path.join(folder, name), 'rb') as log:
                text = log.read(HEAD).decode('utf-8', 'replace')
        except OSError:
            continue
        found = _CHIP.search(text)
        if found:
            return '' if _DEPTH_TEST.search(text) else found.group(1).strip()
    return ''


def patched(data):
    """(status, the file with the line) for a shader's bytes. status: 'patched' | 'already' | 'unknown'."""
    if MARKER.encode('ascii') in data:
        return 'already', data
    if data.count(KODIS) != 1 or data.count(b'gl_Position.z') != 1:
        return 'unknown', data
    return 'patched', data.replace(KODIS, OURS)


def _write(path, data):
    """In one step: Kodi never finds half a shader (without one it draws no text at all)."""
    handle, fresh = tempfile.mkstemp('.povil', os.path.basename(path) + '.', os.path.dirname(path))
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        with open(fresh, 'rb') as back:
            if back.read() != data:
                raise OSError('not written whole')
        shutil.copymode(path, fresh)
        os.replace(fresh, path)
    except Exception:
        try:
            os.remove(fresh)
        except OSError:
            pass
        raise


def fix(root):
    """The two files under Kodi's own folder. {name: status}; a file that is not there (Kodi 21) is 'absent'.
    Both are read before either is written, and neither is unless both are what we know."""
    result, new = {}, []
    for name in FILES:
        path = os.path.join(root, *(FOLDER + (name,)))
        try:
            with open(path, 'rb') as shader:
                result[name], data = patched(shader.read())
        except OSError:
            result[name] = 'absent'
            continue
        if result[name] == 'patched':
            new.append((name, path, data))
    if not set(result.values()) <= {'patched', 'already'}:
        return {name: ('left' if status == 'patched' else status) for name, status in result.items()}
    for name, path, data in new:
        try:
            _write(path, data)
        except Exception as err:            # (either file alone is as good as both were before)
            result[name] = 'failed: {0}'.format(err)
    return result


def ensure():
    """At start-up. True when subtitles come only with Kodi's next start: a file was changed now, or since Kodi started
    (this service begins again with every profile, and a kids profile is not asked)."""
    import xbmc
    import xbmcgui
    import xbmcvfs
    from resources.libs.common import logging
    try:
        if not xbmc.getCondVisibility('System.Platform.Android'):
            return False
        name = chip(xbmcvfs.translatePath('special://logpath/'))
        if not name:
            return False
        result = fix(xbmcvfs.translatePath('special://xbmc/'))
        logging.log('[Mali subtitles] {0}: {1}'.format(name, result), level=xbmc.LOGINFO)
        home = xbmcgui.Window(10000)
        if 'patched' in result.values():
            home.setProperty(CHANGED, '1')
        return bool(home.getProperty(CHANGED))
    except Exception as err:
        logging.log('[Mali subtitles] skipped: {0}'.format(err), level=xbmc.LOGWARNING)
        return False


def _picked(home):
    """A title was picked and still looks for its sources: for some seconds nothing else on the screen says so."""
    try:
        return 0 <= time.time() - float(home.getProperty(PICKED) or 0) < PICKED_S
    except ValueError:
        return False


def _at_rest(is_true, home):
    """The home screen with nothing over it, nothing being watched -- the trailer behind the home is not -- or about to
    be, and nobody pressing: the question opens on "close", and a press meant for something else must not land there."""
    video = is_true('Player.HasVideo')
    if video and not home.getProperty(TRAILER):
        return False
    return bool(is_true('Window.IsActive(home)') and not is_true('System.HasActiveModalDialog')
                and not is_true('Window.IsActive(extendedprogressdialog)')      # (POV's search in the background)
                and not _picked(home) and not home.getProperty(OPENING)
                and is_true('System.IdleTime({0})'.format(REST_TRAILER_S if video else REST_S)))


def offer_restart():
    """After a change, once for a Kodi version (a box that unpacks Kodi's files at every start would ask at every start):
    subtitles come only when Kodi starts again, and leaving it with the remote's Home button does not close it. Waits
    for its moment: skipped, it would leave the viewer without subtitles, and without a word, for as long as Kodi runs."""
    import xbmc
    import xbmcgui
    from resources.libs.common.config import CONFIG
    version = xbmc.getInfoLabel('System.BuildVersion')
    if CONFIG.get_setting(ASKED) == version:
        return False
    monitor, home = xbmc.Monitor(), xbmcgui.Window(10000)
    while not _at_rest(xbmc.getCondVisibility, home):
        if monitor.waitForAbort(1):
            return False
    CONFIG.set_setting(ASKED, version)
    if not xbmcgui.Dialog().yesno(
            'תיקון לכתוביות בסטרימר הזה',
            'בסטרימרים מהסוג הזה קודי 22 עלול לא להציג כתוביות. הוספנו תיקון שאמור לפתור את זה, והוא ייכנס לפעולה בפתיחה הבאה של קודי.'
            '[CR]לסגור את קודי עכשיו? אחר כך פותחים אותו כרגיל.',
            nolabel='אחר כך', yeslabel='סגירה'):
        return False
    from resources.libs.wizard import Wizard
    Wizard().force_close_kodi_in_5_seconds('התיקון לכתוביות מוכן')
    return True
