# -*- coding: utf-8 -*-
"""Draw media/povil/phone.png: the settings tile "הטלפון כשלט ומקלדת" (a phone with a keyboard's keys and a wave).

    python gen_phone_icon.py ../../skin.povil.onyx/media/povil

White on transparent, drawn at 4x and reduced, as gen_icons.py draws the player's icons; run by hand (Pillow), the
picture is kept in the skin.
"""
import os
import sys

from PIL import Image, ImageDraw

SIZE, SS = 256, 4
S = SIZE * SS


def P(v):
    return int(round(v * SS))


def main():
    mask = Image.new('L', (S, S), 0)
    d = ImageDraw.Draw(mask)
    # the phone: a rounded body, its screen cut out
    d.rounded_rectangle((P(58), P(26), P(174), P(238)), P(22), fill=255)
    d.rounded_rectangle((P(70), P(50), P(162), P(200)), P(8), fill=0)
    d.rounded_rectangle((P(100), P(212), P(132), P(220)), P(4), fill=0)
    # three rows of keys on the screen
    for row, top in enumerate((124, 146, 168)):
        keys = 4 if row < 2 else 1
        if keys == 1:
            d.rounded_rectangle((P(86), P(top), P(146), P(top + 14)), P(4), fill=255)
            continue
        for k in range(keys):
            left = 80 + k * 19
            d.rounded_rectangle((P(left), P(top), P(left + 14), P(top + 14)), P(3), fill=255)
    # a text line at the top of the screen
    d.rounded_rectangle((P(82), P(68), P(150), P(84)), P(5), fill=255)
    # the wave, to the television
    for r, w in ((26, 9), (46, 9)):
        d.arc((P(184 - r), P(60 - r), P(184 + r), P(60 + r)), 200, 340, fill=255, width=P(w))
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    icon = Image.new('RGBA', (SIZE, SIZE), (255, 255, 255, 0))
    icon.putalpha(mask)
    path = os.path.join(sys.argv[1], 'phone.png')
    icon.save(path, optimize=True)
    print('phone icon drawn: %s' % path)


if __name__ == '__main__':
    main()
