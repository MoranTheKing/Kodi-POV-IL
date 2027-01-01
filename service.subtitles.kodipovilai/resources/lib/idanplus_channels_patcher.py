# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# Heal + harden Idan Plus (plugin.video.idanplus) channel loading.
#
# WHY: idanplus keeps its channel map in a per-profile file,
# displayChannels.json, as a JSON OBJECT {channelID: channelObj}. Every
# writer in the addon writes a dict. But its ReadList() helper swallows any
# read/parse error and returns [] -- a LIST -- as the "empty" sentinel. So a
# single corrupt/partial displayChannels.json (an interrupted write, bad
# JSON, a truncated file) turns every subsequent channel read into
# list.items() / list.get() and the whole addon dies with
# "AttributeError: 'list' object has no attribute 'items'":
#   * GetChannels(type)  -> items(displayChannels)      (common.py ~575)
#   * GetChannels rebuild -> displayChannels.get(...)   (common.py ~556)
# No channels load, nothing plays, and because the rebuild path crashes on
# the very same list the file can never repair itself -- exactly the "no
# channel works, nothing is even shown, and even when shown it didn't work"
# symptom. This is present in the latest upstream (3.9.9) too, so updating
# the addon does not help.
#
# WHAT (two independent, guarded, fail-open steps):
#   1) DATA HEAL (version-agnostic, the actual fix): if displayChannels.json
#      exists and does NOT parse to a JSON object, move it aside to
#      displayChannels.json.povil-bak and drop the original, so idanplus
#      rebuilds a clean dict from the remote channels.json on next entry.
#      A non-dict here is already-unreadable data, so no valid user
#      customisation (my_name / my_index / my_image ...) is lost -- and a
#      valid dict is left completely untouched.
#   2) CODE HARDEN (best-effort): its files are written whole or not at all,
#      GetDisplayChannels() always hands back a dict (and never removes the
#      file), GetChannels() makes an empty list anew, and the items() helper
#      tolerates a non-dict. Exact-match on the shipped source; silently
#      skipped if the installed source differs.
#
# Everything no-ops when idanplus isn't installed. Idempotent + safe to run
# on every Kodi startup.

import json
import time

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None

try:
    from resources.lib import kodi_utils
except Exception:
    kodi_utils = None


IDAN_ADDON_ID = 'plugin.video.idanplus'
COMMON_PY = ('special://home/addons/' + IDAN_ADDON_ID +
             '/resources/lib/common.py')
# (the Kodi 22 app carries the add-on inside, with this already done)
APP_COMMON_PY = COMMON_PY.replace('special://home/', 'special://xbmc/')
DISPLAY_CHANNELS_JSON = ('special://profile/addon_data/' + IDAN_ADDON_ID +
                         '/displayChannels.json')
DISPLAY_CHANNELS_BAK = DISPLAY_CHANNELS_JSON + '.povil-bak'


# --- exact source anchors (LF, tab-indented) shipped by idanplus 3.9.x ------
# Built line-by-line so the tab/newline layout is unambiguous and matches the
# on-disk file byte-for-byte.
_ITEMS_OLD = '\n'.join([
    'def items(d):',
    '\tif py2:',
    '\t\treturn d.iteritems()',
    '\telse:',
    '\t\treturn d.items()',
])
_ITEMS_NEW = '\n'.join([
    'def items(d):',
    '\tif not isinstance(d, dict):',
    '\t\treturn d',
    '\tif py2:',
    '\t\treturn d.iteritems()',
    '\telse:',
    '\t\treturn d.items()',
])

