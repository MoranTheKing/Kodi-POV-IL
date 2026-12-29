"""No question of the YouTube add-on's own before somebody's first trailer (Wizard 0.5.121)."""
YOUTUBE = 'plugin.video.youtube'
ASKS, ASKED = 'kodion.setup_wizard', 'kodion.setup_wizard.forced_runs'


def no_first_question(addon, folder):
    """The add-on asks "Setup Wizard? Configure settings?" once, at its first use: in this build that is the first trailer
    somebody opens from a film's window. Its own settings are what a "no" leaves, so that question counts as asked. It has to
    be looked at in every start: an update of the add-on brings the question back, for Kodi keeps a value that equals the
    add-on's default as "the default". A question that a later version puts to everybody again stays that version's own."""
    import os
    import re
    if (addon.getSetting(ASKED) or '0') != '0':
        return False
    code = os.path.join(folder, 'resources', 'lib', 'youtube_plugin', 'kodion', 'settings', 'abstract_settings.py')
    with open(code, encoding='utf-8') as f:
        since = re.findall(r'^ +run_required = (\d+)\s*$', f.read(), re.M)
    if len(since) != 1:                         # (it asks in another way now)
        return False
    addon.setSetting(ASKS, 'false')
    addon.setSetting(ASKED, since[0])           # (last: it says that this is done)
    return True


def run(log):
    import xbmc
    import xbmcaddon
    import xbmcvfs
    if xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % YOUTUBE):
        addon = xbmcaddon.Addon(YOUTUBE)
        if no_first_question(addon, xbmcvfs.translatePath(addon.getAddonInfo('path'))):
            log("the YouTube add-on's first question counts as asked")
