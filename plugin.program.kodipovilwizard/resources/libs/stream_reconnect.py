"""A film that closes about half a minute after a long pause (Wizard 0.5.57).

A viewer, Dec 2026 (Android TV, AllDebrid, 4K remux): "I paused for a few moments, it went on playing for a few tens
of seconds and then the video closed and had to be started again". His log, twice -- after pauses of 99 s and 118 s:

    resume; ~22 s of film from Kodi's cache; then
    CCurlFile::CReadState::FillBuffer - Failed: Timeout was reached(28)
    CFileCache::Process - <...> source read didn't return any data before eof!
    VideoPlayer: eof

During the pause the cache fills and the connection stops moving; by the resume the server end (or something on the
way) has let it go without a word, and Kodi only notices when libcurl's low-speed timer runs out: 1 byte/s or less
for curllowspeedtime seconds, Kodi's default 20, after libcurl's own 5-second speed average -- 26.0 s and 27.3 s after
the resume in his log. Kodi 21 answers that in one of two ways. On the connection a film was opened with, its HTTP
reader connects again at once (CurlFile.cpp, FillBuffer: "Reconnect, (re)try 1"). On a connection opened by a seek --
starting from a resume point is one -- that is switched off (FileCache.cpp: IOCTRL_SET_RETRY false, "we already
handle retrying ourselves"), and the cache connects again only while it still holds film (CFileCache::Process); with
the cache empty it takes the failure for the end of the file and closes the video. The build's cache (128 MB, a quarter of it kept behind the player) holds about 15 s of a
55 Mbps remux. The same log shows the retry working when the failure came early: after 78-second pauses the server
reset the connection at once ("Failure when receiving data from the peer(56)", "Will retry", "Reconnect, (re)try 1")
and the film went on.

So the timer: with 5 the dead connection is found about 12 s after the resume (QA: 11.7 s), while the cache still
has film, and Kodi connects again from the same byte; the viewer sees nothing. It holds while the cache has more than
about 12 s of film ahead at the resume -- on the build's 128 MB, files up to about 65 Mbps; QA with a 20 MB cache
(10 s ahead) still closed. The setting covers Kodi's own HTTP reads (videos,
pictures, add-on downloads); a connection still sending anything at all is never cut, and a dead one anywhere is
now dropped and retried sooner. The cost: a server that takes more than 5 s to send the first byte of an answer
fails where Kodi used to wait up to 20 s -- after a far seek that also leaves the rest of that playback unable to
seek (CCurlFile::Seek). Debrid servers answer well inside that.

Kodi reads advancedsettings.xml once, at start-up: the line counts from the next start. A curllowspeedtime already
in the file is someone's choice and is left alone; the rest of the file is kept byte for byte. The file is the one
Kodi reads for the profile in use (see _path); a missing one is created only for the master profile.
"""
import os
import re

MARKER = 'WIZARD_CURL_LOWSPEED_v1'
TAG = 'curllowspeedtime'
VALUE = '5'

_COMMENT = re.compile(r'<!--.*?-->', re.S)
_ROOT_OPEN = re.compile(r'<advancedsettings(?:\s[^>]*)?>')
_NETWORK_OPEN = re.compile(r'<network(?:\s[^>]*)?>')
_NEXT_LINE = re.compile(r'[ \t]*\r?\n([ \t]*)(</?)')
_NEW_FILE = ('<advancedsettings>\n'
             '\t<network>\n'
             '\t\t<!-- ' + MARKER + ' -->\n'
             '\t\t<' + TAG + '>' + VALUE + '</' + TAG + '>\n'
             '\t</network>\n'
             '</advancedsettings>\n')


def _parse(text):
    from xml.etree import ElementTree
    try:
        root = ElementTree.fromstring(text.lstrip('﻿'))
    except Exception:
        return None
    return root if root.tag == 'advancedsettings' else None


