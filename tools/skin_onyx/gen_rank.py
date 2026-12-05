# -*- coding: utf-8 -*-
"""The giant hollow numerals of a ranked row ("Top 10") of skin.povil.onyx.

    python gen_rank.py ../../skin.povil.onyx          (needs Pillow)

Kodi draws text filled, never as an outline, so each place is a picture: media/povil/rank/<n>.png, white on clear --
the skin tints it (faint at rest, gold on the title in focus) and shows the one named by the item's povil_rank
(gen_home.py item_layout). The owner chose this look from four mock-ups of the home (Dec 2026: "2", the marquee).
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

SIZE = 300                      # the font's size: a digit stands about 215 px tall
STROKE = 7
PAD = 12
LAST = 30                       # a ranked row of a service's page lists twenty titles and a "more" tile
# Two digits stand close and narrow (the owner, Dec 2026: on the 10th title "only the 0 shows, not the 1" -- the wide
# picture shrank into the room beside the poster and its "1" stood behind the poster). gen_home.py gives them a room
# of their own that starts at the poster's edge.
TWO_OVERLAP = 0.22              # of the font's size
TWO_CONDENSE = 0.55             # the width of a two-digit picture, drawn narrower (nearer the height of one digit)


def numeral(font, text):
    probe = ImageDraw.Draw(Image.new('L', (10, 10)))
    widths, boxes = [], []
    for ch in text:
        box = probe.textbbox((0, 0), ch, font=font, stroke_width=STROKE)
        boxes.append(box)
        widths.append(box[2] - box[0])
    top = min(b[1] for b in boxes)
    bottom = max(b[3] for b in boxes)
    overlap = int(SIZE * TWO_OVERLAP) if len(text) > 1 else 0      # two digits stand close, as one number
    width = sum(widths) - overlap * (len(text) - 1) + 2 * PAD
    height = bottom - top + 2 * PAD
    solid = Image.new('L', (width, height), 0)
    hollow = Image.new('L', (width, height), 0)
    x = PAD
    for ch, box, w in zip(text, boxes, widths):
        for layer, stroke in ((solid, STROKE), (hollow, 0)):
            ImageDraw.Draw(layer).text((x - box[0], PAD - top), ch, font=font, fill=255, stroke_width=stroke, stroke_fill=255)
        x += w - overlap
    # the outline alone: the stroked shape with the letter's own body cut out of it
    alpha = Image.eval(Image.merge('LA', (solid, hollow)).split()[0], lambda v: v)
    px, cut = alpha.load(), hollow.load()
    for yy in range(height):
        for xx in range(width):
            if cut[xx, yy]:
                px[xx, yy] = max(0, px[xx, yy] - cut[xx, yy])
    out = Image.new('RGBA', (width, height), (255, 255, 255, 0))
    out.putalpha(alpha)
    if len(text) > 1:
        out = out.resize((int(width * TWO_CONDENSE), height), Image.LANCZOS)
    return out


def main():
    skin = sys.argv[1]
    font = ImageFont.truetype(os.path.join(skin, 'fonts', 'Heebo-Bold.ttf'), SIZE)
    folder = os.path.join(skin, 'media', 'povil', 'rank')
    os.makedirs(folder, exist_ok=True)
    for n in range(1, LAST + 1):
        numeral(font, str(n)).save(os.path.join(folder, '%d.png' % n), optimize=True)
    print('rank numerals: 1-%d' % LAST)


if __name__ == '__main__':
    main()
