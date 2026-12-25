# -*- coding: utf-8 -*-
"""Draw the player (OSD) icons of skin.povil.onyx into media/povil/osd.

    python gen_icons.py ../../skin.povil.onyx/media/povil

Each icon is drawn at 4x and reduced: <name>.png is the white icon alone,
<name>_nf.png the player's button at rest (the icon on a glass chip),
<name>_fo.png the focused button (a gold disc with a dark icon), and for
play and pause <name>_hi.png, the main button at rest (a light disc).
"""
import math
import os
import sys

from PIL import Image, ImageDraw

OUT = os.path.join(sys.argv[1], 'osd')
os.makedirs(OUT, exist_ok=True)
SIZE, SS = 96, 4
S = SIZE * SS
GOLD = (217, 183, 126, 255)
INK = (23, 19, 13, 255)
WHITE = (255, 255, 255, 255)


def P(v):
    return v * SS


def canvas():
    return Image.new('L', (S, S), 0)


def tri(d, pts):
    d.polygon([(P(x), P(y)) for x, y in pts], fill=255)


def rbar(d, x0, y0, x1, y1, r):
    d.rounded_rectangle((P(x0), P(y0), P(x1), P(y1)), P(r), fill=255)


def ring(d, cx, cy, r, w, start=0, end=360):
    d.arc((P(cx - r), P(cy - r), P(cx + r), P(cy + r)), start, end, fill=255, width=P(w))


def play(d):
    tri(d, [(36, 26), (36, 70), (72, 48)])


def pause(d):
    rbar(d, 31, 27, 42, 69, 3)
    rbar(d, 54, 27, 65, 69, 3)


def stop(d):
    rbar(d, 31, 31, 65, 65, 5)


def rewind(d):
    tri(d, [(48, 30), (48, 66), (24, 48)])
    tri(d, [(72, 30), (72, 66), (48, 48)])


def forward(d):
    tri(d, [(24, 30), (24, 66), (48, 48)])
    tri(d, [(48, 30), (48, 66), (72, 48)])


def subtitles(d):
    d.rounded_rectangle((P(18), P(26), P(78), P(70)), P(9), outline=255, width=P(4))
    rbar(d, 27, 44, 47, 49, 2)
    rbar(d, 52, 44, 69, 49, 2)
    rbar(d, 27, 55, 39, 60, 2)
    rbar(d, 44, 55, 69, 60, 2)


def subset(d):
    """The box of the subtitles with a small gear at its corner: how the subtitles look."""
    d.rounded_rectangle((P(17), P(24), P(75), P(66)), P(9), outline=255, width=P(4))
    rbar(d, 26, 40, 45, 45, 2)
    rbar(d, 50, 40, 66, 45, 2)
    rbar(d, 26, 51, 37, 56, 2)
    rbar(d, 42, 51, 66, 56, 2)
    cx, cy = 68, 63
    d.ellipse((P(cx - 19), P(cy - 19), P(cx + 19), P(cy + 19)), fill=0)
    pts = []
    for i in range(32):
        a = 2 * math.pi * (i + .5) / 32
        r = 15.5 if i % 4 in (1, 2) else 11
        pts.append((P(cx + r * math.cos(a)), P(cy + r * math.sin(a))))
    d.polygon(pts, fill=255)
    d.ellipse((P(cx - 4.6), P(cy - 4.6), P(cx + 4.6), P(cy + 4.6)), fill=0)


def audio(d):
    tri(d, [(22, 40), (34, 40), (48, 28), (48, 68), (34, 56), (22, 56)])
    ring(d, 50, 48, 12, 4, -55, 55)
    ring(d, 50, 48, 22, 4, -55, 55)


def source(d):
    # two arrows: right on top, left below
    rbar(d, 24, 34, 62, 39, 2)
    tri(d, [(60, 26), (74, 36.5), (60, 47)])
    rbar(d, 34, 57, 72, 62, 2)
    tri(d, [(36, 49), (22, 59.5), (36, 70)])


def episodes(d):
    for y in (32, 46, 60):
        rbar(d, 22, y, 30, y + 6, 3)
        rbar(d, 36, y, 74, y + 6, 3)


def channels(d):
    """A television: the screen, its two aerials and its stand (the channel list)."""
    d.rounded_rectangle((P(18), P(32), P(78), P(70)), P(6), outline=255, width=P(5))
    d.line((P(36), P(18), P(48), P(31)), fill=255, width=P(4))
    d.line((P(60), P(18), P(48), P(31)), fill=255, width=P(4))
    rbar(d, 34, 74, 62, 79, 2)


def sync(d):
    ring(d, 48, 50, 20, 4)
    rbar(d, 46, 37, 50, 52, 2)
    rbar(d, 46, 48, 60, 52, 2)
    rbar(d, 42, 22, 54, 27, 2)


def settings(d):
    cx, cy, r1, r2, teeth = 48, 48, 26, 19, 8
    pts = []
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4)
        r = r1 if (i % 4) in (1, 2) else r2
        pts.append((P(cx + r * math.cos(a)), P(cy + r * math.sin(a))))
    d.polygon(pts, fill=255)
    d.ellipse((P(cx - 8), P(cy - 8), P(cx + 8), P(cy + 8)), fill=0)


