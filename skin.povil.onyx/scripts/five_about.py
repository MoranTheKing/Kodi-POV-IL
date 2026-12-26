# -*- coding: utf-8 -*-
"""Which film the window in front of the viewer is about, for the world of the giants (five5.py): its name, its picture and its poster, and who may be next, so they are drawn meanwhile."""


def about(put, now, others=(), name=''):
    say = lambda v: ' '.join((v or '').replace(u'\u00a6', ' ').replace('[CR]', ' ').split())
    look = lambda d: next((d[k] for k in ('bg', 'fanart', 'scene') if d.get(k)), '')
    now = now or {}
    name, bg, poster = say(name or now.get('title')), look(now), now.get('poster') or ''
    if not str(bg).startswith(('http', 'image://')):          # (a picture of the skin's: nobody stands in it)
        bg = ''
    put('fivep', bg)
    put('fiveq', poster)
    put('five3', u'\u00a6'.join([poster] + [x for d in others if d and look(d) for x in (say(d.get('title')), look(d), d.get('poster') or '')]))
    put('five', name + u'\u00a6' + bg if name and bg else '')
