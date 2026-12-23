"""Subtitles that never appear with Kodi 22 on a Mali-4xx graphics chip (Wizard 0.5.102).

A viewer, 23 Dec 2026 (Mi Box S -- "Mali-450 MP", OpenGL ES 2.0, Android 12, Kodi 22.0-BETA1): "no subtitles at all,
automatic or picked by hand ... only on the TV with the Xiaomi streamer". His log is that of a playback with subtitles:
found, downloaded, opened by the player, a libass track made, their timing confirmed -- and nothing on the screen.

Kodi 22 gives everything it draws a depth ("front to back rendering", xbmc PR 22919), and subtitles the furthest one:
OverlayRendererGLES.cpp, COverlayGlyphGLES::Render, glUniform1f(depthLoc, -1.0f). That is the very edge of what a chip
draws, and the Mali Utgard family (Mali-400/450/470) leaves out what lies on it: LibreELEC ships a patch for exactly
this ("Workaround for subtitles on Mali Utgard devices": the depth of text times 0.99, "so that the outmost layers are
pushed into the rendering area"), the same line in Kodi 22.0's last code. Kodi 21 gives subtitles no depth.

The depth goes through two small text files that Kodi reads each time it starts, the vertex shaders of its text:
system/shaders/GLES/2.0/gles_shader_simple.vert and gles_shader_clip.vert, word for word the same from Kodi 22 beta 1
to its latest code. On Android they lie unpacked in Kodi's own folder, so the same 0.99 fits there: all of Kodi's text
then keeps its order, and none of it lies on the edge. A new Kodi version unpacks its own files over them; the next
start puts the 0.99 back.

Only on Android, only on that chip family (as Kodi's log names it), and only where the line is Kodi's own, once. The
rest of the file is kept byte for byte.
"""
import os
import re
import shutil

MARKER = 'WIZARD_MALI_SUBTITLES_v1'
FOLDER = ('system', 'shaders', 'GLES', '2.0')
FILES = ('gles_shader_simple.vert', 'gles_shader_clip.vert')
KODIS = b'gl_Position.z = m_depth * gl_Position.w;'
OURS = b'gl_Position.z = 0.99 * m_depth * gl_Position.w; // ' + MARKER.encode('ascii')
HEAD = 512 * 1024       # of the log: Kodi names the chip as it starts, before its add-ons

_CHIP = re.compile(r'GL_RENDERER = (Mali-?4\d\d\b[^\r\n]*)')


def chip(folder):
    """The Mali-4xx Kodi says it draws with, or ''. From the head of this start's log."""
    try:
        names = sorted(name for name in os.listdir(folder)
                       if name.lower().endswith('.log') and not name.lower().endswith('.old.log'))
    except OSError:
        return ''
    for name in names:
        try:
            with open(os.path.join(folder, name), 'rb') as log:
                found = _CHIP.search(log.read(HEAD).decode('utf-8', 'replace'))
        except OSError:
            continue
        if found:
            return found.group(1).strip()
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
    fresh = path + '.povil'
    try:
        with open(fresh, 'wb') as out:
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
    result, new = {}, {}
    for name in FILES:
        path = os.path.join(root, *(FOLDER + (name,)))
        try:
            with open(path, 'rb') as shader:
                result[name], data = patched(shader.read())
        except OSError:
            result[name] = 'absent'
            continue
        if result[name] == 'patched':
            new[path] = data
    if not set(result.values()) <= {'patched', 'already'}:
        return {name: ('left' if status == 'patched' else status) for name, status in result.items()}
    for path, data in new.items():
        _write(path, data)
    return result


def ensure():
    """At start-up. True when a file was changed now: subtitles come with Kodi's next start."""
    import xbmc
    import xbmcvfs
    from resources.libs.common import logging
    try:
        if not xbmc.getCondVisibility('System.Platform.Android'):
            return False
        name = chip(xbmcvfs.translatePath('special://logpath/'))
        if not name:
            return False
        result = fix(xbmcvfs.translatePath('special://xbmc/'))
        changed = 'patched' in result.values()
        logging.log('[Mali subtitles] {0}: {1}'.format(name, result), level=xbmc.LOGINFO)
        return changed
    except Exception as err:
        logging.log('[Mali subtitles] skipped: {0}'.format(err), level=xbmc.LOGWARNING)
        return False


def offer_restart():
    """After a change, once: subtitles come only when Kodi starts again, and leaving it with the remote's Home button
    does not close it."""
    import xbmc
    import xbmcgui
    if xbmc.Player().isPlayingVideo():
        return False
    if not xbmcgui.Dialog().yesno(
            'תיקון לכתוביות בסטרימר הזה',
            'בסטרימרים מהסוג הזה קודי 22 עלול לא להציג כתוביות. התקנו את זה, והתיקון ייכנס לפעולה בפתיחה הבאה של קודי.'
            '[CR]לסגור את קודי עכשיו? אחר כך פותחים אותו כרגיל.',
            nolabel='אחר כך', yeslabel='סגירה'):
        return False
    from resources.libs.wizard import Wizard
    Wizard().force_close_kodi_in_5_seconds('התיקון לכתוביות מוכן')
    return True
