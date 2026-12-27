# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# "Is this add-on installed?" -- asked without making Kodi log an error.
#
# WHY THIS FILE EXISTS. The obvious presence test is
#
#     try:
#         xbmcaddon.Addon(other_id)
#         return True
#     except Exception:
#         return False
#
# and it works. It also leaves a line in the Kodi log every time the answer is
# no, because Kodi writes
#
#     EXCEPTION: Unknown addon id 'plugin.video.umbrella'.
#
# at ERROR level BEFORE raising. Catching the exception does not unwrite the
# line. Five sites in this add-on asked that question at startup about add-ons
# a device may perfectly well not have -- Umbrella, CocoScrapers -- so a device
# without them collected a fistful of red lines on every boot for a question
# whose answer was "no, and that is fine".
#
# That is not cosmetic. Users open the wizard's "Viewing Errors in Log" screen,
# see red, and report a broken build. Two did, and the real defect in the same
# log was a sixth line that scrolled past unnoticed.
#
# THE DISK IS THE ANSWER. An add-on Kodi knows about has a directory with an
# addon.xml under one of the add-on roots. Reading that is silent, needs no
# add-on manager lookup, and cannot raise.
#
# WHAT THIS DELIBERATELY DOES NOT ANSWER: whether the add-on is ENABLED, or
# usable right now. A disabled add-on is still on disk, so a device with
# Umbrella installed and switched off still gets the error line from a caller
# that goes on to construct the Addon. For "is it usable this instant", see
# pov_reload._is_resolvable, which exists because during a disable/enable
# cycle the answer changes twice in two seconds.
#
# BOTH ROOTS, NOT ONE. This checked only special://home/addons, with a note
# saying that anything asking about an add-on that could live in the Kodi
# package "has to widen this rather than assume it already covers them". Two
# callers then did exactly that -- the MDBList and Trakt mirrors ask about POV
# -- and pov_reload._is_installed has walked BOTH roots for that same id since
# it was written. Left narrow, a device with POV under special://xbmc/addons
# would answer "not installed" and both mirrors would return 'no_pov' on every
# pass, forever, without a single log line: the caller says nothing for that
# answer. A silent, permanent feature loss in a helper added to remove log
# noise.

import os
import re

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None


# In lookup order. special://home is where a user or a build installs; the
# second is where the Kodi package's own bundled add-ons live.
ADDON_ROOTS = ('special://home/addons/', 'special://xbmc/addons/')


def _version(folder):
    """The version in an add-on's folder, '' when there is no add-on in it."""
    try:
        with open(os.path.join(folder, 'addon.xml'), 'rb') as source:
            found = re.search(r'<addon\b[^>]*?\sversion\s*=\s*["\']([^"\']+)', source.read(65536).decode('utf-8', 'replace'), re.S)
        return found.group(1) if found else ''
    except OSError:
        return ''


def _newer(a, b):
    """Is version a higher than b, as Kodi counts?"""
    def key(text):
        return [(2, int(p), '') if p.isdigit() else (0, 0, '') if p == '~' else (1, 1, p.lower())
                for p in re.findall(r'\d+|[A-Za-z]+|~', text)] + [(1, 0, '')]
    return key(a) > key(b)


def place(translate, path):
    """`translate(path)` for a special://home/addons/<id>/... path -- or the same file in the app's own copy, when that
    is the one Kodi uses (the Kodi 22 app carries the build inside; Kodi takes the higher version, and the viewer's copy
    when they are equal). Never raises more than `translate` does."""
    own = translate(path)
    home, app = ADDON_ROOTS
    if path.startswith(home):
        addon = path[len(home):].split('/', 1)[0]
        try:
            inside = _version(translate(app + addon)) if addon else ''
            if inside:
                theirs = _version(translate(home + addon))
                if not theirs or _newer(inside, theirs):
                    return translate(app + path[len(home):])
        except Exception:
            pass
    return own


def own_lib(vfs):
    """The Python text with which a hook of ours in somebody else's add-on names this add-on's resources/lib. `vfs` is
    what xbmcvfs is called there. In the Kodi 22 app this add-on is inside the app until its first live update."""
    lib = 'addons/service.subtitles.kodipovilai/resources/lib'
    try:
        inside = os.path.isfile(xbmcvfs.translatePath('special://xbmc/addons/service.subtitles.kodipovilai/addon.xml'))
    except Exception:
        inside = False
    if not inside:
        return "%s.translatePath('special://home/%s')" % (vfs, lib)
    return ("%s.translatePath('special://%%s/%s' %% ('home' if %s.exists("
            "'special://home/addons/service.subtitles.kodipovilai/povil-live.txt') else 'xbmc'))" % (vfs, lib, vfs))


def addon_dir(addon_id):
    """The directory the add-on's files are in, or '' if it is not there.

    Returns the FIRST root that actually has an addon.xml, so callers get a
    path they can read rather than a path that may not exist. '' means "not
    found in any root", which is also what an unreadable filesystem gives --
    both answers mean the same thing to every caller here.
    """
    if xbmcvfs is None or not addon_id:
        return ''
    # AN ID IS A NAME, NOT A PATH. os.path.join throws the base away the
    # moment the second argument is absolute, so `addon_dir('/etc/whatever')`
    # would resolve OUTSIDE both roots and answer "installed" for anything
    # with an addon.xml there. Every caller in this build passes a hardcoded
    # literal, so this is not reachable today -- which is exactly the moment
    # to close it, rather than after somebody wires a setting to it.
    if (os.path.isabs(addon_id) or '/' in addon_id or '\\' in addon_id
            or addon_id in ('.', '..')):
        return ''
    best = ''
    for root in ADDON_ROOTS:
        try:
            base = xbmcvfs.translatePath(root)
            candidate = os.path.join(base, addon_id)
            if os.path.isfile(os.path.join(candidate, 'addon.xml')):
                # the app's own copy only when it is the higher version: that is the one Kodi uses
                if not best or _newer(_version(candidate), _version(best)):
                    best = candidate
        except Exception:
            continue
    return best


def installed(addon_id):
    """True when the add-on's files are on disk. Never raises, never logs."""
    return bool(addon_dir(addon_id))


def addon(addon_id):
    """The Addon object, or None -- without an error line when it is absent.

    The construction is still guarded: `installed` says the files are there,
    which is not the same as Kodi being willing to hand out an Addon for them
    (mid-cycle, mid-install, a broken addon.xml). When that happens the error
    line is worth having, because then something really is wrong.
    """
    if not installed(addon_id):
        return None
    try:
        import xbmcaddon
        return xbmcaddon.Addon(addon_id)
    except Exception:
        return None