def info(d):
    ring(d, 48, 48, 26, 4)
    d.ellipse((P(45), P(31), P(51), P(37)), fill=255)
    rbar(d, 45, 42, 51, 65, 2)


def skipback(d):
    ring(d, 48, 50, 22, 4, 110, 400)
    tri(d, [(30, 20), (30, 40), (14, 30)])


def skipfwd(d):
    ring(d, 48, 50, 22, 4, 140, 430)
    tri(d, [(66, 20), (66, 40), (82, 30)])


def _subtitle_lines(d, top):
    rbar(d, 24, top, 44, top + 6, 3)
    rbar(d, 50, top, 72, top + 6, 3)
    rbar(d, 24, top + 12, 36, top + 18, 3)
    rbar(d, 42, top + 12, 72, top + 18, 3)


def power(d):
    """The power sign: a ring open at the top with a bar through the opening."""
    ring(d, 48, 50, 24, 5, start=-60, end=240)
    rbar(d, 45, 20, 51, 50, 3)


def subup(d):
    """Two subtitle lines with an arrow above them: the subtitles move up."""
    tri(d, [(48, 16), (32, 36), (64, 36)])
    _subtitle_lines(d, 48)


def subdown(d):
    """Two subtitle lines with an arrow under them: the subtitles move down."""
    _subtitle_lines(d, 22)
    tri(d, [(48, 80), (32, 60), (64, 60)])


def previous(d):
    """A bar and a triangle pointing at it: the chapter or the episode before."""
    rbar(d, 24, 30, 31, 66, 2)
    tri(d, [(72, 30), (72, 66), (36, 48)])


def next_(d):
    """A triangle and the bar it points at: the chapter or the episode after."""
    tri(d, [(24, 30), (24, 66), (60, 48)])
    rbar(d, 65, 30, 72, 66, 2)


def _lens(d):
    ring(d, 42, 42, 18, 5)
    d.line((P(55), P(55), P(74), P(74)), fill=255, width=P(7))


def zoomin(d):
    """A magnifying glass with a plus: the picture larger (player styles of the build)."""
    _lens(d)
    rbar(d, 33, 40, 51, 44, 2)
    rbar(d, 40, 33, 44, 51, 2)


def zoomout(d):
    """A magnifying glass with a minus: the picture smaller."""
    _lens(d)
    rbar(d, 33, 40, 51, 44, 2)


def search(d):
    """A magnifying glass: look for something (subtitles)."""
    _lens(d)


def layout(d):
    """Four tiles: another player style."""
    for x0, y0 in ((22, 22), (52, 22), (22, 52), (52, 52)):
        rbar(d, x0, y0, x0 + 22, y0 + 22, 4)


ICONS = dict(play=play, pause=pause, stop=stop, rewind=rewind, forward=forward, subtitles=subtitles,
             audio=audio, source=source, episodes=episodes, sync=sync, settings=settings, info=info,
             skipback=skipback, skipfwd=skipfwd, subup=subup, subdown=subdown, power=power,
             previous=previous, next=next_, zoomin=zoomin, zoomout=zoomout, layout=layout, search=search,
             channels=channels, subset=subset)

for name, draw in ICONS.items():
    mask = canvas()
    draw(ImageDraw.Draw(mask))
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    white = Image.new('RGBA', (SIZE, SIZE), (255, 255, 255, 0))
    white.putalpha(mask)
    white.save(os.path.join(OUT, name + '.png'), optimize=True)
    disc = Image.new('L', (S, S), 0)
    ImageDraw.Draw(disc).ellipse((0, 0, S - 1, S - 1), fill=255)
    disc = disc.resize((SIZE, SIZE), Image.LANCZOS)
    fo = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    fo.paste(Image.new('RGBA', (SIZE, SIZE), GOLD), (0, 0), disc)
    fo.paste(Image.new('RGBA', (SIZE, SIZE), INK), (0, 0), mask)
    fo.save(os.path.join(OUT, name + '_fo.png'), optimize=True)
    # The player's button at rest: a glass chip -- a faint disc with a hairline -- under the white icon
    # (the owner, Nov 2026: "the player looks dated"; bare icons on the picture were lost on a bright scene)
    glass = Image.new('L', (S, S), 0)
    gd = ImageDraw.Draw(glass)
    gd.ellipse((P(1), P(1), S - P(1) - 1, S - P(1) - 1), fill=96)
    gd.ellipse((P(2.5), P(2.5), S - P(2.5) - 1, S - P(2.5) - 1), fill=40)
    glass = glass.resize((SIZE, SIZE), Image.LANCZOS)
    nf = Image.new('RGBA', (SIZE, SIZE), (255, 255, 255, 0))
    nf.putalpha(glass)
    nf = Image.alpha_composite(nf, white)
    nf.save(os.path.join(OUT, name + '_nf.png'), optimize=True)
    if name in ('play', 'pause'):
        # the main button at rest: a light disc with a dark icon, a size above the others
        hi = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
        hi.paste(Image.new('RGBA', (SIZE, SIZE), (245, 242, 236, 235)), (0, 0), disc)
        hi.paste(Image.new('RGBA', (SIZE, SIZE), INK), (0, 0), mask)
        hi.save(os.path.join(OUT, name + '_hi.png'), optimize=True)
print('icons:', ', '.join(ICONS))
