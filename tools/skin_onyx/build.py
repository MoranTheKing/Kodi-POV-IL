# -*- coding: utf-8 -*-
"""Regenerate every generated part of skin.povil.onyx, in order.

    python build.py            (from tools/skin_onyx)

Home.xml + Includes_POVIL_Home.xml + RTL timers, the views, then the player
and Kodi's settings screens (their variables are appended to
Includes_POVIL_Home.xml, so they run after the home).
Textures and fonts are separate: gen_textures.py, gen_settings_textures.py, gen_icons.py, gen_ratings.py, gen_fonts.py
(they need Pillow and fontTools; the XML generators use the standard library
only, so the tests can run them anywhere).
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.normpath(os.path.join(HERE, '..', '..', 'skin.povil.onyx'))
for script in ('gen_strings.py', 'patch_onyx.py', 'gen_home.py', 'gen_standalone.py', 'gen_views.py', 'gen_lists.py', 'gen_pvr.py', 'gen_year.py', 'gen_phone.py', 'gen_sync.py', 'gen_osd.py', 'gen_info.py', 'gen_dialogs.py',
               'gen_settings.py'):
    subprocess.run([sys.executable, os.path.join(HERE, script), SKIN], cwd=HERE, check=True)