def _open_tags(pattern, text):
    """Opening tags outside comments (advancedsettings.xml is often full of commented-out examples)."""
    spans = [m.span() for m in _COMMENT.finditer(text)]
    return [m for m in pattern.finditer(text) if not any(a <= m.start() < b for a, b in spans)]


def _line_indent(text, pos):
    start = text.rfind('\n', 0, pos) + 1
    return re.match(r'[ \t]*', text[start:pos]).group(0)


def _child_indent(text, tag_match):
    """The indentation of the lines inside an element whose opening tag is tag_match."""
    nxt = _NEXT_LINE.match(text, tag_match.end())
    if nxt and nxt.group(2) == '<':
        return nxt.group(1)
    return _deeper(_line_indent(text, tag_match.start()))


def _deeper(indent):
    return indent + ('\t' if '\t' in indent or not indent else indent)


def patched(text):
    """(status, text with the line) for the text of an advancedsettings.xml. Never raises.
    status: 'patched' | 'already_set' | 'bad_xml' | 'unmatched'."""
    try:
        root = _parse(text)
        if root is None:
            return 'bad_xml', text
        if root.find('network/' + TAG) is not None:
            return 'already_set', text
        compact = '\n' not in text
        nl = '' if compact else ('\r\n' if '\r\n' in text else '\n')
        direct = root.findall('network')
        if direct:
            if len(direct) != 1 or len(list(root.iter('network'))) != 1:
                return 'unmatched', text
            tags = _open_tags(_NETWORK_OPEN, text)
            if len(tags) != 1 or tags[0].group(0).endswith('/>'):
                return 'unmatched', text
            tag = tags[0]
            ind = '' if compact else _child_indent(text, tag)
            insert = (nl + ind + '<!-- ' + MARKER + ' -->' + nl + ind + '<' + TAG + '>' + VALUE + '</' + TAG + '>')
        else:
            tags = _open_tags(_ROOT_OPEN, text)
            if len(tags) != 1 or tags[0].group(0).endswith('/>'):
                return 'unmatched', text
            tag = tags[0]
            ind = '' if compact else _child_indent(text, tag)
            inner = '' if compact else _deeper(ind)
            insert = (nl + ind + '<network>' + nl + inner + '<!-- ' + MARKER + ' -->' + nl + inner + '<' + TAG + '>'
                      + VALUE + '</' + TAG + '>' + nl + ind + '</network>')
        new = text[:tag.end()] + insert + text[tag.end():]
        check = _parse(new)
        if check is None or (check.findtext('network/' + TAG) or '').strip() != VALUE:
            return 'unmatched', text
        if len(list(check.iter())) - len(list(root.iter())) not in (1, 2):
            return 'unmatched', text
        return 'patched', new
    except Exception:
        return 'unmatched', text


def _path(profile=None, master=None):
    """The file Kodi reads for the profile in use (ProfileManager::GetUserDataItem): the profile's own
    advancedsettings.xml when it has one, else the master profile's. Never a new file in a secondary profile:
    once one exists there, Kodi stops reading the master's (and with it the build's network and picture settings)
    for that profile."""
    try:
        if profile is None or master is None:
            import xbmcvfs
            profile = xbmcvfs.translatePath('special://profile/advancedsettings.xml')
            master = xbmcvfs.translatePath('special://masterprofile/advancedsettings.xml')
        return profile if profile and os.path.isfile(profile) else (master or '')
    except Exception:
        return ''


def ensure(path=None):
    """At start-up. Returns 'patched' | 'created' | 'already_set' | 'bad_xml' | 'unmatched' | 'no_profile'
    | 'read_failed' | 'write_failed'. Never raises."""
    path = path or _path()
    if not path:
        return 'no_profile'
    try:
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as handle:
                text = handle.read()
        else:
            text = None
    except Exception:
        return 'read_failed'
    if text is None:
        status, new = 'created', _NEW_FILE
    else:
        status, new = patched(text)
        if status != 'patched':
            return status
    tmp = path + '.povil.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as handle:
            handle.write(new)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except Exception:
            pass
        return 'write_failed'
    return status
