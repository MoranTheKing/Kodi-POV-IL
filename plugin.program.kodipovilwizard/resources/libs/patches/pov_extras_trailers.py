"""POV Extras -> Trailer. Keep the selected video's identity and its Unicode title."""
import json
import re

_ID = re.compile(r'[A-Za-z0-9_-]{11}')
_TYPES = {'Trailer': 'טריילר', 'Teaser': 'טיזר', 'Clip': 'קטע', 'Featurette': 'מאחורי הקלעים',
          'Behind the Scenes': 'מאחורי הקלעים', 'Bloopers': 'פספוסים', 'Opening Credits': 'פתיח'}
_LANGS = {'he': 'עברית', 'en': 'אנגלית'}
_URL = 'plugin://plugin.video.youtube/play/?video_id=%s'


def _text(value):
    # A title is plain text, never Kodi formatting or a label split across rows.
    text = str(value or '').replace('[', '(').replace(']', ')')
    return ' '.join(text.split())


def _order(video, language):
    kind = video.get('type')
    # Keep clips and other extras available below the trailers and teasers.
    return (kind not in ('Trailer', 'Teaser'), video.get('iso_639_1') != language,
            kind != 'Trailer', str(video.get('published_at') or ''))


def choose(videos, poster, language, select, heading):
    """Use only POV's existing metadata. Never start an alternative after Cancel or a playback error."""
    language = (language or 'en')[:2].lower()
    hebrew = language == 'he'
    candidates = [v for v in videos if isinstance(v, dict) and v.get('site') == 'YouTube'
                  and _ID.fullmatch(str(v.get('key') or ''))]
    keys, items, seen = [], [], set()
    for video in sorted(candidates, key=lambda v: _order(v, language)):
        key = str(video['key'])
        if key in seen:
            continue
        seen.add(key)
        keys.append(key)
        kind = _text(video.get('type')) or ('סרטון' if hebrew else 'Video')
        lang = _text(video.get('iso_639_1')).lower()
        if hebrew:
            kind = _TYPES.get(kind, kind)
        tag = _LANGS.get(lang, lang.upper()) if hebrew else lang.upper()
        title = _text(video.get('name'))
        if not any(c.isalnum() for c in title) or re.match(r'https?://\S+$', title, re.I):
            title = '%s %d' % (kind, len(keys))
        if hebrew and lang == 'he' and 'עברית' not in title:
            title = 'עברית  ·  ' + title
        items.append({'line1': title, 'line2': '  ·  '.join(filter(None, (kind, tag, 'YouTube'))),
                      'icon': poster})
    if not keys:
        return None
    if len(keys) == 1:
        return _URL % keys[0]
    selected = select(keys, items=json.dumps(items, ensure_ascii=False),
                      heading='בחירת טריילר' if hebrew else heading)
    return _URL % selected if selected in seen else 'canceled'