_GDC_OLD = '\n'.join([
    'def GetDisplayChannels(displayChannelsFile):',
    '\tif not os.path.isfile(displayChannelsFile):',
    '\t\tWriteList(displayChannelsFile, {})',
    '\treturn ReadList(displayChannelsFile)',
])
_GDC_NEW = '\n'.join([
    'def GetDisplayChannels(displayChannelsFile):',
    '\tif not os.path.isfile(displayChannelsFile):',
    '\t\tWriteList(displayChannelsFile, {})',
    '\t_displayChannels = ReadList(displayChannelsFile)',
    '\tif not isinstance(_displayChannels, dict):',
    '\t\ttry:',
    '\t\t\tos.remove(displayChannelsFile)',
    '\t\texcept Exception:',
    '\t\t\tpass',
    '\t\t_displayChannels = {}',
    '\treturn _displayChannels',
])

# 1 Jan 2027, a viewer's Shield: "the list is empty" on the live channels. The list is made anew every three hours, and
# the home's two rows (television, radio) ask for it in the same moment. Idan Plus empties its file before it writes it:
# the other row read nothing, took the file for broken (our own cure above) and removed it, with the viewer's own order
# and names of the channels in it; one of the two then stood there empty, or wrote "{}", and that stood for three hours.
# So: a file is written beside its place and put there whole; what cannot be read is looked at again and never removed;
# a list without one channel is made anew at once.
_GDC_WHOLE = '\n'.join([
    'def GetDisplayChannels(displayChannelsFile):',
    '\t# WIZARD_IDANPLUS_CHANNELS_WHOLE: two rows of the home ask in the same moment',
    '\tfor _povil_try in range(6):',
    '\t\tif not os.path.isfile(displayChannelsFile):',
    '\t\t\tbreak',
    '\t\t_displayChannels = ReadList(displayChannelsFile)',
    '\t\tif isinstance(_displayChannels, dict):',
    '\t\t\treturn _displayChannels',
    '\t\ttime.sleep(.05)',
    '\treturn {}',
])

_WRITE_OLD = '\n'.join([
    'def WriteList(filename, list):',
    '\ttry:',
    "\t\twith io.open(filename, 'w', encoding='utf-8') as f:",
    "\t\t\tf.write(uni_code(json.dumps(list, indent='\\t', ensure_ascii=False)))",
])
_WRITE_NEW = '\n'.join([
    'def _povil_open(fileName):',
    '\tfor _povil_try in range(40):',
    '\t\ttry:',
    "\t\t\treturn io.open(fileName, 'r', encoding='utf-8')",
    '\t\texcept PermissionError:\t\t# (Windows, in the moment in which a new one takes its place)',
    "\t\t\tif _povil_try == 39 or os.name != 'nt': raise",
    '\t\t\ttime.sleep(.025)',
    '',
    'def _povil_put(filename, data):',
    "\t'''The file is there whole, or as it was: whoever reads it meanwhile never finds half of it.'''",
    '\timport threading',
    "\t_povil_new = '{0}.{1}.povil-new'.format(filename, threading.get_ident())",
    '\ttry:',
    "\t\twith io.open(_povil_new, 'wb') as f:",
    '\t\t\tf.write(data)',
    '\t\tfor _povil_try in range(40):',
    '\t\t\ttry:',
    '\t\t\t\treturn os.replace(_povil_new, filename)',
    '\t\t\texcept PermissionError:\t\t# (Windows, while somebody reads it)',
    "\t\t\t\tif _povil_try == 39 or os.name != 'nt': raise",
    '\t\t\t\ttime.sleep(.025)',
    '\tfinally:',
    '\t\tif os.path.exists(_povil_new): os.remove(_povil_new)',
    '',
    'def WriteList(filename, list):',
    '\ttry:',
    "\t\t_povil_put(filename, uni_code(json.dumps(list, indent='\\t', ensure_ascii=False)).encode('utf-8'))",
])

