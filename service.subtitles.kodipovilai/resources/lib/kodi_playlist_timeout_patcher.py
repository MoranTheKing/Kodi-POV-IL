# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# "הניגון נכשל" after backing out of a source list, without having tried to
# play anything.
#
# This is not the add-on's dialog and not a failed stream. It is Kodi's, and
# the trigger is a CLOCK, not an error. From Kodi 21.3's PlayListPlayer.cpp,
# every time a plugin is asked to play and does not hand back a playable path:
#
#     m_iFailedSongs++;
#     if ((m_iFailedSongs >= m_playlistRetries && m_playlistRetries >= 0) ||
#         ((duration.count() >= m_playlistTimeout * 1000) && m_playlistTimeout))
#     {
#         ... HELPERS::ShowOKDialogText(CVariant{16026}, CVariant{16027});
#         m_iFailedSongs = 0;                    <- and the streak restarts
#     }
#     else if (playlist.GetPlayable() > 0) ...   <- silent
#     else  "no more playable items"             <- also silent
#
# `duration` is measured from the start of the FIRST failed play in the
# current run, and the run is only cleared by this dialog or by a playback
# that actually succeeds. `playlisttimeout` defaults to 20 seconds.
#
# Backing out of a source list is one of these "failures": the add-on has to
# resolve something, and there is nothing to resolve. So the dialog appears
# whenever a user has been browsing sources for more than 20 seconds without
# playing anything -- and then does NOT appear on the next few back-outs,
# because the dialog itself reset the clock. That is the whole of the "only
# the first time" pattern. Verified against a field log; all five failures in
# it are predicted exactly:
#
#     3.74s silent | 14.56s silent | 45.33s DIALOG | 2.61s silent | 20.31s DIALOG
#
# It cannot be fixed from inside the add-on. Umbrella already takes its own
# quietest exit -- resolve(True) with an empty offscreen item -- and Kodi
# still counts it, because an item with no path is not playable no matter
# what the resolve said. The counter lives in Kodi and nothing exposes it.
#
# So the fix is the setting that drives the clock. `playlisttimeout` 0
# disables the timed branch (`&& m_playlistTimeout` is false at 0), leaving
# `playlistretries` -- untouched at its default 100 -- to still stop a
# genuinely runaway playlist, with the dialog.
#
# What this gives up is worth stating plainly: a real playback failure that
# takes more than 20 seconds to fail will now abort quietly instead of
# raising Kodi's dialog. That is a smaller loss than it sounds, because the
# dialog was never a report that THIS playback failed -- the same failure is
# already silent today if it happens quickly. It says "you have been failing
# for 20 seconds", which is why a deliberate back-out triggers it at all.
# Both POV and Umbrella raise their own messages when a source genuinely
# fails, and those are unaffected.
#
# The write merges: anything already in advancedsettings.xml is preserved
# byte for byte, and an explicit <playlisttimeout> that is already there is
# left alone, because that is someone stating a preference. Kodi reads this
# file once at startup, so the change takes effect from the next start.
#
# WHICH FILE (0.3.116, Dec 2026). Kodi reads ONE advancedsettings.xml for a
# profile (ProfileManager::GetUserDataItem): the profile's own when it has
# one, else the master profile's. This module used to write the file under
# special://profile/ and create it when it was missing -- in a secondary
# profile that made a file holding nothing but <playlisttimeout>, and from
# the next start Kodi read that file for the profile instead of the
# master's, so the profile lost the build's network and picture settings
# (disableipv6, disablehttp2, imageres, packagefoldersize). Now the setting
# goes into the file Kodi reads for the profile in use, and a missing file
# is created only in the master profile. A file this module once created in
# a secondary profile is recognised by holding nothing but its two lines --
# and, since Wizard 0.5.57, the Wizard's <curllowspeedtime> block, which
# the Wizard adds to whichever file the profile reads. It is moved: both
# settings go into the master's file (a value already there wins), then the
# file is removed and the profile reads the master's file again.

import os
import re

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None

