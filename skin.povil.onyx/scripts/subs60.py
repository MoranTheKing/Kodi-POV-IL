"""The subtitle file behind what is on the screen.

MoranSubs leaves a record only for a subtitle it moved in time. One that already fitted has none, and the tools that
read the lines found nothing. Kodi names every subtitle it loaded after its file, so the file is found by that name."""
import json, os, re, time
import xbmc, xbmcvfs

NAMES = ('.srt', '.vtt')
SMALL = {'forced', 'default', 'sdh', 'cc', 'hebrew', 'english', 'povil', 'rtl', 'external'}
memo = [None, None]   # the name on the screen, and its file (or when to look again)


def words(text):
    return [w for w in re.split(r'[\s.\-_]+', text.casefold()) if w]


def fits(want, have):
    """How many words of the file's name Kodi left out (languages and flags only), or None when it is another file."""
    at, extra = 0, 0
    for w in have:
        if at < len(want) and w == want[at]:
            at += 1
        elif w in SMALL or re.fullmatch(r'[a-z]{2,3}', w):
            extra += 1
        else:
            return None
    return extra if at == len(want) else None


def shown():
    try:
        d = json.loads(xbmc.executeJSONRPC(json.dumps(dict(jsonrpc='2.0', id=1, method='Player.GetProperties',
                       params=dict(playerid=1, properties=['currentsubtitle', 'subtitleenabled'])))))['result']
        name = d['currentsubtitle'].get('name') or '' if d.get('subtitleenabled') else ''
    except (KeyError, TypeError, ValueError, AttributeError):
        return ''
    return re.sub(r'\s*\([^()]*\)\s*$', '', name).strip()


def loaded(subs):
    name = shown()
    want = words(name)
    # a track inside the film is called by a word or two; a file is called by its release or by an id
    if sum(map(len, want)) < 8:
        return None
    if memo[0] == name:
        if isinstance(memo[1], float):   # no file by this name a moment ago: six folders are not read again every few seconds
            if time.monotonic() < memo[1]:
                return None
        elif os.path.isfile(memo[1]):
            return type(subs)(memo[1])
    found = []
    temp = xbmcvfs.translatePath('special://temp/')
    for folder in (subs / 'Cached_subs_v2', subs / 'cache', subs / 'cache' / 'translated', subs / 'Downloaded_subs', subs / 'trans_subs', type(subs)(temp)):
        try:
            with os.scandir(str(folder)) as rows:
                for e in rows:
                    stem, ext = os.path.splitext(e.name)
                    if ext.lower() not in NAMES:
                        continue
                    extra = fits(want, words(stem))
                    if extra is not None and e.is_file(follow_symlinks=False):
                        found.append((extra, -e.stat().st_mtime, e.path))
        except OSError:
            continue
    if not found:
        memo[:] = [name, time.monotonic() + 60]
        return None
    memo[:] = [name, min(found)[2]]
    return type(subs)(memo[1])