# What comes from the network, the same way. No answer, or a page that says why there is none: the list of last time stays, and counts as
# looked after. (Idan Plus wrote such a page down as its list, and took the one it was shipped with.)
_FETCH_OLD = '\n'.join([
    "\t\t\twith io.open(aFile, 'wb') as f:",
    '\t\t\t\tif decode_text is not None:',
    "\t\t\t\t\tdata = data.decode(decode_text).encode('utf-8')",
    '\t\t\t\tf.write(data)',
])
_FETCH_NEW = '\n'.join([
    '\t\t\ttry:',
    "\t\t\t\tif not isZip: json.loads(data.decode(decode_text or 'utf-8'))",
    '\t\t\texcept Exception:',
    "\t\t\t\tdata = b''",
    '\t\t\tif not data:',
    '\t\t\t\tif os.path.isfile(aFile): os.utime(aFile, None)',
    "\t\t\t\traise ValueError('no answer for ' + os.path.basename(aFile))",
    '\t\t\tif decode_text is not None:',
    "\t\t\t\tdata = data.decode(decode_text).encode('utf-8')",
    '\t\t\t_povil_put(aFile, data)',
])

_READ_OLD = "\t\twith io.open(fileName, 'r', encoding='utf-8') as f:\n\t\t\tcontent = json.load("
_READ_NEW = '\t\twith _povil_open(fileName) as f:\n\t\t\tcontent = json.load('

_AGE_OLD = '\tif downloadOnly or isFileOld(displayChannelsFile, deltaInSec=deltaInSec):'
_AGE_NEW = ('\tif downloadOnly or isFileOld(displayChannelsFile, deltaInSec=deltaInSec)'
            ' or not GetDisplayChannels(displayChannelsFile):')

# Distinctive substrings that only exist AFTER we patch -- used to make the
# code-harden idempotent (skip if already applied).
_ITEMS_MARK = '\tif not isinstance(d, dict):'
# (what was there before, newest first; what takes its place; how to know it)
_STEPS = (
    ((_GDC_NEW, _GDC_OLD), _GDC_WHOLE, _GDC_WHOLE),
    ((_WRITE_OLD,), _WRITE_NEW, 'def _povil_put(filename, data):'),
    ((_FETCH_OLD,), _FETCH_NEW, '\t_povil_put(aFile, data)'),
    ((_READ_OLD,), _READ_NEW, 'with _povil_open(fileName) as f:'),
    ((_AGE_OLD,), _AGE_NEW, _AGE_NEW),
    ((_ITEMS_OLD,), _ITEMS_NEW, _ITEMS_MARK),
)


def _log(msg, level='INFO'):
    if kodi_utils is not None:
        try:
            kodi_utils.log('idanplus_channels_patcher: ' + msg, level=level)
        except Exception:
            pass


def _translate(path):
    return xbmcvfs.translatePath(path) if xbmcvfs else path


def _exists(path):
    try:
        return bool(xbmcvfs.exists(_translate(path))) if xbmcvfs else False
    except Exception:
        return False


def _read(path):
    with xbmcvfs.File(_translate(path)) as f:
        return f.read()


def _write(path, content):
    f = xbmcvfs.File(_translate(path), 'w')
    try:
        return bool(f.write(content))
    finally:
        f.close()


def _delete(path):
    try:
        return bool(xbmcvfs.delete(_translate(path)))
    except Exception:
        return False


def _rename(src, dst):
    try:
        return bool(xbmcvfs.rename(_translate(src), _translate(dst)))
    except Exception:
        return False


def _atomic_write(path, content):
    """Write `content` to a temp sibling then rename it over `path`, so a
    crash/power-loss mid-write can never leave a half-written (truncated)
    file. rename(2) is atomic on the POSIX backends Kodi runs on; on a VFS
    that won't overwrite we fall back to delete+rename. Returns True on
    success. The temp file lives beside the target so the rename stays on
    one filesystem."""
    tmp = path + '.povil-tmp'
    if not _write(tmp, content):
        _delete(tmp)
        return False
    if _rename(tmp, path):
        return True
    # backend refused to overwrite an existing dst -> remove then rename
    _delete(path)
    if _rename(tmp, path):
        return True
    _delete(tmp)
    return False


def _common_py():
    return APP_COMMON_PY if not _exists(COMMON_PY) and _exists(APP_COMMON_PY) else COMMON_PY