try:
    from resources.lib import kodi_utils
except Exception:
    kodi_utils = None


MARKER = 'AI_SUBS_PLAYLIST_TIMEOUT_v1'
SETTING = 'playlisttimeout'
FILE = 'advancedsettings.xml'
# The Wizard's line (plugin.program.kodipovilwizard, stream_reconnect.py).
# Named here only to recognise one of our old secondary-profile files that
# the Wizard added it to, and to move it with the rest.
WIZARD_MARKER = 'WIZARD_CURL_LOWSPEED_v1'
LOWSPEED = 'curllowspeedtime'
LOWSPEED_VALUE = '5'

_ROOT_OPEN_RE = re.compile(r'<advancedsettings[^>]*>')
_NETWORK_OPEN_RE = re.compile(r'<network(?:\s[^>]*)?>')
_COMMENT_RE = re.compile(r'<!--(.*?)-->', re.S)
_NEXT_LINE_RE = re.compile(r'[ \t]*\r?\n([ \t]*)(</?)')
_REVERT_RE = re.compile(
    r'[ \t]*<!--[ \t]*' + MARKER + r'[ \t]*-->[ \t]*\r?\n'
    r'[ \t]*<' + SETTING + r'>[^<]*</' + SETTING + r'>[ \t]*\r?\n')

_DEFAULT_FILE = (
    '<advancedsettings>\n'
    '  <!-- ' + MARKER + ' -->\n'
    '  <' + SETTING + '>0</' + SETTING + '>\n'
    '</advancedsettings>\n')

_PATCHED_NOTE = ('playlisttimeout set to 0; Kodi will stop raising "playback '
                 'failed" after a cancelled source pick from the next start')


def _log(msg, level='INFO'):
    if kodi_utils is None:
        return
    try:
        kodi_utils.log('kodi_playlist_timeout_patcher: ' + msg, level=level)
    except Exception:
        pass


def _paths():
    """(this profile's advancedsettings.xml, the master profile's), '' when
    Kodi cannot say. The same path twice in the master profile."""
    found = []
    for special in ('special://profile/', 'special://masterprofile/'):
        base = ''
        if xbmcvfs is not None:
            try:
                base = xbmcvfs.translatePath(special)
            except Exception:
                base = ''
        found.append(os.path.join(base, FILE) if base else '')
    return found[0], found[1]


def _same_file(a, b):
    try:
        return (os.path.normcase(os.path.realpath(a))
                == os.path.normcase(os.path.realpath(b)))
    except Exception:
        return a == b


def _root(text):
    """The parsed <advancedsettings> root, or None if this is not one."""
    try:
        from xml.etree import ElementTree
        r = ElementTree.fromstring(text)
    except Exception:
        return None
    return r if r.tag == 'advancedsettings' else None


def _valid_xml(text):
    return _root(text) is not None


def _already_declared(root):
    """Whether the file already states a <playlisttimeout>.

    Asked of the PARSED tree, never of the raw text. advancedsettings.xml is
    conventionally full of commented-out examples, and a substring scan reads
    `<!-- <playlisttimeout>20</playlisttimeout> -->` as a setting -- which
    would make this patcher answer 'already_set' on every boot forever and
    never apply the fix. That is the same "reports success, changes nothing"
    failure this whole change exists to close. Parsing also gets the cases a
    `<tag\\s*>` regex misses for the opposite reason: `<playlisttimeout />`
    and `<playlisttimeout unit="s">10</playlisttimeout>` are real settings,
    and injecting a second one ahead of them would silently override a value
    this module promises to leave alone."""
    return root.find(SETTING) is not None


def revert(content):
    """`content` with our two lines removed."""
    return _REVERT_RE.sub('', content)


