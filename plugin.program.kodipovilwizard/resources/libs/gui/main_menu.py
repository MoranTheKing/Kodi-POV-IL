################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#                                                                              #
#  This Program is free software; you can redistribute it and/or modify        #
#  it under the terms of the GNU General Public License as published by        #
#  the Free Software Foundation; either version 2, or (at your option)         #
#  any later version.                                                          #
#                                                                              #
#  This Program is distributed in the hope that it will be useful,             #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of              #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the                #
#  GNU General Public License for more details.                                #
#                                                                              #
#  You should have received a copy of the GNU General Public License           #
#  along with XBMC; see the file COPYING.  If not, write to                    #
#  the Free Software Foundation, 675 Mass Ave, Cambridge, MA 02139, USA.       #
#  http://www.gnu.org/copyleft/gpl.html                                        #
################################################################################

import os

from resources.libs.common import directory
from resources.libs.common.config import CONFIG


class MainMenu:

    def app_listing(self, errors):
        """The menu of the Kodi 22 app: the build is part of the app, so there is no build here to install, wipe or replace."""
        from resources.libs import live_update
        from resources.libs.common import tools
        entries = [('מי צופה? — פרופילים', {'mode': 'profiles'}, CONFIG.ICONSETTINGS),
                   ('בדיקת עדכונים עכשיו', {'mode': 'install', 'action': 'quick_update'}, CONFIG.ICONBUILDS),
                   ('החלפת סקין', {'mode': 'install', 'action': 'build_switch_skin'}, CONFIG.ICONBUILDS),
                   ('חיבור שירותים (Account Manager)', {'mode': 'run_acctmgr'}, CONFIG.ICONMAINT),
                   ('סנכרון בין מכשירים (Google Drive)', {'mode': 'cloud_sync'}, CONFIG.ICONMAINT)]
        if tools.platform() in ('android', 'windows'):
            entries.append(('העברת החשבונות וההיסטוריה מהבילד הקודם', {'mode': 'moving'}, CONFIG.ICONSAVE))
        if not live_update.here('plugin.video.otaku'):
            entries.append(('הוספת Otaku, תוסף האנימה', {'mode': 'install', 'action': 'bring', 'name': 'plugin.video.otaku'}, CONFIG.ICONADDONS))
        if not live_update.here(live_update.UMBRELLA):
            entries.append(('הוספת Umbrella, עוד תוסף לסרטים וסדרות', {'mode': 'install', 'action': 'install_umbrella'}, CONFIG.ICONADDONS))
        entries += [('שחזור הגדרות קודי של הבילד', {'mode': 'restore_kodi_settings'}, CONFIG.ICONMAINT),
                    ('בדיקת גרסת קודי', {'mode': 'install', 'action': 'kodi_version_update_check', 'kodi_version_update_check_manual': 'true'},
                     CONFIG.ICONBUILDS)]
        for label, where, icon in entries:
            directory.add_file(label, where, icon=icon, themeit=CONFIG.THEME1)
        directory.add_separator()
        directory.add_dir('תפריט שמירת נתונים', {'mode': 'savedata'}, icon=CONFIG.ICONSAVE, themeit=CONFIG.THEME1)
        directory.add_dir('תחזוקה', {'mode': 'maint'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        directory.add_file('שגיאות בלוג: {0}'.format(errors or 'אין'), {'mode': 'viewerrorlog'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        if errors > 0:
            directory.add_file('השגיאה האחרונה בלוג', {'mode': 'viewerrorlast'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        directory.add_file('הגדרות האשף', {'mode': 'settings', 'name': CONFIG.ADDON_ID}, icon=CONFIG.ICONSETTINGS, themeit=CONFIG.THEME1)

    def get_listing(self):
        from resources.libs import check
        from resources.libs.common import logging
        from resources.libs.common import tools

        errors = int(logging.error_checking(count=True))
        errorsfound = str(errors) + ' Error(s) Found' if errors > 0 else 'None Found'

        # KODI-POV-IL - the wizard self-updates through ModularUpdater
        # (manifest.json) now, not the retired build.txt, so just show the
        # current version (the startup OTA pass bumps it when a new one ships).
        directory.add_file('{0} [v{1}]'.format(CONFIG.ADDONTITLE, CONFIG.ADDON_VERSION), themeit=CONFIG.THEME2)
        from resources.libs.patches import povil_place
        if povil_place.inside():
            return self.app_listing(errors)
        if tools.platform() in ('android', 'windows'):
            directory.add_file('הבילד עם קודי 22: האפליקציה החדשה', {'mode': 'new_app'}, icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME1)
        directory.add_file('מי צופה? — פרופילים', {'mode': 'profiles'}, icon=CONFIG.ICONSETTINGS, themeit=CONFIG.THEME1)
        if len(CONFIG.BUILDNAME) > 0:
            version = check.check_build(CONFIG.BUILDNAME, 'version')
            build = '{0} (v{1})'.format(CONFIG.BUILDNAME, CONFIG.BUILDVERSION)
            ##############################################################################################
            # KODI-RD-IL
            if not version:
                build = '{0} [COLOR red][B][הבילד לא קיים יותר, אנא התקן בילד מחדש][/B][/COLOR]'.format(build, version)
                directory.add_dir(build, {'mode': 'viewbuild', 'name': CONFIG.BUILDNAME}, themeit=CONFIG.THEME4)
            ##############################################################################################
            else:
                if version > CONFIG.BUILDVERSION:
                    build = '{0} [COLOR red][B][עדכן לגרסה v{1}][/B][/COLOR]'.format(build, version)
                directory.add_dir(build, {'mode': 'viewbuild', 'name': CONFIG.BUILDNAME}, themeit=CONFIG.THEME4)
                
                ##############################################################################################
                # KODI-RD-IL BUILD SWITCH SKIN
                directory.add_dir('החלף סקין בבילד', {'mode': 'install', 'action': 'build_switch_skin'}, icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME1)
                ##############################################################################################
                # KODI-POV-IL UMBRELLA PILOT (opt-in; see wizard.install_umbrella_pilot)
                directory.add_dir('התקן Umbrella (ניסיוני)', {'mode': 'install', 'action': 'install_umbrella'}, icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME1)
                ##############################################################################################
                # KODI-POV-IL ACCOUNT MANAGER PILOT (opt-in; see wizard.install_acctmgr_pilot)
                directory.add_dir('חיבור שירותים (Account Manager)', {'mode': 'run_acctmgr'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
                # KODI-POV-IL - sync between devices through the viewer's own Google Drive (cloud_sync): from every skin,
                # not only Onyx's settings tile
                directory.add_file('סנכרון בין מכשירים (Google Drive)', {'mode': 'cloud_sync'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
                ##############################################################################################
                
            # KODI-POV-IL - Kodi's own settings back to the build's (see gui_repair),
            # from the Wizard's own seed: also when the online build check fails.
            directory.add_file('שחזור הגדרות קודי של הבילד', {'mode': 'restore_kodi_settings'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
            from resources.libs.gui.build_menu import BuildMenu
            themefile = BuildMenu().theme_count(CONFIG.BUILDNAME)
            if themefile:
                directory.add_file('None' if CONFIG.BUILDTHEME == "" else CONFIG.BUILDTHEME, {'mode': 'theme', 'name': CONFIG.BUILDNAME},
                                   themeit=CONFIG.THEME5)
        else:
            directory.add_dir('None', {'mode': 'builds'}, themeit=CONFIG.THEME4)
        directory.add_separator()
        directory.add_dir('התקן בילד', {'mode': 'builds'}, icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME1)
        #if tools.open_url(CONFIG.ADDONFILE, check=True) or os.path.exists(os.path.join(CONFIG.ADDON_PATH, 'resources', 'text', 'addons.json')):
        #    directory.add_dir('Addon Installer', {'mode': 'addons'}, icon=CONFIG.ICONADDONS, themeit=CONFIG.THEME1)
        directory.add_dir('תפריט שמירת נתונים', {'mode': 'savedata'}, icon=CONFIG.ICONSAVE, themeit=CONFIG.THEME1)
        ##############################################################################################
        # KODI-RD-IL
        if tools.platform() in ['android', 'windows'] or CONFIG.DEVELOPER == 'true':
            directory.add_separator('בדיקת גרסת קודי')
            directory.add_file('בדיקת גרסת קודי', {'mode': 'install', 'action': 'kodi_version_update_check', 'kodi_version_update_check_manual': 'true'}, icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME1)
        ##############################################################################################
        # if (tools.platform() == 'android' or CONFIG.DEVELOPER == 'true'):
            # directory.add_dir('APK Installer', {'mode': 'apk'}, icon=CONFIG.ICONAPK, themeit=CONFIG.THEME1)
        if CONFIG.HIDECONTACT == 'No':
            directory.add_file('Contact', {'mode': 'contact'}, icon=CONFIG.ICONCONTACT, themeit=CONFIG.THEME1)
        directory.add_separator()
        directory.add_dir('תחזוקה', {'mode': 'maint'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        #directory.add_file('Upload Log File', {'mode': 'uploadlog'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        directory.add_file('View Errors in Log: {0}'.format(errorsfound), {'mode': 'viewerrorlog'}, icon=CONFIG.ICONMAINT,
                           themeit=CONFIG.THEME1)
        if errors > 0:
            directory.add_file('View Last Error In Log', {'mode': 'viewerrorlast'}, icon=CONFIG.ICONMAINT, themeit=CONFIG.THEME1)
        directory.add_separator()
        directory.add_file('Wizard הגדרות', {'mode': 'settings', 'name': CONFIG.ADDON_ID}, icon=CONFIG.ICONSETTINGS, themeit=CONFIG.THEME1)
        if CONFIG.DEVELOPER == 'true':
            directory.add_dir('Developer Menu', {'mode': 'developer'}, icon=CONFIG.ADDON_ICON, themeit=CONFIG.THEME1)