def _installed():
    """idanplus is present iff its common.py is on disk."""
    return _exists(_common_py())


def heal_display_channels():
    """Step 1 -- the version-agnostic fix. If displayChannels.json exists but
    is not a JSON object, back it up and remove it so idanplus rebuilds a
    fresh dict. Returns 'healed' / 'ok' / 'missing' / 'failed'.

    Note: special://profile resolves to the ACTIVE Kodi profile, so at
    startup this heals the profile in use (typically master). A corrupt file
    under a different, inactive profile is only healed once that profile is
    active -- but the code-harden step is profile-independent and protects
    those too, and deleting is exactly what idanplus's own mode-22 reset does
    (main.py: DelFile(displayChannelsFile))."""
    if xbmcvfs is None:
        return 'failed'
    if not _exists(DISPLAY_CHANNELS_JSON):
        return 'missing'
    # Read + parse. Any failure (unreadable / invalid JSON) is itself a
    # corruption signal -> heal. But not at the first look: a row of the home
    # may be writing it just now, and the viewer's own order is in it.
    for look in range(4):
        if look:
            time.sleep(.3)
        raw = None
        try:
            raw = _read(DISPLAY_CHANNELS_JSON)
        except Exception as e:
            _log('read displayChannels.json failed: {0}'.format(e),
                 level='WARNING')
        try:
            if isinstance(json.loads(raw), dict):
                return 'ok'
        except Exception:
            pass
    # Back the bad file up (best-effort) then drop it. Deleting is what
    # actually matters: with the file gone, idanplus's isFileOld() check is
    # true and GetChannels() rebuilds the map from the remote channels.json.
    if raw is not None:
        try:
            _delete(DISPLAY_CHANNELS_BAK)
            _write(DISPLAY_CHANNELS_BAK, raw)
        except Exception:
            pass
    if _delete(DISPLAY_CHANNELS_JSON) or not _exists(DISPLAY_CHANNELS_JSON):
        _log('healed corrupt displayChannels.json (non-object) -> idanplus '
             'will rebuild channels from the remote list')
        return 'healed'
    _log('could not remove corrupt displayChannels.json', level='WARNING')
    return 'failed'


def harden_common_py():
    """Step 2 -- best-effort source hardening so a future corruption can't
    crash. Returns 'patched' / 'already' / 'no_match' / 'no_target' /
    'failed'."""
    if xbmcvfs is None:
        return 'failed'
    if not _exists(_common_py()):
        return 'no_target'
    try:
        src = _read(_common_py())
    except Exception as e:
        _log('read common.py failed: {0}'.format(e), level='WARNING')
        return 'failed'

    already = all(mark in src for _, _, mark in _STEPS)
    new_src = src
    for before, after, mark in _STEPS:
        for old in before:
            if mark not in new_src and old in new_src:
                new_src = new_src.replace(old, after, 1)
    # Two of them lean on what stands before WriteList: without it they stay as they were.
    if 'def _povil_put(' not in new_src:
        new_src = new_src.replace(_FETCH_NEW, _FETCH_OLD, 1).replace(_READ_NEW, _READ_OLD, 1)

    if new_src == src:
        return 'already' if already else 'no_match'
    # Keep one pristine copy the first time we touch common.py, so the
    # original is always recoverable even in the worst case.
    if not _exists(_common_py() + '.povil-orig'):
        try:
            _write(_common_py() + '.povil-orig', src)
        except Exception:
            pass
    if not _atomic_write(_common_py(), new_src):
        _log('write common.py failed', level='WARNING')
        return 'failed'
    _log('hardened common.py (the channels are written whole, and read again)')
    return 'patched'


def ensure_patched():
    """Heal the data file, then harden the source. No-op when idanplus isn't
    installed. Returns an aggregate status string."""
    if not _installed():
        return 'no_target'
    heal = heal_display_channels()
    harden = harden_common_py()
    return 'heal={0} harden={1}'.format(heal, harden)