def ensure_patched(profile=None, master=None):
    """Returns 'no_profile' | 'created' | 'already_set' | 'patched'
    | 'unchanged' | 'moved' | 'move_failed' | 'unmatched' | 'bad_xml'
    | 'read_failed' | 'write_failed'. Never raises.

    `profile` / `master`: the two advancedsettings.xml paths, for tests;
    Kodi's own when not given."""
    try:
        if profile is None and master is None:
            profile, master = _paths()
        if not master:
            return 'no_profile'
        if profile and not _same_file(profile, master) and os.path.isfile(profile):
            # A secondary profile with a file of its own -- the one Kodi
            # reads for it.
            original = _read(profile)
            if original is None:
                return 'read_failed'
            carried = _ours_only(original)
            if carried is None:
                return _patch(profile, original)
            return _move(profile, master, carried)
        # The master profile, or a secondary one without a file of its own:
        # Kodi reads the master's for both. Never a new file in a secondary
        # profile -- it would hide the master's from that profile.
        return _patch_or_create(master)
    except Exception as e:
        _log('failed: {0}'.format(e), level='WARNING')
        return 'unmatched'


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8', newline='') as f:
            return f.read()
    except Exception as e:
        _log('read failed: {0}'.format(e), level='WARNING')
        return None


def _patch_or_create(path):
    if not os.path.isfile(path):
        return _write(path, _DEFAULT_FILE, 'created', _PATCHED_NOTE)
    original = _read(path)
    if original is None:
        return 'read_failed'
    return _patch(path, original)


def _patch(path, original):
    content = revert(original)

    root = _root(content)
    if root is None:
        _log('not a parseable <advancedsettings> file -- leaving it alone',
             level='WARNING')
        return 'unmatched'

    # Someone -- the base build, the user, another tool -- has already stated
    # a value. Theirs wins; we are not here to overrule a deliberate choice.
    if _already_declared(root):
        return 'already_set'

    m = _ROOT_OPEN_RE.search(content)
    if not m:
        _log('no <advancedsettings> root found -- leaving the file alone',
             level='WARNING')
        return 'unmatched'

    # Take the newline style from the break right after the root tag, not
    # from a sample of the head: that is the exact spot being spliced.
    em = re.search(r'\r?\n', content[m.end():])
    eol = em.group(0) if em else '\n'
    # Match the indentation the file already uses for its own children.
    indent = '  '
    im = re.search(r'\r?\n([ \t]+)<', content[m.end():])
    if im:
        indent = im.group(1)
    block = (eol + indent + '<!-- ' + MARKER + ' -->'
             + eol + indent + '<' + SETTING + '>0</' + SETTING + '>')
    content = content[:m.end()] + block + content[m.end():]

    if not _valid_xml(content):
        _log('patched advancedsettings.xml would not parse -- skipping',
             level='WARNING')
        return 'bad_xml'
    if content == original:
        return 'unchanged'
    return _write(path, content, 'patched', _PATCHED_NOTE)


def _ours_only(text):
    """For a file holding nothing but what this module wrote when it still
    created one in a secondary profile -- its two lines, and the Wizard's
    <curllowspeedtime> block if the Wizard added it later -- the settings to
    move: {'playlisttimeout': '0'} plus {'curllowspeedtime': '5'}. None for
    any other file: that one is someone's, and stays where it is."""
    root = _root(text)
    if root is None or root.attrib or (root.text or '').strip():
        return None
    found = {}
    for child in root:
        if child.attrib or (child.tail or '').strip() or child.tag in found:
            return None
        if child.tag == SETTING and not len(child):
            found[SETTING] = (child.text or '').strip()
        elif child.tag == 'network' and len(child) == 1 and not (child.text or '').strip():
            inner = child[0]
            if (inner.tag != LOWSPEED or inner.attrib or len(inner)
                    or (inner.tail or '').strip()):
                return None
            found['network'] = True
            found[LOWSPEED] = (inner.text or '').strip()
        else:
            return None
    comments = sorted(c.strip() for c in _COMMENT_RE.findall(text))
    expected = sorted([MARKER] + ([WIZARD_MARKER] if LOWSPEED in found else []))
    if (found.get(SETTING) != '0' or comments != expected
            or found.get(LOWSPEED, LOWSPEED_VALUE) != LOWSPEED_VALUE):
        return None
    found.pop('network', None)
    return found


