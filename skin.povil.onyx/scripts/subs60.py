"""The subtitle file behind what is on the screen.

MoranSubs leaves a record only for a subtitle it moved in time. One that already fitted has none, and the tools that
read the lines found nothing. Kodi names every subtitle it loaded after its file, so the file is found by that name."""
import json, os, re, time, urllib.parse
import xbmc, xbmcvfs

NAMES = ('.srt', '.vtt')
HEBREW = {'he', 'heb', 'iw', 'hebrew'}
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
        now = d['currentsubtitle'] if d.get('subtitleenabled') else {}
        name, language = (now.get('name') or '').strip(), now.get('language') or ''
    except (KeyError, TypeError, ValueError, AttributeError):
        return '', '', False
    mark = xbmc.getLocalizedString(21602).strip()   # "(External)": a file, not a track of the film
    outside = bool(mark) and name.endswith(mark)
    return re.sub(r'\s*\([^()]*\)\s*$', '', name).strip(), language, outside


def film():
    """The name of what is playing, as Kodi compares it with a subtitle's. A name they share is left out of what it shows:
    Film.2024.WEB.he.srt over Film.2024.WEB.mkv is shown with no name at all."""
    try:
        path = xbmc.Player().getPlayingFile().split('|')[0]
    except RuntimeError:
        return set()
    if '://' in path:
        path = path.split('?')[0]
    name = os.path.splitext(path.replace('\\', '/').rsplit('/', 1)[-1])[0].casefold()
    return {n for n in (name, urllib.parse.unquote(name)) if n}


def loaded(subs):
    name, language, outside = shown()
    want, bases = words(name), film()
    asked = '|'.join([name, language] + sorted(bases))
    # a track inside the film is called by a word or two; a file is called by its release or by an id
    if not outside and sum(map(len, want)) < 8:
        return None
    if memo[0] == asked:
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
                    names = [stem[len(b):] for b in bases if stem.casefold().startswith(b)] + ([stem] if want else [])
                    extra = min((x for x in (fits(want, words(n)) for n in names) if x is not None), default=None)
                    if extra is not None and e.is_file(follow_symlinks=False):
                        # a translation and the file it was made from may share the release's name: Kodi took the language from the file's
                        other = bool(HEBREW & set(words(stem)[-2:])) != (language in HEBREW)
                        found.append((other, extra, -e.stat().st_mtime, e.path))
        except OSError:
            continue
    if not found:
        memo[:] = [asked, time.monotonic() + 60]
        return None
    memo[:] = [asked, min(found)[-1]]
    return type(subs)(memo[1])