def _move(stub, master, carried):
    """Our old file in a secondary profile: its settings into the master's
    file, then the file removed, so Kodi reads the master's for the profile
    again. While the master's file cannot take them, the old file stays and
    the profile goes on as it was."""
    status = _patch_or_create(master)
    if status not in ('created', 'patched', 'already_set', 'unchanged'):
        _log('the master profile\'s file is {0} -- this profile keeps its '
             'own'.format(status), level='WARNING')
        return status
    if LOWSPEED in carried:
        _carry_lowspeed(master, carried[LOWSPEED])
    # Read once more right before removing: only a file that is still ours
    # alone is ever removed (the Wizard may have written it meanwhile).
    again = _read(stub)
    if again is None or _ours_only(again) is None:
        return 'move_failed'
    try:
        os.remove(stub)
    except OSError as e:
        _log('could not remove this profile\'s own file: {0}'.format(e),
             level='WARNING')
        return 'move_failed'
    _log('this profile had an advancedsettings.xml of ours alone; its '
         'settings are in the master profile\'s now, and from the next start '
         'the profile reads that file -- with the build\'s settings -- again')
    return 'moved'


def _open_tags(pattern, text):
    """Opening tags outside comments."""
    spans = [m.span() for m in _COMMENT_RE.finditer(text)]
    return [m for m in pattern.finditer(text)
            if not any(a <= m.start() < b for a, b in spans)]


def _line_indent(text, pos):
    start = text.rfind('\n', 0, pos) + 1
    return re.match(r'[ \t]*', text[start:pos]).group(0)


def _deeper(indent):
    return indent + ('\t' if '\t' in indent or not indent else indent)


def _child_indent(text, tag_match):
    nxt = _NEXT_LINE_RE.match(text, tag_match.end())
    if nxt and nxt.group(2) == '<':
        return nxt.group(1)
    return _deeper(_line_indent(text, tag_match.start()))


def _carry_lowspeed(path, value):
    """The Wizard's <curllowspeedtime> block from our old file into the
    master's <network>, as the Wizard itself adds it. The Wizard would add it
    on its own next start for a profile reading the master's file; this only
    saves that start. Anything unexpected leaves the master's file as it is.
    Returns 'patched' | 'already_set' | 'unmatched' | 'read_failed'
    | 'write_failed'."""
    text = _read(path)
    if text is None:
        return 'read_failed'
    root = _root(text)
    if root is None:
        return 'unmatched'
    if root.find('network/' + LOWSPEED) is not None:
        return 'already_set'
    networks = root.findall('network')
    if len(networks) > 1 or len(list(root.iter('network'))) != len(networks):
        return 'unmatched'
    tags = _open_tags(_NETWORK_OPEN_RE if networks else _ROOT_OPEN_RE, text)
    if len(tags) != 1 or tags[0].group(0).endswith('/>'):
        return 'unmatched'
    tag = tags[0]
    compact = '\n' not in text
    eol = '' if compact else ('\r\n' if '\r\n' in text else '\n')
    indent = '' if compact else _child_indent(text, tag)
    lines = ['<!-- ' + WIZARD_MARKER + ' -->',
             '<' + LOWSPEED + '>' + value + '</' + LOWSPEED + '>']
    if networks:
        lines = [indent + line for line in lines]
    else:
        inner = '' if compact else _deeper(indent)
        lines = ([indent + '<network>'] + [inner + line for line in lines]
                 + [indent + '</network>'])
    new = text[:tag.end()] + ''.join(eol + line for line in lines) + text[tag.end():]
    check = _root(new)
    if check is None or (check.findtext('network/' + LOWSPEED) or '').strip() != value:
        return 'unmatched'
    return _write(path, new, 'patched')


def _write(path, content, ok_status, note=None):
    tmp = path + '.aitmp'
    try:
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(content)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        _log('write failed: {0}'.format(e), level='WARNING')
        return 'write_failed'
    if note:
        _log(note, level='INFO')
    return ok_status
