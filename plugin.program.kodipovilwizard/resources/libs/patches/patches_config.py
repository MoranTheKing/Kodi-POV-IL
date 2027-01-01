# -*- coding: utf-8 -*-

# Registry schema for Engine v2 patches
PATCH_CONFIG = [
    # Four services that nobody needs in the first seconds: in the Kodi 22 app they begin once the home's rows are there, each in its turn
    # (home_first.py). The first two ask Kodi questions all the time; everywhere they ask them so that nobody waits when the profile is changed.
    {'id': 'pov_home_first', 'name': "POV's service begins after the home's rows (Kodi 22 app), and holds no change of the profile up",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/service.py', 'marker': '# WIZARD_POV_HOME_FIRST_v1',
     'anchor': "if __name__ == '__main__':", 'action': 'prepend_before',
     'hook': ("try:\n"
              "    import sys, xbmcvfs\n"
              "    _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "    if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "    import home_first\n"
              "    _povil_go = home_first.wait(4.5)\n"
              "except Exception:\n"
              "    _povil_go = True\n"
              "if not _povil_go: sys.exit()\n")},
    {'id': 'youtube_home_first', 'name': "YouTube's service begins after the home's rows (Kodi 22 app), and holds no change of the profile up",
     'addon_id': 'plugin.video.youtube', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/service.py', 'marker': '# WIZARD_YOUTUBE_HOME_FIRST_v1',
     'anchor': 'from youtube_plugin.kodion import service_runner', 'action': 'prepend_before',
     'hook': ("try:\n"
              "    import sys, xbmcvfs\n"
              "    _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "    if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "    import home_first\n"
              "    _povil_go = home_first.wait(10, True)\n"
              "except Exception:\n"
              "    _povil_go = True\n"
              "if not _povil_go: sys.exit()\n")},
    # POV writes the folder of its windows backwards ('vop.oediv.nigulp/snodda/emoh//:laiceps'[::-1]), so neither the app's builder nor any
    # search for special://home/addons found it: in the app no window of POV's opened, and with them no film (the owner's phone, 29 Dec 2026)
    {'id': 'pov_windows_place', 'name': "POV's windows are taken from where POV is (Kodi 22 app)",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'only_inside': True,
     'target_file': 'resources/lib/modules/kodi_utils.py', 'marker': '# WIZARD_POV_WINDOWS_PLACE_v1',
     'anchor': 'def skin_location():', 'action': 'append_after',
     'hook': ("# (in the app, or in the viewer's folder after a live update)\n"
              "\treturn Addon(id='plugin.video.pov').getAddonInfo('path')\n")},
    # after a film, a mark or a removed place POV asks the rows of the home again, by a scan that darkens Onyx's whole stage (rows_again.py)
    {'id': 'pov_rows_again', 'name': "POV asks the home's rows again without the stage going dark",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/kodi_utils.py', 'marker': '# WIZARD_POV_ROWS_AGAIN_v1',
     'anchor': 'def widget_refresh():', 'action': 'append_after',
     'hook': ("# (by a word in their addresses, where the skin knows it)\n"
              "\ttry:\n"
              "\t\timport sys, xbmc, xbmcgui, xbmcvfs\n"
              "\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "\t\timport rows_again\n"
              "\t\treturn rows_again.ask(xbmc, xbmcgui.Window(10000))\n"
              "\texcept Exception: pass\n")},
    # "refresh widgets" in POV's menu: there the viewer asks by hand, and for every row, also those of other add-ons
    {'id': 'pov_rows_by_hand', 'name': "POV's 'refresh widgets' reaches every row",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/dialogs.py', 'marker': '# WIZARD_POV_ROWS_BY_HAND_v1',
     'anchor': "if choice == 'reload_widgets': return ku.widget_refresh()", 'action': 'prepend_before',
     'hook': "if choice == 'reload_widgets': return ku.execute_builtin('UpdateLibrary(video,special://skin/foo)')\n"},
    {'id': 'jumpback_home_first', 'name': "The pause helper's service begins after the home's rows (Kodi 22 app)",
     'addon_id': 'script.xbmc.unpausejumpback', 'enabled': True, 'optional': True, 'only_inside': True,
     'target_file': 'default.py', 'marker': '# WIZARD_JUMPBACK_HOME_FIRST_v1',
     'anchor': 'from bossanova808 import exception_logger', 'action': 'prepend_before',
     'hook': ("try:\n"
              "    import sys, xbmcvfs\n"
              "    _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "    if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "    import home_first\n"
              "    _povil_go = home_first.wait(9)\n"
              "except Exception:\n"
              "    _povil_go = True\n"
              "if not _povil_go: sys.exit()\n")},
    {'id': 'idanplus_home_first', 'name': "Idan Plus's service begins after the home's rows (Kodi 22 app)",
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True, 'only_inside': True,
     'target_file': 'resources/lib/service.py', 'marker': '# WIZARD_IDANPLUS_HOME_FIRST_v1',
     'anchor': 'import common', 'action': 'prepend_before',
     # (whoever chose a channel to start with is not kept waiting for it)
     'hook': ("try:\n"
              "    import sys, xbmcaddon, xbmcvfs\n"
              "    _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "    if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "    import home_first\n"
              "    _povil_go = any(xbmcaddon.Addon('plugin.video.idanplus').getSettingBool(s) for s in ('is_startup_ch', 'is_startup_rd')) or home_first.wait(8)\n"
              "except Exception:\n"
              "    _povil_go = True\n"
              "if not _povil_go: sys.exit()\n")},
    # Idan Plus had Kodi unpack its guide with executebuiltin("Extract(...)", True): that waits for Kodi's main thread with the lock of all of
    # Kodi's Python in its hand. Its service asks for the guide at every start and after every change of person; a log-off in that moment and
    # Kodi stood still for good (28 Dec 2026, Kodi 22 and 21 alike). Python unpacks it by itself.
    {'id': 'idanplus_list_unpacked', 'name': "Idan Plus: its guide is unpacked without holding all of Kodi's Python up",
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/common.py', 'marker': '# WIZARD_IDANPLUS_LIST_UNPACKED_v1',
     'anchor': "data = OpenURL(listUrl, headers=headers, responseMethod='content')", 'action': 'append_after',
     'hook': ("if isZip:\n"
              "\timport zipfile\n"
              "\twith zipfile.ZipFile(io.BytesIO(data)) as _povil_zip:\n"
              "\t\t_povil_own = [n for n in _povil_zip.namelist() if n.split('/')[-1] == os.path.basename(listFile)][0]\n"
              "\t\tfor _povil_n in _povil_zip.namelist():\n"
              "\t\t\tif _povil_n != _povil_own: _povil_zip.extract(_povil_n, profileDir)\n"
              "\t\tdata, aFile, isZip = _povil_zip.read(_povil_own), listFile, False\n")},
    # ... and it wrote the guide for the live channels (1.3 MB, 4,200 programmes) anew at every start, although nothing had changed: only when
    # the list is newer, the clock was moved (summer time, the add-on's own setting) or the last writing was cut.
    {'id': 'idanplus_guide_kept', 'name': "Idan Plus: the channels' guide is written when something changed, not at every start",
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True,
     'target_file': 'resources/main.py', 'marker': '# WIZARD_IDANPLUS_GUIDE_KEPT_v1',
     'anchor': '\tiptv.MakeChannelsGuide()', 'action': 'prepend_before',
     'hook': ("try:\n"
              "\timport io, os, re\n"
              "\tif os.path.getmtime(iptv.xmlFile) > os.path.getmtime(common.epgFile):\n"
              "\t\tiptv.timeZone = common.GetAddonSetting('timeZone')\n"
              "\t\twith io.open(iptv.xmlFile, 'rb') as _povil_f:\n"
              "\t\t\t_povil_f.seek(max(0, os.path.getsize(iptv.xmlFile) - 65536))\n"
              "\t\t\t_povil_end = _povil_f.read().decode('utf-8', 'replace').rstrip()\n"
              "\t\tif _povil_end.endswith('</tv>') and re.findall(r'<programme start=\"\\d{14} ([+-]\\d{4})\"', _povil_end)[-1] == iptv.GetTZtime(86400)[-5:]:\n"
              "\t\t\treturn\n"
              "except Exception:\n"
              "\tpass\n")},
    # Otaku's start-up threads wait two minutes (patches/otaku_quiet_start.py; Wizard 0.5.67): Kodi updating Otaku at start
    # stopped its busy service ("let's kill it") and Kodi froze -- the owner and many viewers, 5 Dec 2026. Optional: an
    # Otaku whose service file changed is left as it is and never holds a fresh install up.
    {'id': 'otaku_quiet_start', 'name': "Otaku's start-up prefetches wait until Kodi's update check is past",
     'addon_id': 'plugin.video.otaku', 'enabled': True, 'optional': True,
     'target_file': 'service.py', 'marker': '# WIZARD_OTAKU_QUIET_START_v1',
     'anchor': '    threading.Thread(target=retry_pending_updates, daemon=True).start()', 'action': 'prepend_before',
     'hook': ("    try:\n"
              "        import sys, xbmcvfs\n"
              "        _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "        if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "        import otaku_quiet_start\n"
              "        retry_pending_updates = otaku_quiet_start.later(retry_pending_updates)\n"
              "        prefetch_watchlist = otaku_quiet_start.later(prefetch_watchlist)\n"
              "        prefetch_calendar = otaku_quiet_start.later(prefetch_calendar)\n"
              "    except Exception:\n"
              "        pass\n")},
    # Otaku added into an open Kodi (the Kodi 22 app's menu) knows its texts at once (patches/addon_texts.py; Wizard 0.5.123).
    {'id': 'otaku_texts', 'name': 'Otaku has the names of its menu before Kodi starts again',
     'addon_id': 'plugin.video.otaku', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/ui/control.py', 'marker': '# WIZARD_OTAKU_TEXTS_v1',
     'anchor': 'language = ADDON.getLocalizedString', 'action': 'append_after',
     'hook': ("try:\n"
              "    import sys, xbmcvfs\n"
              "    _povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "    if _povil_p not in sys.path: sys.path.append(_povil_p)\n"
              "    import addon_texts\n"
              "    language = addon_texts.with_own(language, xbmcvfs.translatePath(ADDON.getAddonInfo('path')))\n"
              "except Exception:\n"
              "    pass\n")},
    # Right-to-left rows for skin.povil.onyx: first thing in each entry script,
    # ahead of the saved-list blocks, so a saved list is reversed the same way.
    {'id': 'pov_rtl_rows', 'name': 'Right-to-left rows for the Onyx skin',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/router.py', 'marker': '# WIZARD_POV_RTL_ROWS_v2',
     'anchor': "if __name__ == '__main__':", 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport first_row\n\t_povil_done = __name__ == '__main__' and first_row.answered(sys.argv)\nexcept Exception:\n\t_povil_done = False\nif _povil_done: raise SystemExit\ntry:\n\timport povil_rtl\n\tpovil_rtl.install(pov=True)\nexcept Exception:\n\tpass\n"},
    {'id': 'idanplus_rtl_rows', 'name': 'Right-to-left Idan Plus rows for the Onyx skin',
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True, 'target_file': 'default.py',
     'marker': '# WIZARD_IDANPLUS_RTL_ROWS_v1',
     'anchor': 'from sys import argv', 'action': 'append_after',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport povil_rtl\n\tpovil_rtl.install()\nexcept Exception:\n\tpass\n"},
    # Umbrella and the player's pills, and its search (Wizard 0.5.43; patches/pov_source_remember.py). A viewer, Nov 2026:
    # "the file size and TorBox are not in Umbrella, only in POV; in Umbrella's search TorBox is not named either".
    # Its list path tells the Wizard what plays already (MoranSubs' umbrella_setup_patcher -> umbrella_capture); its own
    # autoplay names nothing: told here, right after a source resolved (not the next episode's pre-resolve, which runs
    # while this one plays). Its search says "Checking Providers" while it asks the debrid services: their names here.
    {'id': 'umbrella_autoplay_source', 'name': "Umbrella's autoplay names the source it plays (the player's pills)",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_AUTOPLAY_SOURCE_v1',
     'anchor': 'url = self.sourcesResolve(items[i])', 'action': 'append_after',
     'hook': "try:\n\tif url:\n\t\timport sys, xbmcvfs\n\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\t\timport pov_source_remember\n\t\tpov_source_remember.umbrella_published(items[i], self.url or url)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_checking_names', 'name': "Umbrella's search names the debrid services it checks",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_CHECKING_NAMES_v1',
     'anchor': 'progressDialog.update(100, debrid_message)', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_source_remember\n\tdebrid_message = pov_source_remember.umbrella_checking(debrid_message, [d.name for d in self.debrid_resolvers])\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_rtl_rows', 'name': 'Right-to-left Umbrella lists for the Onyx skin',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True, 'target_file': 'umbrella.py',
     'marker': '# WIZARD_UMBRELLA_RTL_ROWS_v1',
     'anchor': 'from resources.lib.modules import router', 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport povil_rtl\n\tpovil_rtl.install(umbrella=True)\nexcept Exception:\n\tpass\n"},
    # Umbrella and AllDebrid's links without a file extension (Wizard 0.5.56; patches/umbrella_ad_links.py). A viewer,
    # 4 Dec 2026: Umbrella with AllDebrid stopped working the day before. AllDebrid's link/unlock now answers with a
    # link that has no file name in it (the name comes beside it, "filename"). Umbrella plays a link only if it holds
    # a video extension (TorBox and Plex let through by name), so every AllDebrid source ended in "Playback not
    # supported": its list, its autoplay, the next episode's pre-resolve. Right after the unlock answer, the link it
    # names a video file passes Umbrella's test, that link only; the link Kodi plays is not changed.
    {'id': 'umbrella_ad_extensionless', 'name': "Umbrella plays AllDebrid's links without a file extension",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/debrid/alldebrid.py', 'marker': '# WIZARD_UMBRELLA_AD_EXTENSIONLESS_v1',
     'anchor': 'if returnAll: return response', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_ad_links\n\tumbrella_ad_links.admit(response)\nexcept Exception:\n\tpass\n"},
    # Its AllDebrid cloud keeps the links it unlocked for 48 h and may not ask AllDebrid again: a link AllDebrid named
    # a video file before passes again.
    {'id': 'umbrella_ad_cloud_extensionless', 'name': "Umbrella's AllDebrid cloud plays links without a file extension",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/cloud_scrapers/ad_cloud.py', 'marker': '# WIZARD_UMBRELLA_AD_CLOUD_EXTENSIONLESS_v1',
     'anchor': 'url = cache.get(AllDebrid().unrestrict_link, 48, url)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_ad_links\n\tumbrella_ad_links.readmit(url)\nexcept Exception:\n\tpass\n"},
    # Clear logos in the build's language (Hebrew logos with Hebrew posters).
    {'id': 'pov_logo_language', 'name': 'Clear logo in the meta language',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_LOGO_LANGUAGE_v1',
     'anchor': "if not path: return ''", 'action': 'prepend_before',
     'hook': "if key_type == 'logo':\n\ttry:\n\t\timport sys, xbmcvfs\n\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\t\timport pov_logo_lang\n\t\tpath = pov_logo_lang.pick(self.data, self.lang, path)\n\texcept Exception:\n\t\tpass\n"},
    # Extras -> Trailer is a manual picker. POV's safe_string drops every Hebrew letter.
    # Use the videos already loaded by POV, including its fallback for titles with no cached videos.
    {'id': 'pov_extras_trailers', 'name': 'Keep Hebrew names in the Extras trailer list',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/dialogs.py', 'marker': '# WIZARD_POV_EXTRAS_TRAILERS_v1',
     'anchor': 'if not all_trailers: return trailer_url', 'action': 'prepend_before',
     'hook': """if all_trailers:
\ttry:
\t\timport sys, xbmcvfs
\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')
\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)
\t\timport pov_extras_trailers
\t\treturn pov_extras_trailers.choose(all_trailers, poster, settings.get_language(), ku.select_dialog, ls(32606))
\texcept Exception:
\t\tpass
"""},
    # MediaPlayer starts with False here, changes to True on AV start and None on error/stop.
    # A rejected manual trailer should leave Extras open, without re-fetching it or retrying.
    {'id': 'pov_extras_trailer_failed', 'name': 'Stay in Extras when a manual trailer fails to start',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/windows/__init__.py', 'marker': '# WIZARD_POV_EXTRAS_TRAILER_FAILED_v1',
     'anchor': 'if player.playback_event: break', 'action': 'append_after',
     'hook': "if player.playback_event is None and str(url).startswith('plugin://plugin.video.youtube/') and not player.isPlayingVideo(): return\n"},
    {'id': 'pov_extras_trailer_timeout', 'name': 'Keep Extras open on a manual trailer timeout',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/windows/__init__.py', 'marker': '# WIZARD_POV_EXTRAS_TRAILER_TIMEOUT_v1',
     'anchor': 'if callable(close_action): close_action()', 'action': 'prepend_before',
     'hook': "if not player.playback_event and str(url).startswith('plugin://plugin.video.youtube/') and not player.isPlayingVideo(): return\n"},
    # The trailer POV names for a title (pov_trailer_pick.py): TMDb is asked for the build's language AND the
    # original videos in the one request it already makes; a Hebrew trailer first, and for a series its first
    # season's (Hebrew, else original) before a later season's; a season's item gets that season's trailer.
    {'id': 'pov_trailer_videos_movie', 'name': 'TMDb videos of a film: the build language and the original',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/tmdb_api.py', 'marker': '# WIZARD_POV_TRAILER_VIDEOS_MOVIE_v1',
     'anchor': "\t\turl = '/3/movie/%s?language=%s&append_to_response=%s' % (tmdb_id, language, movies_append)", 'action': 'append_after',
     'hook': "if language not in 'en,en-US': url += '&include_video_language=%s,en,null' % language[:2]\n"},
    {'id': 'pov_trailer_videos_tv', 'name': 'TMDb videos of a series: the build language and the original',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/tmdb_api.py', 'marker': '# WIZARD_POV_TRAILER_VIDEOS_TV_v1',
     'anchor': "\t\turl = '/3/tv/%s?language=%s&append_to_response=%s' % (tmdb_id, language, tvshows_append)", 'action': 'append_after',
     'hook': "if language not in 'en,en-US': url += '&include_video_language=%s,en,null' % language[:2]\n"},
    {'id': 'pov_trailer_pick', 'name': 'The trailer of a title: Hebrew first, a series by its first season',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_TRAILER_PICK_v1',
     'anchor': "trailer_key = (i['key'] for i in videos if i['site'] == 'YouTube' and i['type'] in trailers_test)", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_trailer_pick\n\t_povil_key = pov_trailer_pick.pick(videos, self.data, self.lang, self.mediatype)\n\tif _povil_key: return youtube_url % _povil_key\nexcept Exception:\n\tpass\n"},
    # (TMDb keeps many a season's trailers on the season itself: the season list reads them first -- Wizard 0.5.36)
    # When a streaming service's episode counts as aired (Wizard 0.5.38; patches/pov_air_time.py): POV keeps a series'
    # networks, and its episode lists put a streaming service's episode at midnight Pacific of its date, not 20:00 Eastern
    # + 5 h -- a viewer, Nov 2026: "episode 6 shows in blue, meaning no sources, but there are sources".
    {'id': 'pov_air_networks', 'name': "A series' networks kept in POV's data",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_AIR_NETWORKS_v1',
     'anchor': "'last_episode_to_air': ei_last_ep", 'action': 'prepend_before',
     'hook': "'povil_networks': [n.get('id') for n in (data.get('networks') or []) if isinstance(n, dict)],\n"},
    # (1 Jan 2027: a film stood in English on the owner's TV and in Hebrew on the phone: POV keeps a title for half a year, and
    # TMDb had got its Hebrew in between. patches/pov_hebrew_later.py)
    {'id': 'pov_hebrew_later', 'name': 'A title TMDb has no Hebrew for yet is asked again soon',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_HEBREW_LATER_v1',
     'anchor': 'def _adjust_total_aired_eps(meta, current_date):', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_hebrew_later\n\tmovie_expiry, tvshow_expiry = pov_hebrew_later.sooner(movie_expiry), pov_hebrew_later.sooner(tvshow_expiry)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_air_time_season', 'name': "A season's episodes: a streaming service's are out on their date",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_AIR_TIME_SEASON_v1',
     'anchor': "else: episodes_data = season_episodes_meta(params['season'], show.meta, self.meta_user_info)", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_air_time\n\tadjust_hours = pov_air_time.hours(show.meta, adjust_hours)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_air_time_episodes', 'name': "The episode lists: a streaming service's episodes are out on their date",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/episodes.py', 'marker': '# WIZARD_POV_AIR_TIME_EPISODES_v1',
     'anchor': 'episode_date, premiered = adjust_premiered_date(orig_premiered, self.adjust_hours)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_air_time\n\t_povil_hours = pov_air_time.hours(meta, self.adjust_hours)\n\tif _povil_hours != self.adjust_hours: episode_date, premiered = adjust_premiered_date(orig_premiered, _povil_hours)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_trailer_season_videos', 'name': "The seasons' own trailers, read for the season list",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_TRAILER_SEASON_VIDEOS_v1',
     'anchor': 'running_ep_count = show.total_aired_eps', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_trailer_pick\n\tpov_trailer_pick.read_season_videos(show.meta, [i.get('season_number') for i in season_data])\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_trailer_season', 'name': 'A season item gets its own season trailer',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_TRAILER_SEASON_v1',
     'anchor': 'infotag.setCast(make_cast_list(show.cast))', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_trailer_pick\n\t_povil_trailer = pov_trailer_pick.for_season(show.meta, season_number)\n\tif _povil_trailer: infotag.setTrailer(_povil_trailer)\nexcept Exception:\n\tpass\n"},
    # The number on a picture's corner is the average of the sites' ratings (Wizard 0.5.41; patches/pov_rating.py):
    # POV's lists give each film, series and episode the average of what the Wizard knows of it (ListItem.Property(
    # povil_avg)) -- the owner, Nov 2026: "the average on the poster is not the average ... where was this 6.6 made
    # up from". ListItem.Rating stays POV's own figure, TMDb's. Optional: a POV that changed these lines keeps its lists.
    {'id': 'pov_rating_movie', 'name': "A film's corner: the average of the sites' ratings",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/movies.py', 'marker': '# WIZARD_POV_RATING_MOVIE_v1',
     'anchor': 'listitem.setLabel(display)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_rating\n\tpov_rating.stamp(listitem, imdb_id, 'movie', meta_get('rating'))\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_rating_tvshow', 'name': "A series' corner: the average of the sites' ratings",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/tvshows.py', 'marker': '# WIZARD_POV_RATING_TVSHOW_v1',
     'anchor': 'listitem.setLabel(display)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_rating\n\tpov_rating.stamp(listitem, imdb_id, 'tvshow', meta_get('rating'))\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_rating_episode', 'name': "An episode's corner in the episode rows: the average of the sites' ratings",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/episodes.py', 'marker': '# WIZARD_POV_RATING_EPISODE_v1',
     'anchor': 'listitem.setLabel(display)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_rating\n\tpov_rating.stamp(listitem, imdb_id, 'episode', item_get('rating'), season, episode)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_rating_season_episode', 'name': "An episode's corner in its season: the average of the sites' ratings",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_RATING_SEASON_EPISODE_v1',
     'anchor': 'infotag = info_tagger(listitem, episode_infodict(show.meta, **item))', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_rating\n\tpov_rating.stamp(listitem, show.imdb_id, 'episode', item_get('rating'), season, episode)\nexcept Exception:\n\tpass\n"},
    # POV's favourites line inside a series (Wizard 0.5.53; patches/pov_series_favourites.py). A viewer, Nov 2026:
    # "in POV's search, when you find a series you cannot add it to POV's favourites" -- he had opened the series and
    # long-pressed a season, whose menu has no favourites line (POV shows it on the series' poster only). The season,
    # and an episode of a season's list (a one-season series opens as its episodes), now carry the series' own line:
    # POV's favorites_choice for the whole series, before the watched marks as on the series. Optional: a POV that
    # changed these lines keeps its menus.
    {'id': 'pov_series_favourites_season', 'name': "A season's menu: the series' favourites line",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_SERIES_FAVOURITES_SEASON_v1',
     'anchor': 'if not playcount: cm_append((watched_str % self.watched_title, run_plugin % build_url({', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_series_favourites\n\tpov_series_favourites.append(self, cm_append, show, build_url, run_plugin)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_series_favourites_episode', 'name': "An episode's menu in its season: the series' favourites line",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_SERIES_FAVOURITES_EPISODE_v1',
     'anchor': "clearprog_params, unwatched_params, watched_params = '', '', ''", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_series_favourites\n\tpov_series_favourites.append(self, cm_append, show, build_url, run_plugin)\nexcept Exception:\n\tpass\n"},
    # YouTube refuses every read past about a minute of a stream it handed to the add-on's 'android_vr' client
    # (403; add-on 7.4.4, its issues 1481/1483, open since Aug 2026), and that client's addresses are the ones
    # the add-on plays: a video stood still some fifteen seconds in. The client stays in the request (the
    # watch history of a signed-in viewer rides on it, and so do its other answers); only its adaptive streams
    # -- the part YouTube cuts short -- are not taken, so the complete adaptive streams of the add-on's other
    # clients are played. Optional: a later add-on that changed this code is left alone.
    {'id': 'youtube_whole_streams', 'name': 'YouTube plays past the first minute (no streams from the client YouTube cuts short)',
     'addon_id': 'plugin.video.youtube', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/youtube_plugin/youtube/client/player_client.py', 'marker': '# WIZARD_YOUTUBE_WHOLE_STREAMS_v1',
     'anchor': "if (not client_data.get('_auth_required')", 'action': 'prepend_before',
     'hook': "if _client_name == 'android_vr':\n    responses[_client_name]['adaptive_fmts'] = None\n"},
    {'id': 'pov_logo_for_ui', 'name': 'Logo that suits a Hebrew screen (povil_logo art)',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_LOGO_FOR_UI_v3',
     'anchor': "if meta_get('mediatype') == 'movie': return art", 'action': 'prepend_before',
     'hook': "try:\n\ttry:\n\t\timport pov_logo_lang as _povil_logo\n\texcept ImportError:\n\t\timport sys, xbmcvfs\n\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\t\timport pov_logo_lang as _povil_logo\n\tart['povil_logo'] = _povil_logo.for_ui(meta, clearlogo)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_directory_clock', 'name': 'Directory entry latency clock',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py', 'marker': '# WIZARD_POV_DIRECTORY_CLOCK_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'alternatives': [{'anchor': 'from threading import Timer'}],     # 6.12.16
     'anchor': 'from threading import Thread', 'action': 'prepend_before',
     'hook': "import time as _povil_clock\n_povil_entry_started = _povil_clock.perf_counter()\n"},
    {'id': 'pov_directory_latency', 'name': 'Slow catalogue route measurements',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py', 'marker': '# WIZARD_POV_DIRECTORY_LATENCY_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': 'class Router:', 'action': 'prepend_before',
     'hook': "import pov_directory_latency\npov_directory_latency.install(globals())\n"},
    {'id': 'pov_list_snapshot_early', 'name': 'Saved lists served before POV is imported',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/router.py', 'marker': '# WIZARD_POV_SNAPSHOT_EARLY_v2',
     'alternatives': [{'anchor': 'from modules.entry import Router'}],
     'anchor': "__import__('entry').Router()()", 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport pov_list_snapshot\n\t_povil_served = pov_list_snapshot.serve_early(sys.argv)\nexcept Exception:\n\t_povil_served = False\nif _povil_served: raise SystemExit\n"},
    {'id': 'pov_play_guard', 'name': 'Queued taps do not start several episodes',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/router.py', 'marker': '# WIZARD_POV_PLAY_GUARD_v2',
     'alternatives': [{'anchor': 'from modules.entry import Router'}],
     'anchor': "__import__('entry').Router()()", 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport pov_play_guard\n\t_povil_drop = pov_play_guard.duplicate(sys.argv)\nexcept Exception:\n\t_povil_drop = False\nif _povil_drop: raise SystemExit\n"},
    {'id': 'pov_play_guard_end', 'name': 'A finished play request ends its notice timer',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/router.py', 'marker': '# WIZARD_POV_PLAY_GUARD_END_v1',
     'alternatives': [{'anchor': '\tRouter()()'}],
     'anchor': "__import__('entry').Router()()", 'action': 'append_after',
     'hook': "try:\n\timport pov_play_guard\n\tpov_play_guard.request_over()\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_linear_tv_history', 'name': 'Linear native TV history grouping',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/watched_cache.py',
     'marker': '# WIZARD_POV_LINEAR_TV_HISTORY_v1',
     'anchor': "\t\tcommand = GET_MOVIE_SHOW % ('media_id, title, last_played, season, episode')", 'action': 'prepend_before',
     'hook': "\timport sys, xbmcvfs\n\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif p not in sys.path: sys.path.append(p)\n\timport pov_watch_history\n\treturn pov_watch_history.tv_history(globals(), watched_indicators)\n"},
    {'id': 'idanplus_child_source', 'name': 'Child profile unclassified live source guard',
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'target_file': 'default.py',
     'marker': '# WIZARD_IDANPLUS_CHILD_SOURCE_v1',
     'anchor': 'from resources.main import route', 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_guards = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_guards not in sys.path: sys.path.append(_povil_guards)\nimport profile_age_guard\nif not profile_age_guard.unclassified_source_allowed(): raise SystemExit()\n"},
    {'id': 'idanplus_list_snapshot', 'name': 'Saved Idan Plus home rows',
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'target_file': 'default.py',
     'marker': '# WIZARD_IDANPLUS_SNAPSHOT_v2',
     'anchor': 'from resources.main import route', 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_p not in sys.path: sys.path.append(_povil_p)\ntry:\n\timport pov_list_snapshot\n\t_povil_served = pov_list_snapshot.idanplus(sys.argv)\nexcept Exception:\n\t_povil_served = False\nif _povil_served: raise SystemExit\n"},
    # Keshet 12's episodes in Idan Plus (Wizard 0.5.82; patches/idanplus_keshet.py): Mako's AWS CDN no longer gives an
    # HLS playlist (Kodi: "Error creating demuxer", 5 of 6 episodes in QA), Akamai does: Akamai first, and a stream
    # playlist that is no HLS playlist sends Play() to the other CDN.
    {'id': 'idanplus_keshet_cdn_order', 'name': "Idan Plus: Keshet 12's episodes from Akamai first",
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/keshet.py', 'marker': '# WIZARD_IDANPLUS_KESHET_CDN_ORDER_v1',
     'anchor': "cdns = ['AKAMAI', 'AWS'] if swichCdn else ['AWS', 'AKAMAI']", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport idanplus_keshet\n\tcdns = idanplus_keshet.order(swichCdn)\nexcept Exception:\n\tpass\n"},
    {'id': 'idanplus_keshet_checked', 'name': "Idan Plus: ... a stream that is no playlist tries the other CDN",
     'addon_id': 'plugin.video.idanplus', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/keshet.py', 'marker': '# WIZARD_IDANPLUS_KESHET_CHECKED_v1',
     'anchor': "link = common.GetStreams('{0}&{1}'.format(url, ticket) if '?' in url else '{0}?{1}'.format(url, ticket), headers=headers, session=session, quality=quality, strict=True)", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport idanplus_keshet\n\tlink = idanplus_keshet.checked(link, UA155)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_profile_movie_metadata', 'name': 'Child movie classification', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/movies.py', 'marker': '# WIZARD_POV_PROFILE_MOVIE_META_v1',
     'anchor': '\t\t\tself.append((url_params, listitem, False))', 'action': 'prepend_before',
     'hook': "\t\t\timport profile_age_guard\n\t\t\tprofile_age_guard.stamp_item(listitem, meta)\n"},
    {'id': 'pov_profile_tv_metadata', 'name': 'Child series classification', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/tvshows.py', 'marker': '# WIZARD_POV_PROFILE_TV_META_v1',
     'anchor': '\t\t\tself.append((url_params, listitem, self.is_folder))', 'action': 'prepend_before',
     'hook': "\t\t\timport profile_age_guard\n\t\t\tprofile_age_guard.stamp_item(listitem, meta)\n"},
    {'id': 'pov_profile_episode_metadata', 'name': 'Child episode and season classification', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/indexers/metadata.py', 'marker': '# WIZARD_POV_PROFILE_EPISODE_META_v1',
     'anchor': '\tinfotag = listitem.getVideoInfoTag(offscreen=True)', 'action': 'prepend_before',
     'hook': "\timport profile_age_guard\n\tprofile_age_guard.stamp_item(listitem, meta or {})\n"},
    {'id': 'umbrella_profile_metadata', 'name': 'Child content classification', 'addon_id': 'plugin.video.umbrella', 'enabled': True,
     'target_file': 'resources/lib/modules/control.py', 'marker': '# WIZARD_UMBRELLA_PROFILE_META_v1',
     'anchor': '\t\t\tinfo_tag.setMpaa(meta_get(\'mpaa\'))', 'action': 'append_after',
     # Umbrella 6.7.99 writes the line with a fallback: or ''
     'alternatives': [{'anchor': '\t\t\tinfo_tag.setMpaa(meta_get(\'mpaa\') or \'\')'}],
     'hook': "\t\t\tprofile_age_guard.stamp_item(item, meta)\n"},
    {'id': 'pov_profile_directory_guard', 'name': 'Child profile directory guard', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py', 'marker': '# WIZARD_POV_PROFILE_DIRECTORY_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': 'from modules import kodi_utils, settings', 'action': 'prepend_before',
     'hook': "import sys, xbmcvfs\n_povil_guards = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_guards not in sys.path: sys.path.append(_povil_guards)\nimport profile_age_guard\nprofile_age_guard.install_directory_guard()\n"},
    {'id': 'pov_profile_route_guard', 'name': 'Child profile account route guard', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py', 'marker': '# WIZARD_POV_PROFILE_ROUTE_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': "\tparams = kodi_utils.parsed_query(sys_obj.argv[2])", 'action': 'append_after',
     'hook': "\tif not profile_age_guard.route_allowed(params, 'pov'): return\n"},
    {'id': 'pov_profile_play_guard', 'name': 'Child profile playback guard', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_PROFILE_PLAY_v1',
     'anchor': '\t\tif not url: return', 'action': 'prepend_before',
     'hook': "\t\timport sys, xbmcvfs\n\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif _p not in sys.path: sys.path.append(_p)\n\t\timport profile_age_guard\n\t\tif not profile_age_guard.permit_play(meta or {}, 'pov', url): return\n"},
    # The place in a film or an episode saved while it plays, not only at the stop: a Kodi closed, crashed
    # or switched off mid-way kept nothing and the title left "continue watching" (pov_periodic_bookmark.py)
    {'id': 'pov_periodic_bookmark', 'name': 'Resume point kept while playing', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_PERIODIC_BOOKMARK_v1', 'optional': True,
     'anchor': '\t\t\tif not self.subs_searched:', 'action': 'prepend_before',
     'hook': "\t\t\ttry: self._povil_periodic(self, ws, settings)\n\t\t\texcept AttributeError:\n\t\t\t\timport sys, xbmcvfs\n\t\t\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\t\t\tif _p not in sys.path: sys.path.append(_p)\n\t\t\t\timport pov_periodic_bookmark\n\t\t\t\tself._povil_periodic = pov_periodic_bookmark.tick\n\t\t\t\tself._povil_periodic(self, ws, settings)\n"},
    # A series' episodes by the release order -- IMDb's, TVDB's, the files' -- where TMDb merged two-part episodes
    # (Wizard 0.5.72; patches/pov_episode_order.py, its table episode_order.json from tools/episode_order_build.py). A
    # viewer, Dec 2026: Friends has fewer episodes on TMDb than on IMDb (228 / 236); the second parts could not be
    # chosen, and every episode after a merged one was searched one file early. POV's identity of an episode stays
    # TMDb's (watched marks, resume points, Trakt); the search, the season's list and the subtitles' numbers follow
    # the release order. Optional: a POV that changed these lines plays as it always did.
    {'id': 'pov_episode_order_search', 'name': "An episode is searched by its release numbers (TMDb's merged two-parters)",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_SEARCH_v1',
     'anchor': "source.custom_episode = self._as_int(params_get('custom_episode'), None)", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tpov_episode_order.apply(source)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_meta', 'name': "The part of a merged episode travels with its meta",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_META_v1',
     'anchor': 'expiry_times = get_cache_expiry(source.mediatype, meta, source.season)', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tpov_episode_order.stamp_meta(source, meta)\nexcept Exception:\n\tpass\n"},
    # ... and a series of season_order.json (Wizard 0.5.83): its show packs are read up to the release's last season
    {'id': 'pov_episode_order_total_seasons', 'name': "The search reads show packs up to the release's last season",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_TOTAL_SEASONS_v1',
     'anchor': "meta.update({\n\t\t\t'search_info': search_info, 'mediatype': source.mediatype,", 'action': 'prepend_before',
     'alternatives': [{'anchor': "meta.update({\r\n\t\t\t'search_info': search_info, 'mediatype': source.mediatype,"}],
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tsearch_info['total_seasons'] = pov_episode_order.total_seasons(source.tmdb_id, search_info.get('total_seasons'), search_info.get('season'))\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_publish', 'name': "The release numbers of what plays, for the subtitles",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_PUBLISH_v1',
     'anchor': "self.season, self.episode = self.meta_get('season', ''), self.meta_get('episode', '')", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tpov_episode_order.publish(self.meta)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_unpublish', 'name': "... cleared when it ends",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_UNPUBLISH_v1',
     'anchor': 'kodi_utils.clear_local_bookmarks()', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tpov_episode_order.unpublish()\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_cancel', 'name': "... cleared when the resume question is cancelled",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_CANCEL_v1',
     'anchor': "if bookmark == 'cancel': return progress_media() if callable(progress_media) else None", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tif bookmark == 'cancel': pov_episode_order.unpublish()\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_resume', 'name': "A merged episode's resume point belongs to the part under way",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_RESUME_v1',
     'anchor': 'bookmarks = ws.get_bookmarks(watched_indicators, self.mediatype)', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tif pov_episode_order.no_resume(self.meta): return 0\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_watched', 'name': "A part before the last does not mark the episode watched",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_WATCHED_v1',
     'anchor': "if self.mediatype == 'movie': watched_params, watched_function = {", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tif pov_episode_order.part_watched(self, ws): return\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_next', 'name': "After a part, the next episode is the next part",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/episode_tools.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_NEXT_v1',
     'anchor': 'adjust_hours, current_date = settings.date_offset(), get_datetime()', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\t_povil_next = pov_episode_order.next_part(meta)\n\tif _povil_next: return _povil_next\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_season', 'name': "A season's list shows a merged episode as its parts",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_SEASON_v1',
     'anchor': 'for item in episodes_data:', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tepisodes_data = pov_episode_order.expand(show.tmdb_id, episodes_data)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_part_url', 'name': "A part's item plays that part",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_PART_URL_v1',
     'anchor': "props = {'episode_type': item_get('episode_type'), 'watchedprogress': progress}", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\turl_params = pov_episode_order.part_url(url_params, item)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_number', 'name': "A part already watched shows as watched",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/seasons.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_NUMBER_v1',
     'anchor': 'set_resumetime(resumetime, progress, infotag)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tpov_episode_order.stamp(infotag, item, show.tmdb_id, playcount)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_episode_order_label', 'name': "The next-episode row names the part a merged episode plays",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/menus/episodes.py', 'marker': '# WIZARD_POV_EPISODE_ORDER_LABEL_v1',
     'anchor': "display = self._format_title(title, season, episode, ep_name, episode_date, unaired, ep_data_get('unwatched', False))", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_episode_order\n\tdisplay = pov_episode_order.label(display, tmdb_id, season, episode)\nexcept Exception:\n\tpass\n"},
    # A file that holds two episodes (Wizard 0.5.76; patches/pov_double_episode.py). A viewer, Dec 2026, Strike Back
    # season 1: every Blu-ray release names its files S01E01E02, "most were doubles", the subtitles did not fit, and
    # episode 2's sources list the same files -- which play from episode 1. A double goes after the single episodes, or
    # last when it starts at an earlier episode; AIOStreams' file name is kept on its source to tell. Optional.
    {'id': 'pov_double_episode_order', 'name': "A file holding two episodes goes after the single episodes",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_ORDER_v1',
     'anchor': 'if self.background: self.pov_background_url = bool(results)', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tpov_double_episode.order(self, results)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_double_episode_file', 'name': "... AIOStreams' file name kept on its source",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/debrids/aiostreams.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_FILE_v1',
     'anchor': "'tracker': indexer.lower()", 'action': 'prepend_before',
     'hook': "'povil_file': item_get('filename') or '',\n"},
    # ... and the episode's own part of such a file (Wizard 0.5.77): a later episode starts at its part (a chapter there
    # when the file has one), the progress / watched mark / resume point count within the part, IntroDB's times of
    # the single episode are dropped, and the part is published for the subtitles (povil.play.window).
    {'id': 'pov_double_episode_stamp', 'name': "The file that plays: the episodes it holds, on POV's meta",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_STAMP_v1',
     'anchor': "return POVPlayer().run(link, item.get('name'), self.meta, progress_media)", 'action': 'prepend_before',
     'alternatives': [{'anchor': 'return POVPlayer().run(link, self.meta, progress_media)'}],
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tpov_double_episode.stamp(self.meta, item, link)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_double_episode_start', 'name': '... a later episode starts at its part of the file',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_START_v2',
     'anchor': "listitem.setProperty('StartPercent', str(bookmark))", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tbookmark, listitem = pov_double_episode.begin(self, bookmark, listitem)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_double_episode_window', 'name': '... its progress, watched mark and resume point count within its part',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_WINDOW_v1',
     'anchor': 'self.remaining_time = round(self.total_time - self.curr_time)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tpov_double_episode.window(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_double_episode_segments', 'name': "... IntroDB's times of the single episode are dropped",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_SEGMENTS_v1',
     'anchor': 'self.intro, self.credits = SegmentScraper(self.imdb_id, self.season, self.episode).run()', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tpov_double_episode.segments(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'pov_double_episode_unpublish', 'name': '... its part cleared when it ends',
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_POV_DOUBLE_EPISODE_UNPUBLISH_v1',
     'anchor': 'kodi_utils.clear_local_bookmarks()', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport pov_double_episode\n\tpov_double_episode.unpublish()\nexcept Exception:\n\tpass\n"},
    # ... and in Umbrella (Wizard 0.5.81; patches/umbrella_double_episode.py, the owner: "of course Umbrella too"):
    # the same order of its sources (the list, autoplay, the next episode resolved ahead), the part of the file that
    # plays counted as the episode (its clock: watched mark, resume point, scrobbles, IntroDB), the episode following
    # the file into its next part, the next episode after the file's last one, and povil.play.window for MoranSubs.
    {'id': 'umbrella_double_episode_order', 'name': 'Umbrella: a file of two episodes after the single ones (list, autoplay)',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_ORDER_v1',
     'anchor': 'preference = source_preferences.get(self.meta) if not force_selection else None', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.order(items, season, episode)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_next_order', 'name': "Umbrella: ... the next episode's sources resolved ahead too",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_NEXT_ORDER_v1',
     'anchor': "homeWindow.setProperty('umbrella.preResolving', 'true')", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.order(next_sources, next_meta.get('season'), next_meta.get('episode'))\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_stamp', 'name': 'Umbrella: the file that plays holds the episode and another',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_STAMP_v1',
     'anchor': 'bookmark = Bookmarks()', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.stamp(self, url)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_playlist_before', 'name': 'Umbrella: the next episode is the one after the file',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_PLAYLIST_BEFORE_v1',
     'anchor': "if self.media_type == 'episode' and self.enable_playnext: self.addEpisodetoPlaylist()", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.playlist_before(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_playlist_after', 'name': 'Umbrella: ... (the episode asked for back)',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_PLAYLIST_AFTER_v1',
     'anchor': "if self.media_type == 'episode' and self.enable_playnext: self.addEpisodetoPlaylist()", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.playlist_after(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_started', 'name': "Umbrella: the episode's part of the file, its clock",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_STARTED_v1',
     'anchor': "if self.offset != '0' and self.playback_resumed is False:", 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.started(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_tick', 'name': 'Umbrella: the episode follows the file into its next part',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_TICK_v1',
     'anchor': 'if _total > 0: self.media_length = max(self.media_length, _total)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.tick(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_double_episode_ended', 'name': "Umbrella: the player's own clock back at the end",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_DOUBLE_EPISODE_ENDED_v2',
     'anchor': 'self.keepAlive()', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_double_episode\n\tumbrella_double_episode.ended(self)\nexcept Exception:\n\tpass\n"},
    # Umbrella searches an episode by the release's numbers (Wizard 0.5.83; patches/umbrella_release.py): Lupin's TMDb
    # S03E01 is the files' S04E01 (season_order.json), Friends' TMDb S06E16 the files' S06E17 (episode_order.json).
    {'id': 'umbrella_release_variants', 'name': "Umbrella: an episode searched by the release's numbers",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_RELEASE_VARIANTS_v1',
     'anchor': "variants = [data] if self.custom_query == 'true' else scrape_variants(getattr(self, 'scrape_tmdb', ''), data)", 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_release\n\tvariants = umbrella_release.variants(getattr(self, 'scrape_tmdb', ''), data, variants, getattr(self, 'custom_query', ''))\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_release_coordinates', 'name': "Umbrella: ... a pack resolves the release's file",
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_UMBRELLA_RELEASE_COORDINATES_v1',
     'anchor': 'season, episode = source_coordinates(item, meta if isinstance(meta, dict) else {}, season, episode)', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_release\n\tseason, episode = umbrella_release.coordinates(item, season, episode)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_release_publish', 'name': 'Umbrella: ... the release numbers for MoranSubs',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_RELEASE_PUBLISH_v1',
     'anchor': 'bookmark = Bookmarks()', 'action': 'prepend_before',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_release\n\tumbrella_release.publish(self)\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_release_unpublish', 'name': 'Umbrella: ... cleared at the end',
     'addon_id': 'plugin.video.umbrella', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_RELEASE_UNPUBLISH_v1',
     'anchor': 'self.keepAlive()', 'action': 'append_after',
     'hook': "try:\n\timport sys, xbmcvfs\n\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\timport umbrella_release\n\tumbrella_release.unpublish()\nexcept Exception:\n\tpass\n"},
    {'id': 'umbrella_profile_directory_guard', 'name': 'Child profile directory guard', 'addon_id': 'plugin.video.umbrella', 'enabled': True,
     'target_file': 'resources/lib/modules/control.py', 'marker': '# WIZARD_UMBRELLA_PROFILE_DIRECTORY_v1',
     'anchor': 'import xbmcvfs', 'action': 'append_after',
     'hook': "import sys\n_povil_guards = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif _povil_guards not in sys.path: sys.path.append(_povil_guards)\nimport profile_age_guard\nprofile_age_guard.install_directory_guard()\n"},
    {'id': 'umbrella_profile_route_guard', 'name': 'Child profile account route guard', 'addon_id': 'plugin.video.umbrella', 'enabled': True,
     'target_file': 'resources/lib/modules/router.py', 'marker': '# WIZARD_UMBRELLA_PROFILE_ROUTE_v1',
     'anchor': "\taction = params.get('action')", 'action': 'prepend_before',
     'hook': "\timport sys, xbmcvfs\n\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\tif _p not in sys.path: sys.path.append(_p)\n\timport profile_age_guard\n\tif not profile_age_guard.route_allowed(params, 'umbrella'): return\n"},
    {'id': 'umbrella_profile_play_guard', 'name': 'Child profile playback guard', 'addon_id': 'plugin.video.umbrella', 'enabled': True,
     'target_file': 'resources/lib/modules/player.py', 'marker': '# WIZARD_UMBRELLA_PROFILE_PLAY_v1',
     'anchor': '\t\t\tposter, thumb, season_poster, fanart, banner, clearart, clearlogo, discart, meta = self.getMeta(meta)', 'action': 'append_after',
     'hook': "\t\t\timport sys, xbmcvfs\n\t\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\t\tif _p not in sys.path: sys.path.append(_p)\n\t\t\timport profile_age_guard\n\t\t\t_age_meta = dict(meta or {}, mediatype=self.media_type, tmdb=self.tmdb)\n\t\t\tif not profile_age_guard.permit_play(_age_meta, 'umbrella', url): return control.cancelPlayback()\n"},
    {'id': 'pov_merged_personal_pagination', 'name': 'Merged personal lists paginate after ordering', 'description': 'Defer only the local slice for the build personal-list merge; native routes are unchanged.', 'addon_id': 'plugin.video.pov', 'enabled': True, 'target_file': 'resources/lib/modules/utils.py', 'marker': '# WIZARD_POV_MERGED_PERSONAL_PAGINATION_v1', 'anchor': '\tif not item_list: return item_list, page', 'action': 'prepend_before', 'hook': "\tif page == 'povil_merge_all': return item_list, 1\n"},
    {'id': 'pov_trakt_personal_newest', 'name': 'trakt personal lists newest first', 'description': 'Sort personal items before pagination; keep public and liked lists unchanged.', 'addon_id': 'plugin.video.pov', 'enabled': True, 'target_file': 'resources/lib/indexers/trakt_api.py', 'marker': '# WIZARD_POV_TRAKT_PERSONAL_NEWEST_v1', 'anchor': '\treturn trakt_cache.cache_trakt_object(_get_trakt_paginated_list, string, url)', 'action': 'prepend_before', 'hook': "\ttry:\n\t\timport sys, xbmcvfs\n\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif p not in sys.path: sys.path.append(p)\n\t\timport pov_mdblist_patch_logic\n\t\tif list_type == 'my_lists':\n\t\t\treturn pov_mdblist_patch_logic.newest_personal_items(trakt_cache.cache_trakt_object(_get_trakt_paginated_list, string, url))\n\texcept Exception: pass\n"},
    {'id': 'pov_mdblist_personal_newest', 'name': 'mdblist personal lists newest first', 'description': 'Sort personal items before pagination; keep public and liked lists unchanged.', 'addon_id': 'plugin.video.pov', 'enabled': True, 'target_file': 'resources/lib/indexers/mdblist_api.py', 'marker': '# WIZARD_POV_MDBLIST_PERSONAL_NEWEST_v2', 'anchor': "\treturn mdbl_cache.cache_mdbl_object(_get_mdbl_paginated_list, string, url)['items']", 'action': 'prepend_before', 'hook': "\ttry:\n\t\timport sys, xbmcvfs\n\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif p not in sys.path: sys.path.append(p)\n\t\timport pov_mdblist_patch_logic\n\t\tif list_type == 'my_lists':\n\t\t\turl = pov_mdblist_patch_logic.personal_mdbl_request(url)\n\t\t\treturn mdbl_cache.cache_mdbl_object(_get_mdbl_paginated_list, string + '_newest_v1', url)['items']\n\texcept Exception: pass\n"},
    {'id': 'pov_hebrew_interface', 'name': 'Persistent Hebrew POV interface', 'addon_id': 'plugin.video.pov', 'enabled': True, 'target_file': 'resources/lib/modules/kodi_utils.py', 'marker': '# WIZARD_POV_HEBREW_INTERFACE_v1', 'anchor': '\ttry: _string = int(string)', 'action': 'prepend_before', 'hook': "\ttry:\n\t\timport sys, xbmcvfs\n\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif p not in sys.path: sys.path.append(p)\n\t\tfrom pov_ui_labels import hebrew_label\n\t\t_hebrew_label = hebrew_label(string)\n\t\tif _hebrew_label is not None: return _hebrew_label\n\texcept Exception: pass\n"},
    # The rows of a streaming service's page (Onyx's home, povil_hub=1 in their address) are TMDb discover
    # lists asked for by the skin: POV would note each of them in its own "discover history" menu.
    {'id': 'pov_hub_no_discover_history', 'name': 'A service page leaves POV\'s discover history alone', 'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True, 'target_file': 'resources/lib/menus/discover.py', 'marker': '# WIZARD_POV_HUB_NO_HISTORY_v1', 'anchor': "\tstring = 'pov_discover_%s_%s' % (mediatype, query)", 'action': 'prepend_before', 'hook': "\ttry:\n\t\timport sys as _povil_sys\n\t\tif 'povil_hub=1' in (_povil_sys.argv[2] if len(_povil_sys.argv) > 2 else ''): return\n\texcept Exception:\n\t\tpass\n"},
    {'id': 'pov_local_favorites_recent', 'name': 'Local favorites in the viewer\'s order (newest first, or by name)', 'addon_id': 'plugin.video.pov', 'enabled': True, 'target_file': 'resources/lib/indexers/local_api.py', 'marker': '# WIZARD_POV_LOCAL_FAVORITES_RECENT_v3', 'anchor': "\tpath = 'SELECT tmdb_id, title FROM favorites WHERE db_type = ?'", 'action': 'prepend_before', 'hook': "\ttry:\n\t\timport sys, xbmcvfs\n\t\t_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n\t\tif _povil_p not in sys.path: sys.path.append(_povil_p)\n\t\timport pov_favorites_order\n\t\t_povil_order = pov_favorites_order.clause()\n\texcept Exception:\n\t\t_povil_order = 'rowid DESC'\n\tdata = call_local('SELECT tmdb_id, title FROM favorites WHERE db_type = ? ORDER BY ' + _povil_order, (mediatype,))\n\tif page_no == 'all': return data\n\treturn [{'id': str(i['tmdb_id']), 'media_id': str(i['tmdb_id']), 'title': i['title']} for i in data], 1\n"},
    # POV 6.12.04's Trakt list manager reads i['movie'] (or i['show']) on every item of a personal list; a list
    # with both films and series raised KeyError and "add to my list" failed (found 6 Dec 2026). Optional:
    # the code is 6.12.04's own, an older POV has none of it. POV 6.12.07 reads each item's own key: a mixed
    # list works there, but a person on the list still raises KeyError and a film's TMDb id matches a series'
    # of the same number -- the hook is kept (third anchor).
    {'id': 'pov_trakt_manager_mixed_list', 'name': 'Trakt list manager reads mixed personal lists', 'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True, 'target_file': 'resources/lib/menus/trakt.py', 'marker': '# WIZARD_POV_TRAKT_MANAGER_MIXED_v1', 'anchor': "\t\treturn self.tmdb_id in {\n\t\t\ti['movie' if 'movie' in self.mediatype else 'show']['ids']['tmdb']", 'action': 'prepend_before', 'hook': "\t\t_povil_key = 'movie' if 'movie' in self.mediatype else 'show'\n\t\treturn self.tmdb_id in {((i.get(_povil_key) or {}).get('ids') or {}).get('tmdb') for i in list_items if isinstance(i, dict)}\n", 'alternatives': [{'anchor': "\t\treturn self.tmdb_id in {\n\t\t\ti['movie' if self.mediatype in ('movie', 'movies') else 'show']['ids']['tmdb']", 'hook': "\t\t_povil_key = 'movie' if self.mediatype in ('movie', 'movies') else 'show'\n\t\treturn self.tmdb_id in {((i.get(_povil_key) or {}).get('ids') or {}).get('tmdb') for i in list_items if isinstance(i, dict)}\n"}, {'anchor': "\t\treturn self.tmdb_id in {\n\t\t\ti['movie' if 'movie' in i else 'show']['ids']['tmdb'] for i in list_items", 'hook': "\t\t_povil_key = 'movie' if self.mediatype in ('movie', 'movies') else 'show'\n\t\treturn self.tmdb_id in {((i.get(_povil_key) or {}).get('ids') or {}).get('tmdb') for i in list_items if isinstance(i, dict)}\n"}]},
    # POV 6.12.04 added a combined search line to its search menu as English text (not a string id, so
    # pov_ui_labels cannot reach it). Optional: an older POV has no such line.
    {'id': 'pov_search_combined_hebrew', 'name': 'Hebrew name for POV\'s combined search line', 'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True, 'target_file': 'resources/lib/menus/navigator.py', 'marker': '# WIZARD_POV_SEARCH_COMBINED_HE_v1', 'anchor': "\t\tsearch_str, people_str, multi_str = ls(32450), ls(32507), 'Combined Movies/TV Shows (TMDb)'", 'action': 'append_after', 'hook': "\t\tmulti_str = 'סרטים וסדרות יחד (TMDb)'\n", 'alternatives': [{'anchor': "\t\tsearch_str, people_str, multi_str = ls(32450), ls(32507), 'Combined Movies/TV Shows/People (TMDb)'", 'hook': "\t\tmulti_str = 'סרטים, סדרות ואנשים (TMDb)'\n"}]},
    # POV 6.12.06 checks its settings.xml before opening the settings, with a typo (text.startwith) that stops the settings from opening; fixed, the same check would overwrite a file that does not start with "<settings" -- every setting lost. Open them as 6.12.04 did. Older POVs have no check (superseded). POV 6.12.07 fixed the typo, so the overwrite is live there (a file with an XML declaration or a BOM): still off.
    {'id': 'pov_settings_file_check_off', 'name': 'POV settings open without the 6.12.06 file check', 'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True, 'target_file': 'resources/lib/modules/kodi_utils.py', 'marker': '# WIZARD_POV_SETTINGS_CHECK_OFF_v1', 'anchor': "\tfrom xml.parsers.expat import ParserCreate, ExpatError\n\tparser = ParserCreate()\n\tprofile_xml = xbmcvfs.translatePath('special://profile/addon_data/%s/settings.xml' % addon_id)", 'action': 'prepend_before', 'hook': "\thide_busy_dialog()\n\treturn addon_id\n", 'alternatives': [{'anchor': "def open_settings(query, addon=None):\n\thide_busy_dialog()\n\tif not addon: addon = get_addoninfo('id')", 'superseded': True}]},
    {
        "id": "pov_cache_empty_prevention",
        "name": "POV Empty Cache Prevention",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/main_cache.py",
        "marker": "# WIZARD_POV_CACHE_EMPTY_v1",
        "anchor": "\tmaincache.set(string, result, expiration)",
        "action": "prepend_before",
        "hook": (
            "\tif not result:\n"
            "\t\timport sys, xbmcvfs;\n"
            "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\timport pov_cache_handler;\n"
            "\t\tpov_cache_handler.handle_empty(string);\n"
            "\t\treturn result\n"
        )
    },
    {
        "id": "pov_debrid_unbound_guard",
        "name": "Debrid Unbound Locals Guard",
        "description": "Initializes files and torrent_id at the top of the function to prevent UnboundLocalError in the except block.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/debrid.py",
        "marker": "# WIZARD_POV_DEBRID_RESOLVE_GUARD_v2",
        "anchor": "from modules.source_utils import supported_video_extensions, seas_ep_filter, extras_filter",
        "action": "prepend_before",
        "hook": (
            "\tfiles = None; torrent_id = None\n"
        )
    },
    {
    	"id": "wizard_pov_visibility_mgr_navigator",
    	"name": "Dynamic Visibility Manager (Widget Folders)",
    	"description": "Shadows the shortcut-folder contents in memory and hides personal Trakt/TMDB/MDBList rows when the service is not connected (also injects the MDBList row when connected). Never writes navigator.db; any failure leaves the list untouched.",
    	"addon_id": "plugin.video.pov",
    	"enabled": True,
    	"target_file": "resources/lib/menus/navigator.py",
    	"marker": "# WIZARD_POV_VISIBILITY_MGR_v2",
    	"anchor": "\t\tcontents = nc.get_shortcut_folder_contents(list_name)",
    	"action": "append_after",
    	"hook": (
    		"\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
    		"sys.path.append(p) if p not in sys.path else None; import pov_visibility_mgr; contents = pov_visibility_mgr.filter_navigator_list(contents, list_name)"
    	)
    },
    {
        "id": "pov_genre_icons_rewrite",
        "name": "POV Distinct Genre Icons",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "anchor_repeats": "first",
        "marker": "# WIZARD_POV_GENRE_ICONS_v3",
        "anchor": "\t\t\tself._add_item({'mode': mode, 'action': action, 'genre_id': value[0], 'name': genre}, 'genres.png', list_name=list_name)",
        "action": "prepend_before",
        "hook": (
            "\t\t\t# WIZARD: Loop bypass to inject distinct genre icon\n"
            "\t\t\t_icon_path = 'special://home/media/povil_icons/%s' % value[1].replace('genre_tv.', 'genre_reality.')     # (a TV film: the picture of a TV set)\n"
            "\t\t\tself._add_item({'mode': mode, 'action': action, 'genre_id': value[0], 'name': genre}, _icon_path, list_name=list_name)\n"
            "\t\t\tcontinue\n"
        )
    },
    {
        # POV puts its own folder before every picture it is given (menus/navigator.py, _add_item): the genres' own pictures, which lie in the build's
        # folder, were asked for under an address that does not exist, on every device (seen 28 Dec 2026).
        "id": "pov_whole_picture_address",
        "name": "POV A Picture With Its Whole Address",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_WHOLE_ADDRESS_v1",
        "anchor": "\t\telse: icon = media_path(iconImage)",
        "action": "append_after",
        "hook": (
            "\t\tif str(iconImage).startswith(('special://', 'http', 'resource://')): icon = iconImage\n"
        )
    },
    {
        "id": "pov_shortcut_absolute_paths",
        "name": "POV Shortcut Folder Absolute Paths",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_SHORTCUT_PATHS_v3",
        "anchor": "\t\t\t\t\ticon = item_get('iconImage') if item_get('network_id', '') != '' else '%s%s' % (icon_path, item_get('iconImage'))",
        "action": "append_after",
        "hook": (
            "\t\t\t\t\t# WIZARD: Variable shadow for absolute path hardening\n"
            "\t\t\t\t\tif icon and str(item_get('iconImage') or '').startswith(('special://', 'http', 'resource://')):\n"
            "\t\t\t\t\t\ticon = item_get('iconImage')\n"
            # The build's own folders name POV's pictures without their ending ("player"): a plain folder stood in their place
            "\t\t\t\t\telif item_get('iconImage') and '.' not in item_get('iconImage'):\n"
            "\t\t\t\t\t\ticon += '.png'\n"
        )
    },
    {
        "id": "pov_shortcut_fanart_shadow",
        "name": "POV Shortcut Fanart Shadow Fix",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_FANART_SHADOW_v4",
        # POV 6.10 has this setArt line in three builders; a bare one-line
        # anchor landed in shortcut_folders(), where the hook's item_get is
        # undefined and every folder vanished.  Pin it to the shortcut-folder
        # CONTENTS builder by its own yield, and test `icon` (defined in all
        # three) so a future move can never raise inside POV's bare except.
        "anchor": (
            "\t\t\t\t\tlistitem.setArt({'icon': icon, 'poster': icon, 'thumb': icon, 'fanart': fanart, 'banner': icon})\n"
            "\t\t\t\t\tyield (url, listitem, isFolder)"
        ),
        "action": "append_after",
        "hook": (
            "\t\t\t\t\t# WIZARD: Sequential property override to preserve fanart\n"
            "\t\t\t\t\tif 'genres/' in str(icon or ''):\n"
            "\t\t\t\t\t\tlistitem.setArt({'fanart': icon})\n"
        )
    },
    {
        "id": "pov_anime_trakt_strings",
        "name": "POV Anime Trakt Strings Translation",
        "description": "Translates hardcoded English strings in Trakt lists to Hebrew.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_ANIME_TRAKT_STRINGS_v2",
        "anchor": "\t\tcal_str, ani_str, drp_str = 'Trakt Calendar', 'Anime Calendar', 'Dropped TV Shows'",
        "action": "append_after",
        "hook": (
            "\t\t# WIZARD: Variable shadowing to translate hardcoded Anime strings\n"
            "\t\tani_str, drp_str = 'לוח שידורי אנימה', 'סדרות שנזנחו'\n"
        )
    },
    {
        "id": "pov_anime_years_breadcrumbs",
        "name": "POV Anime Years Breadcrumbs Translation",
        "description": "Translates dynamic breadcrumb titles for Anime Years.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_ANIME_YEARS_BREADCRUMBS_v2",
        "anchor": "\t\t\tlist_name = 'ANIME %s: %s %s' % (lst_ins.upper(), str(i), ls(32460))",
        "action": "append_after",
        "hook": (
            "\t\t\t# WIZARD: Variable shadowing for Hebrew breadcrumb\n"
            "\t\t\tlist_name = '%s: %s' % (('סרטי אנימה' if menu_type == 'movie' else 'סדרות אנימה'), str(i))\n"
        )
    },
    {
        "id": "pov_anime_genres_breadcrumbs",
        "name": "POV Anime Genres Breadcrumbs Translation",
        "description": "Translates dynamic breadcrumb titles for Anime Genres.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_ANIME_GENRES_BREADCRUMBS_v2",
        "anchor": "\t\t\tlist_name = 'ANIME %s: %s %s' % (lst_ins.upper(), genre, ls(32470))",
        "action": "append_after",
        "hook": (
            "\t\t\t# WIZARD: Variable shadowing for Hebrew breadcrumb\n"
            "\t\t\tlist_name = '%s: %s' % (('סרטי אנימה' if menu_type == 'movie' else 'סדרות אנימה'), genre)\n"
        )
    },
    {
        "id": "pov_genre_dict_main_loop_translation",
        "name": "POV Genre Dict Main Loop Translation",
        "description": "Translates genre dictionary keys in-memory before looping (covers both genres and anime_genres).",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "anchor_repeats": "first",
        "marker": "# WIZARD_POV_GENRE_DICT_MAIN_LOOP_v2",
        "anchor": "\t\tfor genre, value in sorted(genre_list.items()):",
        "action": "prepend_before",
        "hook": (
            "\t\t# WIZARD: Translate genre dict keys to Hebrew in memory\n"
            "\t\timport sys, xbmcvfs\n"
            "\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\tsys.path.append(_p) if _p not in sys.path else None\n"
            "\t\timport pov_translations\n"
            "\t\tgenre_list = pov_translations.translate_genres(genre_list)\n"
        )
    },
    {
        "id": "pov_genre_dict_multiselect_translation",
        "name": "POV Genre Dict Multiselect Translation",
        "description": "Translates genre dictionary keys in-memory inside the multiselect dialog view.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_GENRE_DICT_MULTISELECT_v2",
        "anchor": "\t\tgenre_list = dict(sorted(json.loads(genre_list).items()))",
        "action": "append_after",
        "hook": (
            "\t\t# WIZARD: Translate genre dict keys to Hebrew in multiselect memory\n"
            "\t\timport sys, xbmcvfs\n"
            "\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\tsys.path.append(_p) if _p not in sys.path else None\n"
            "\t\timport pov_translations\n"
            "\t\tgenre_list = pov_translations.translate_genres(genre_list)\n"
        )
    },
    {
        "id": "pov_tmdb_timeout_widen",
        "name": "POV TMDB Timeout Widen",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/tmdb_api.py",
        "marker": "# WIZARD_POV_TMDB_TIMEOUT_v3",
        "anchor": "timeout = 3.05",
        "alternatives": [{"anchor": "timeout = 5"}],
        "action": "append_after",
        "hook": (
            "timeout = 15.05  # WIZARD: Widened for mobile per-item fetch reliability\n"
        )
    },
    {
        "id": "pov_movie_networks_providers_fix",
        "name": "POV Movie Networks Providers Fix",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/tmdb_api.py",
        "marker": "# WIZARD_POV_MOVIE_NETWORKS_v5",
        "anchor": "\turl += '&sort_by=popularity.desc&certification_country=US&with_companies=%s' % network_id",
        "action": "append_after",
        "hook": (
            "\t# Current get_tmdb prepends base_url; legacy requests accepts full URLs.\n"
            "\tendpoint = '/discover/movie?language=en-US&region=US&page=%s' % page_no\n"
            "\tendpoint += '&sort_by=popularity.desc&certification_country=US&with_watch_providers=%s&watch_region=US&with_watch_monetization_types=flatrate' % network_id\n"
            "\turl = ((base_url if base_url.endswith('/3') else base_url + '/3') + endpoint\n"
            "\t       if 'requests' in globals() else '/3' + endpoint)\n"
            "\tstring = 'tmdb_movie_providers_v5_US_%s_%s' % (network_id, page_no)\n"
        )
    },
    {
        "id": "pov_recover_blank_movie",
        "name": "Retry an empty movie metadata record without clearing the cache",
        "addon_id": "plugin.video.pov", "enabled": True, "optional": True,
        "target_file": "resources/lib/indexers/metadata.py",
        "marker": "# WIZARD_POV_RETRY_BLANK_MOVIE_v1",
        "anchor": "\tmeta = metacache_get('movie', id_type, media_id)",
        "action": "append_after",
        "hook": (
            "\tif isinstance(meta, dict) and meta.get('blank_entry'):\n"
            "\t\tmeta = None\n"
            "\t\ttry:\n"
            "\t\t\tmetacache.delete_memory_cache('movie', id_type, media_id)\n"
            "\t\t\t_cached_movie = metacache_get('movie', id_type, media_id)\n"
            "\t\t\tif isinstance(_cached_movie, dict) and not _cached_movie.get('blank_entry'):\n"
            "\t\t\t\tmeta = _cached_movie\n"
            "\t\texcept Exception:\n"
            "\t\t\tpass\n"
        )
    },
    {
        "id": "pov_busy_category_menu",
        "name": "Use a temporary category menu during a navigator database lock",
        "addon_id": "plugin.video.pov", "enabled": True, "optional": True,
        "target_file": "resources/lib/menus/navigator.py",
        "marker": "# WIZARD_POV_BUSY_CATEGORY_v1",
        "anchor": "\t\tcontents = nc.currently_used_list(self.list_name)",
        "action": "prepend_before",
        "hook": (
            "\t\tif self.list_name in ('MovieList', 'TVShowList'):\n"
            "\t\t\ttry:\n"
            "\t\t\t\timport pov_nav_read_fix\n"
            "\t\t\t\tif pov_nav_read_fix.temporary_menu(self, nc, ku): return\n"
            "\t\t\texcept Exception:\n"
            "\t\t\t\tpass\n"
        )
    },
    {
        "id": "pov_movie_meta_blank_guard",
        "name": "POV Movie Meta Blank Guard",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/metadata.py",
        "marker": "# WIZARD_POV_MOVIE_META_GUARD_v3",
        "anchor": "\t\t\tmetacache_set('movie', id_type, meta, EXPIRES_2_DAYS)",
        "action": "prepend_before",
        "hook": (
            "\t\t\t# WIZARD: Bypass cache persistence and purge poisoned DB rows\n"
            "\t\t\timport sys, xbmcvfs;\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\t\timport pov_meta_handler;\n"
            "\t\t\tpov_meta_handler.clear_blank_meta();\n"
            "\t\t\treturn meta\n"
        )
    },
    {
        "id": "pov_tvshow_meta_blank_guard",
        "name": "POV TVShow Meta Blank Guard",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/metadata.py",
        "marker": "# WIZARD_POV_TVSHOW_META_GUARD_v3",
        "anchor": "\t\t\tmetacache_set('tvshow', id_type, meta, EXPIRES_2_DAYS)",
        "action": "prepend_before",
        "hook": (
            "\t\t\t# WIZARD: Bypass cache persistence and purge poisoned DB rows\n"
            "\t\t\timport sys, xbmcvfs;\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\t\timport pov_meta_handler;\n"
            "\t\t\tpov_meta_handler.clear_blank_meta();\n"
            "\t\t\treturn meta\n"
        )
    },
    {
        "id": "pov_repeat_timer_resiliency",
        "name": "RepeatTimer Crash Prevention",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/myservices.py",
        "marker": "# WIZARD_POV_REPEAT_TIMER_v1",
        "anchor": "\t\t\tself.function(*self.args, **self.kwargs)",
        "action": "prepend_before",
        "hook": (
            "try:\n"
            "    self.function(*self.args, **self.kwargs)\n"
            "except Exception:\n"
            "    pass\n"
            "continue"
        )
    },
    {
        "id": "pov_acctmgr_integration",
        "name": "POV Account Manager & Services Integration",
        "description": "Intercepts POV's My Services to route Debrid/Trakt to Account Manager and inject Gemini AI UI.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/myservices.py",
        "marker": "# WIZARD_POV_SERVICES_ACCTMGR_v2",
        "anchor": "class RepeatTimer(Timer):",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_myservices\n"
            "authorize = pov_myservices.get_authorize_override(authorize)\n"
            "\n"
        )
    },
    {
        "id": "pov_torbox_api_user_stats",
        "name": "TorBox Stats API Addition",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TORBOX_API_STATS_v3",
        "anchor": "\tdef torrent_info(self, request_id, path='torrents'):",
        "action": "prepend_before",
        "hook": (
            "\tdef user_stats(self):\n"
            "\t\tparams = {'general': 'true', 'bandwidth': 'true', 'bandwidth_grouping': 'day'}\n"
            "\t\tif hasattr(self, 'api'): return self.api('get', '/v1/api/user/stats', params=params)\n"
            "\t\turl = 'user/stats'\n"
            "\t\treturn self._get(url, params=params)\n\n"
        )
    },
    {
        "id": "pov_torbox_usage_ui",
        "name": "TorBox Usage UI",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/debrids/tb_cloud.py",
        "marker": "# WIZARD_POV_TORBOX_USAGE_UI_v3",
        "anchor": "\t\t\tappend('[B]Downloaded[/B]: %s' % account_info['total_downloaded'])",
        "action": "append_after",
        "hook": (
            "\t\t\timport sys, xbmcvfs\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\t\tsys.path.append(p) if p not in sys.path else None\n"
            "\t\t\timport pov_torbox_usage\n"
            "\t\t\tkodi_utils.hide_busy_dialog()\n"
            "\t\t\treturn pov_torbox_usage.show_textviewer_and_exit(self, account_info)\n"
        )
    },
    {
        "id": "pov_trakt_empty_cache_fix",
        "name": "Trakt Empty Cache Prevention",
        "description": "Prevents transient empty Trakt API responses from being permanently cached.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/trakt_cache.py",
        "marker": "# WIZARD_POV_TRAKT_EMPTY_CACHE_v3",  # Bumped marker version due to anchor change
        "anchor": "dbcur.execute(TC_BASE_SET, (string, json.dumps(result)))",
        "action": "prepend_before",
        "hook": (
        "\timport sys, xbmcvfs\n"
        "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
        "\tsys.path.append(p) if p not in sys.path else None\n"
        "\timport pov_trakt_cache\n"
        "\tif pov_trakt_cache.is_empty_result(result, string): return result\n"
        )
    },
    {
        "id": "pov_trakt_table_clear_guard",
        "name": "Trakt Cache Table Creation Guard",
        "description": "Ensures trakt_data table exists before the clear loop, preventing silent deletion failures.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/trakt_cache.py",
        "marker": "# WIZARD_POV_TRAKT_TABLE_CLEAR_v3",
        "anchor": "def clear_all_trakt_cache_data(refresh=True):",
        "action": "append_after",
        "hook": (
        "# WIZARD: Ensure trakt_data table exists before clearing cache\n"
        "\ttry:\n"
        "\t\tTraktCache().dbcur.execute('CREATE TABLE IF NOT EXISTS trakt_data (id TEXT UNIQUE, data TEXT)')\n"
        "\texcept Exception: pass\n"
        )
    },
    {
        "id": "wizard_pov_view_mode_fix",
        "name": "Persistent View Mode Patcher",
        "description": "Fixes the intermittent bug where navigating to a new page resets the view to a plain list instead of the user's chosen view.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/kodi_utils.py",
        "marker": "# WIZARD_POV_VIEW_MODE_FIX_v2",
        "anchor": "for _ in range(60):",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_view_mode\n"
            "pov_view_mode.force_view(view_id, content)\n"
            "return\n"
        )
    },
    {
        "id": "pov_addon_window_import",
        "name": "POV Addon Window Patcher (Import Scope)",
        "description": "Waits out Kodi's unknown-addon window on import and on every later Addon() call (POV 6.10.06 builds it per settings read) to prevent background service death.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/kodi_utils.py",
        "marker": "# WIZARD_POV_ADDON_WINDOW_IMPORT_v3",
        "anchor": "from xbmcaddon import Addon",
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_addon_window\n"
            "pov_addon_window.wait_for_window()\n"
            "Addon = pov_addon_window.patient_addon(Addon)"
        )
    },
    {
        "id": "pov_addon_window_func",
        "name": "POV Addon Window Patcher (Function Scope)",
        "description": "Retired: POV 6.10.06 defines addon() after this block, so it no longer took effect; the import-scope patch now makes every Addon() call wait out the restart window.",
        "addon_id": "plugin.video.pov",
        "enabled": False,
        "target_file": "resources/lib/modules/kodi_utils.py",
        "marker": "# WIZARD_POV_ADDON_WINDOW_FUNC_v2",
        "anchor": "def addon_installed(addon_id):",
        "action": "prepend_before",
        "hook": (
            "def addon(addon_id='plugin.video.pov'):\n"
            "\timport sys, xbmcvfs\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\tsys.path.append(p) if p not in sys.path else None\n"
            "\timport pov_addon_window\n"
            "\treturn pov_addon_window.safe_addon(addon_id)\n\n"
        )
    },
    {
        "id": "wizard_pov_widget_refresh",
        "name": "Home Widget Refresh Ping (retired)",
        "description": "Retired after the Container.Refresh -> UpdateLibrary ping caused a field native crash on Trakt add; stock Container.Refresh remains.",
        "addon_id": "plugin.video.pov",
        "enabled": False,
        "target_file": "resources/lib/modules/kodi_utils.py",
        "marker": "# WIZARD_POV_WIDGET_REFRESH_v2",
        "anchor": "return execute_builtin('Container.Refresh')",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import kodi_widget_refresh\n"
            "kodi_widget_refresh.ping()\n"
        )
    },
    {
        "id": "wizard_pov_combined_discover",
        "name": "Unified Discover Builder",
        "description": "Injects a unified Movie+TV search and trending data source for skin integrations like AF3.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/tmdb.py",
        "marker": "# WIZARD_POV_COMBINED_DISCOVER_v3",
        "anchor": "return tmdb_api.list_details(self.list_id)",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_combined_discover\n"
            "_pov_res = pov_combined_discover.handle_fetch(self.params)\n"
            "if _pov_res is not None: return _pov_res\n"
        )
    },
    {
        "id": "pov_network_id_fix",
        "name": "POV Movie Streaming Tile Fix",
        "description": "Shadows tmdb_movies_networks mapping to prevent Kodi hanging on streaming tiles.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/movies.py",
        "marker": "# WIZARD_POV_NETWORK_ID_FIX_v2",
        "anchor": "\ttmdb_special_key_dict = {'tmdb_movies_networks': 'company', 'tmdb_movies_year': 'year', 'tmdb_moviesanime_year': 'year'}",
        "action": "append_after",
        "hook": (
            "\ttmdb_special_key_dict['tmdb_movies_networks'] = 'network_id'"
        )
    },
    {
      "id": "wizard_pov_logger_enable_movies",
      "name": "Content Logger Enable (Movies)",
      "description": "Installs the exception tracer before run() builds any items.",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/movies.py",
      "marker": "# WIZARD_POV_LOGGER_ENABLE_MOVIES_v2",
      "anchor": "\t\t\tparams_get = self.params.get",
      "action": "prepend_before",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.enable()"
      )
    },
    {
      "id": "wizard_pov_logger_disable_movies",
      "name": "Content Logger Disable (Movies)",
      "description": "Tears down the exception tracer once run() finishes.",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/movies.py",
      "marker": "# WIZARD_POV_LOGGER_DISABLE_MOVIES_v2",
      "anchor": "\t\tkodi_utils.set_view_mode(view_type, content_type, self.is_widget)",
      "action": "append_after",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.disable()"
      )
    },
    {
      "id": "wizard_pov_logger_enable_tvshows",
      "name": "Content Logger Enable (TV Shows)",
      "description": "Installs the exception tracer before run() builds any items.",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/tvshows.py",
      "marker": "# WIZARD_POV_LOGGER_ENABLE_TVSHOWS_v2",
      "anchor": "\t\t\tparams_get = self.params.get",
      "action": "prepend_before",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.enable()"
      )
    },
    {
      "id": "wizard_pov_logger_disable_tvshows",
      "name": "Content Logger Disable (TV Shows)",
      "description": "Tears down the exception tracer once run() finishes.",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/tvshows.py",
      "marker": "# WIZARD_POV_LOGGER_DISABLE_TVSHOWS_v2",
      "anchor": "\t\tkodi_utils.set_view_mode(view_type, content_type, self.is_widget)",
      "action": "append_after",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.disable()"
      )
    },
    {
      "id": "wizard_pov_logger_enable_episodes",
      "name": "Content Logger Enable (Episodes)",
      "description": "Installs the exception tracer before run() builds any items.",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/episodes.py",
      "marker": "# WIZARD_POV_LOGGER_ENABLE_EPISODES_v3",
      "anchor": "\tparams_get = self.params.get",
      "action": "prepend_before",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.enable()"
      )
    },
    {
      "id": "wizard_pov_logger_disable_episodes",
      "name": "Content Logger Disable (Episodes)",
      "description": "Tears down the exception tracer once run() finishes (episodes.py's run() ends at the focus_index line, not set_view_mode).",
      "addon_id": "plugin.video.pov",
      "enabled": False,
      "target_file": "resources/lib/menus/episodes.py",
      "marker": "# WIZARD_POV_LOGGER_DISABLE_EPISODES_v3",
      "anchor": "\tif index: kodi_utils.focus_index(index)",
      "action": "append_after",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_content_logger; pov_content_logger.disable()"
      )
    },
    {
      "id": "wizard_pov_my_lists_movies",
      "name": "My Lists Dispatch Hook (Movies)",
      "description": "Populates self.list for tmdb_my_movies / trakt_my_movies by merging TMDB favorites+watchlist or Trakt collection+watchlist+favorites, before POV's own dispatch chain runs (and no-ops for every other action).",
      "addon_id": "plugin.video.pov",
      "enabled": True,
      "target_file": "resources/lib/menus/movies.py",
      "marker": "# WIZARD_POV_MY_LISTS_MOVIES_v3",
      "anchor": "\t\t\texcept ValueError: page_no = params_get('new_page')",
      "action": "append_after",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_my_lists; pov_my_lists.maybe_populate_movies(self, page_no)"
      )
    },
    {
      "id": "wizard_pov_my_lists_tvshows",
      "name": "My Lists Dispatch Hook (TV Shows)",
      "description": "Populates self.list for tmdb_my_tvshows / trakt_my_tvshows by merging TMDB favorites+watchlist or Trakt collection+watchlist+favorites, before POV's own dispatch chain runs (and no-ops for every other action).",
      "addon_id": "plugin.video.pov",
      "enabled": True,
      "target_file": "resources/lib/menus/tvshows.py",
      "marker": "# WIZARD_POV_MY_LISTS_TVSHOWS_v3",
      "anchor": "\t\t\texcept ValueError: page_no = params_get('new_page')",
      "action": "append_after",
      "hook": (
        "import sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); "
        "sys.path.append(p) if p not in sys.path else None; import pov_my_lists; pov_my_lists.maybe_populate_tvshows(self, page_no)"
      )
    },
    {
        "id": "pov_debrid_status",
        "name": "Debrid Expiry Notification Override",
        "description": "Dynamically disables POV's upstream generic debrid notification in memory to prevent duplication with the custom build's Hebrew UI toasts.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/service.py",
        "marker": "# WIZARD_POV_DEBRID_STATUS_v2",
        "alternatives": [{"anchor": "\tfrom modules.entry import SettingsMonitor"}],
        "anchor": "\t__import__('entry').SettingsMonitor()()",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_debrid_status;\n"
            "pov_debrid_status.run(locals())\n"
        )
    },
    {
        "id": "pov_custom_debrid_toasts",
        "name": "Custom Debrid Startup Toasts",
        "description": "Fires Hebrew-localized, icon-aware Debrid subscription status notifications when Kodi starts, replacing the generic upstream toasts.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/service.py",
        "marker": "# WIZARD_POV_CUSTOM_DEBRID_TOASTS_v2",
        "alternatives": [{"anchor": "\tfrom modules.entry import SettingsMonitor"}],
        "anchor": "\t__import__('entry').SettingsMonitor()()",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs, threading;\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\tsys.path.append(p) if p not in sys.path else None;\n"
            "\timport pov_custom_debrid_toasts;\n"
            "\tthreading.Thread(target=pov_custom_debrid_toasts.run, args=(locals(),)).start()\n"
        )
    },
    {
        "id": "wizard_fav_refresh_manage",
        "name": "Favorites Refresh (List Manager)",
        "description": "Forces the UI container to refresh immediately when adding a title to TMDB/Trakt/MDBList, preventing stale views.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/list_helper.py",
        "marker": "# WIZARD_FAV_REFRESH_MANAGE_v2",
        "anchor": "return self.execute_toggle(choice, action_add)",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_fav_refresh_manage;\n"
            "return pov_fav_refresh_manage.run(locals())"
        )
    },
    {
        "id": "wizard_fav_refresh_dialog",
        "name": "Favorites Refresh (Local Dialogs)",
        "description": "Forces the UI container to refresh immediately when adding/removing a title to POV-local favorites, preventing stale views. Guards against search crashes.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/dialogs.py",
        "marker": "# WIZARD_FAV_REFRESH_DIALOG_v4",
        "anchor": "if refresh: container_refresh()",
        # POV 6.10.06 was republished (same version) with dialogs.py
        # importing `kodi_utils as ku`; a fresh install stopped on this
        # missing anchor ("Fresh source patches are incomplete", Oct 2026).
        "alternatives": [{"anchor": "if refresh: ku.container_refresh()"}],
        "action": "prepend_before",
        "hook": (
            "\trefresh = 'search' not in (__import__('xbmc').getInfoLabel('Container.FolderPath') or '').lower()\n"
            # v4: the home's rows of saved titles carry this property in their
            # address (Onyx), so a change reloads them at once -- Container.Refresh
            # reaches the open list only, and on the home screen nothing.
            "\t__import__('xbmcgui').Window(10000).setProperty('povil.lists.t', str(__import__('time').time()))\n"
        )
    },
    # POV's question on its own favourites, in Hebrew (a viewer's screen, via the owner, Nov 2026: "Add To POV
    # מועדפים?" with Cancel / OK -- the build had only the word "favourites" in Hebrew, inside an English sentence).
    # The sentence is POV's '%s POV %s?' with its words in English order; in Hebrew it is one phrase of its own.
    # The buttons are POV's strings 32839 / 32840 (pov_ui_labels.py).
    {
        "id": "pov_fav_question_he_add",
        "name": "POV favourites question in Hebrew (add)",
        "description": "Asks 'להוסיף למועדפים של POV?' instead of 'Add To POV מועדפים?'.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/dialogs.py",
        "marker": "# WIZARD_POV_FAV_QUESTION_HE_ADD_v1",
        "anchor": "text = '%s[CR][CR]%s POV %s?' % (title, ls(32602), ls(32453))",
        "action": "append_after",
        "hook": "text = '%s[CR][CR]להוסיף למועדפים של POV?' % title\n"
    },
    {
        "id": "pov_fav_question_he_remove",
        "name": "POV favourites question in Hebrew (remove)",
        "description": "Asks 'להסיר מהמועדפים של POV?' instead of 'Remove From POV מועדפים?'.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/dialogs.py",
        "marker": "# WIZARD_POV_FAV_QUESTION_HE_REMOVE_v1",
        "anchor": "text = '%s[CR][CR]%s POV %s?' % (title, ls(32603), ls(32453))",
        "action": "append_after",
        "hook": "text = '%s[CR][CR]להסיר מהמועדפים של POV?' % title\n"
    },
    {
        "id": "pov_ad_unbound_guard",
        "name": "POV AllDebrid Unbound Guard",
        "description": "Prevents crash in except block by ensuring torrent_id is bound.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/alldebrid_api.py",
        "marker": "# WIZARD_POV_AD_UNBOUND_GUARD_v2",
        "anchor": "from modules.source_utils import supported_video_extensions",
        "action": "append_after",
        "hook": (
            "torrent_id = None\n"
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_debrid_guardian\n"
            "pov_debrid_guardian.log_guard_active('alldebrid')"
        )
    },
    {
        "id": "pov_rd_unbound_guard",
        "name": "POV RealDebrid Unbound Guard",
        "description": "Prevents crash in except block by ensuring torrent_id is bound.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/realdebrid_api.py",
        "marker": "# WIZARD_POV_RD_UNBOUND_GUARD_v2",
        "anchor": "from modules.source_utils import supported_video_extensions",
        "action": "append_after",
        "hook": (
            "torrent_id = None\n"
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_debrid_guardian\n"
            "pov_debrid_guardian.log_guard_active('realdebrid')"
        )
    },
    {
        "id": "pov_tb_unbound_guard",
        "name": "POV TorBox Unbound Guard",
        "description": "Prevents crash in except block by ensuring path and torrent_id are bound.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TB_UNBOUND_GUARD_v2",
        "anchor": "from modules.source_utils import supported_video_extensions",
        "action": "append_after",
        "hook": (
            "\t\tpath = None\n"
            "\t\ttorrent_id = None\n"
            "\t\timport sys, xbmcvfs\n"
            "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\tsys.path.append(p) if p not in sys.path else None\n"
            "\t\timport pov_debrid_guardian\n"
            "\t\tpov_debrid_guardian.log_guard_active('torbox')\n"
        )
    },
    {
        "id": "pov_tb_new_item",
        "name": "TorBox: the files of a source added a moment ago",
        "description": "TorBox answers from a copy of the account that may not know yet what it has just taken; POV threw such a source out.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TB_NEW_ITEM_v1",
        "anchor": "path = '/v1/api/usenet/mylist' if 'usenet' in path else '/v1/api/torrents/mylist'",
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_tb_fresh\n"
            "return pov_tb_fresh.info(self, path, request_id)\n"
        )
    },
    {
        "id": "pov_tb_new_folder",
        "name": "TorBox: a folder of the cloud that is new",
        "description": "The same for a folder that is opened in the TorBox cloud.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TB_NEW_FOLDER_v1",
        "anchor": "path = '/v1/api/%s/mylist' % mediatype",
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_tb_fresh\n"
            "return pov_tb_fresh.info(self, path, request_id, longest=1.0)\n"
        )
    },
    {
        "id": "pov_torbox_url_fix_indexers",
        "name": "POV TorBox Malformed URL Fix (Indexers)",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TORBOX_URL_FIX_v4",
        "anchor": "if user_ip: params['user_ip'] = user_ip",
        "action": "append_after",
        "hook": "import sys, xbmcvfs\np = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif p not in sys.path: sys.path.append(p)\nimport pov_torbox_url_fix\nraw = self.api('get', path, params=params) if hasattr(self, 'api') else self._get(path, params=params)\nreturn pov_torbox_url_fix.safe_url(raw)"
    },
    {
        "id": "pov_ad_error_log",
        "name": "POV AllDebrid Error Log",
        "description": "Logs AllDebrid HTTP 200 soft-errors before POV swallows them.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/alldebrid_api.py",
        "marker": "# WIZARD_POV_AD_ERROR_LOG_v3",
        "anchor": "response = response.json() if 'json' in response.headers.get('Content-Type', '') else response",
        "alternatives": [{"anchor": "response = response.json()"}],
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_debrid_guardian\n"
            "pov_debrid_guardian.log_debrid_error('alldebrid', response, locals().get('path', ''))"
        )
    },
    {
        "id": "pov_tb_error_log",
        "name": "POV TorBox Error Log",
        "description": "Logs TorBox HTTP 200 soft-errors before POV swallows them.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/torbox_api.py",
        "marker": "# WIZARD_POV_TB_ERROR_LOG_v3",
        "anchor": "response = response.json() if 'json' in response.headers.get('Content-Type', '') else response",
        "alternatives": [{"anchor": "response = response.json()"}],
        "action": "append_after",
        "hook": (
            "\t\timport sys, xbmcvfs\n"
            "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\tsys.path.append(p) if p not in sys.path else None\n"
            "\t\timport pov_debrid_guardian\n"
            "\t\tpov_debrid_guardian.log_debrid_error('torbox', response, locals().get('path', ''))\n"
        )
    },
    {
        "id": "pov_pm_error_log",
        "name": "POV Premiumize Error Log",
        "description": "Logs Premiumize HTTP 200 soft-errors before POV swallows them.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/premiumize_api.py",
        "marker": "# WIZARD_POV_PM_ERROR_LOG_v3",
        "anchor": "result = self._post(url, data)",
        "alternatives": [{"anchor": "return response.json()", "action": "prepend_before",
                         "hook": "import sys, xbmcvfs\np = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif p not in sys.path: sys.path.append(p)\nimport pov_debrid_guardian\npov_debrid_guardian.log_debrid_error('premiumize', response.json(), path)"}],
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_debrid_guardian\n"
            "pov_debrid_guardian.log_debrid_error('premiumize', result, locals().get('url', ''))"
        )
    },
    {
        "id": "pov_debrid_timeout",
        "name": "Debrid Timeout Resiliency",
        "description": "Prevents source erasure when a debrid provider times out by injecting unconfirmed tuples.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_DEBRID_TIMEOUT_v3",
        "anchor": "self.monitor(threads, debrid_format, True)",
        "action": "append_after",
        "hook": (
            "\t\t\timport sys, xbmcvfs\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\t\tif p not in sys.path: sys.path.append(p)\n"
            "\t\t\timport pov_debrid_timeout\n"
            "\t\t\tpov_debrid_timeout.run(self, threads, torrent_sources)\n"
        )
    },
    {
        "id": "pov_provider_rank",
        "name": "Unknown Provider Crash Guard",
        "description": "Intercepts sort ranking to prevent KeyErrors on unregistered 3rd party providers.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_PROVIDER_RANK_v2",
        "anchor": "return self.source.provider_sort_ranks[account_type] or 11",
        "action": "prepend_before",
        "hook": "return self.source.provider_sort_ranks.get(account_type) or 11\n"
    },
    {
        "id": "pov_heb_prewarm",
        "name": "Hebrew Subtitles Prewarm",
        "description": "Triggers background subtitle cache pre-warming concurrently with video scraping.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_HEB_PREWARM_v2",
        "anchor": "results = self.get_sources()",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_prewarm;\n"
            "pov_prewarm.run(self.meta)\n"
        )
    },
    {
        "id": "pov_playback_capture",
        "name": "Source Name Stash & Playback Capture",
        "description": "Stashes played source names into Window properties and captures source for re-selection.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_PLAYBACK_CAPTURE_v4",
        "anchor": "return POVPlayer().run(link, self.meta, progress_media)",
        "alternatives": [{"anchor": "return POVPlayer().run(link, item.get('name'), self.meta, progress_media)"}],
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs;\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\tsys.path.append(p) if p not in sys.path else None;\n"
            "\timport pov_source_remember;\n"
            "\tpov_source_remember.run_capture(self, item, link)\n"
        )
    },
    {
        "id": "pov_reorder_sources",
        "name": "Remember Source Auto-Pick Reorder",
        "description": "Moves previously picked sources to the top of the UI list with a visual marker; with the viewer's option on, plays that source at once.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_REORDER_SOURCES_v4",
        "anchor": "window_style = results_xml_style()",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs;\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\tsys.path.append(p) if p not in sys.path else None;\n"
            "\timport pov_source_remember;\n"
            # v4: the viewer's option (off unless chosen): the remembered source plays at
            # once; play_file() goes on to the next source if it does not resolve.
            # getattr: POV keeps this hook when the Wizard beside it is an older one (QA,
            # Nov 2026: a Wizard without should_play() took POV's source list down with an
            # AttributeError) -- then the list is shown, as before.
            "\tif pov_source_remember.run_reorder(self, results) and getattr(pov_source_remember, 'should_play', lambda _s: False)(self): return self.play_file(results, results[0])\n"
        )
    },
    {
        "id": "pov_legacy_scrapers",
        "name": "Legacy Internal Scrapers Support",
        "description": "Restores loading of 3rd-party scrapers from the old resources/lib/scrapers/ directory without import failures.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/sources.py",
        "marker": "# WIZARD_POV_LEGACY_SCRAPERS_v3",
        "anchor": "for loader, module_name, is_pkg in pkgutil.iter_modules([source_path]):",
        "action": "prepend_before",
        "hook": (
            "\t\timport sys, xbmcvfs\n"
            "\t\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\t\tif _p not in sys.path: sys.path.append(_p)\n"
            "\t\timport pov_legacy_scrapers\n"
            "\t\tpov_legacy_scrapers.run(self, source_path, append, prescrape)\n"
        )
    },
    {
        "id": "pov_resolve_diag",
        "name": "Debrid Resolve Diagnostics",
        "description": "Expands opaque selected_files exceptions to include file counts and filter rejection details.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/debrid.py",
        "marker": "# WIZARD_POV_RESOLVE_DIAG_v2",
        "anchor": "if not selected_files: raise Exception('selected_files failed')",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_resolve_diag;\n"
            "pov_resolve_diag.run(self, files, selected_files)\n"
        )
    },
    {
        "id": "pov_debrid_error_guard",
        "name": "Debrid Timeout Error Guard",
        "description": "Safely wraps direct provider cache checks, returning a tuple on timeout to preserve checked states.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/debrid.py",
        "marker": "# WIZARD_POV_DEBRID_ERROR_GUARD_v2",
        "anchor": "if self.debrid in ('rd', 'realdebrid'):",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_debrid_error_guard;\n"
            "_wiz_res = pov_debrid_error_guard.run(self, unchecked_hashes);\n"
            "if _wiz_res is not None: return _wiz_res\n"
        )
    },
    {
        "id": "pov_trakt_reauth_recovery",
        "name": "Trakt 401 Reauth Recovery",
        "description": "Intercepts Trakt 401 Unauthorized errors and safely refreshes token instead of dropping syncs for 30 mins.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/trakt_api.py",
        "marker": "# WIZARD_POV_TRAKT_REAUTH_v2",
        "anchor": "def trakt_sync_activities(force_update=False, init_callback=None, monitor=None):",
        # POV 6.11.04 dropped the monitor argument (issue 442); the hook does not use it
        "alternatives": [{"anchor": "def trakt_sync_activities(force_update=False, init_callback=None):"}],
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_trakt_reauth\n"
            "pov_trakt_reauth.run(sys.modules[__name__])\n"
        )
    },
    {
        "id": "pov_shared_http_tmdb",
        "name": "Defer verified shared HTTP clients (TMDB)",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/tmdb_api.py",
        "marker": "# WIZARD_POV_SHARED_HTTP_TMDB_v2",
        "anchor": "from session import session, HTTPAdapter, Retry",
        "alternatives": [{"anchor": "import requests", "superseded": True},
                         {"anchor": "from modules.session import session, HTTPAdapter, Retry",
                          "hook": (
                              "import sys, xbmcvfs, xbmcaddon\n"
                              "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                              "sys.path.append(p) if p not in sys.path else None\n"
                              "import pov_http_session\n"
                              "pov_http_session.install(xbmcvfs.translatePath('special://home/addons/plugin.video.pov/resources/lib/modules/session.py'), "
                              "getattr(pov_http_session, 'pov_version', str)(), 'modules.session')\n"
                          )}],
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs, xbmcaddon\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_http_session\n"
            "pov_http_session.install(xbmcvfs.translatePath('special://home/addons/plugin.video.pov/resources/lib/session.py'), "
            "getattr(pov_http_session, 'pov_version', str)())\n"
        )
    },
    {
        "id": "pov_shared_http_trakt",
        "name": "Defer verified shared HTTP clients (Trakt)",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/trakt_api.py",
        "marker": "# WIZARD_POV_SHARED_HTTP_TRAKT_v2",
        "anchor": "from session import session, HTTPAdapter, Retry",
        "alternatives": [{"anchor": "import requests", "superseded": True},
                         {"anchor": "from modules.session import session, HTTPAdapter, Retry",
                          "hook": (
                              "import sys, xbmcvfs, xbmcaddon\n"
                              "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                              "sys.path.append(p) if p not in sys.path else None\n"
                              "import pov_http_session\n"
                              "pov_http_session.install(xbmcvfs.translatePath('special://home/addons/plugin.video.pov/resources/lib/modules/session.py'), "
                              "getattr(pov_http_session, 'pov_version', str)(), 'modules.session')\n"
                          )}],
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs, xbmcaddon\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_http_session\n"
            "pov_http_session.install(xbmcvfs.translatePath('special://home/addons/plugin.video.pov/resources/lib/session.py'), "
            "getattr(pov_http_session, 'pov_version', str)())\n"
        )
    },
    {
        "id": "pov_http_lazy_tmdb",
        "name": "TMDb HTTP Lazy Import",
        "description": "Defers requests module initialization on cold boot to speed up widgets.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/tmdb_api.py",
        "marker": "# WIZARD_POV_HTTP_LAZY_TMDB_v3",
        "anchor": "import requests",
        "alternatives": [{"anchor": "from session import session, HTTPAdapter, Retry", "superseded": True},
                         {"anchor": "from modules.session import session, HTTPAdapter, Retry", "superseded": True}],
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_http_lazy\n"
            "pov_http_lazy.run()\n"
        )
    },
    {
        "id": "pov_http_lazy_trakt",
        "name": "Trakt HTTP Lazy Import",
        "description": "Defers requests module initialization on cold boot to speed up widgets.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/trakt_api.py",
        "marker": "# WIZARD_POV_HTTP_LAZY_TRAKT_v3",
        "anchor": "import requests",
        "alternatives": [{"anchor": "from session import session, HTTPAdapter, Retry", "superseded": True},
                         {"anchor": "from modules.session import session, HTTPAdapter, Retry", "superseded": True}],
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "sys.path.append(p) if p not in sys.path else None\n"
            "import pov_http_lazy\n"
            "pov_http_lazy.run()\n"
        )
    },
    {
        "id": "pov_source_quality_fix",
        "name": "POV Source Quality Badge Fix",
        "description": "Corrects SD badges for sources that are actually HD/4K based on release names and re-sorts them.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/windows/sources.py",
        "marker": "# WIZARD_POV_SOURCE_QUALITY_v2",
        "anchor": "for count, item in enumerate(self.results, 1):",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_source_quality_v2;\n"
            "pov_source_quality_v2.run(locals())"
        )
    },
    {
        "id": "pov_subtitle_match_percent",
        "name": "POV Subtitle Match Percentage",
        "description": "Prepends Hebrew subtitle match percentage to the source size label.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/windows/sources.py",
        "marker": "# WIZARD_POV_SUB_MATCH_v2",
        "anchor": "set_property('tikiskins.size_label', get('size_label', 'N/A'))",
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_sub_match_v2;\n"
            "pov_sub_match_v2.run(locals())"
        )
    },
    {
        "id": "pov_subtitle_match_refresh",
        "name": "POV Late Subtitle Badges",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/windows/sources.py",
        "marker": "# WIZARD_POV_SUB_MATCH_REFRESH_v1",
        "anchor": "self.win.addItems(self.item_list)",
        "action": "append_after",
        "hook": "import sys, xbmcvfs\np = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\nif p not in sys.path: sys.path.append(p)\nimport pov_sub_match_v2\npov_sub_match_v2.refresh_when_ready(self)"
    },
    {
        "id": "pov_navigator_read_fix",
        "name": "POV Navigator DB Parse Interceptor",
        "description": "Intercepts jsloads on navigator cache to fallback to AST literal evaluation for legacy repr-formatted DB rows.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/navigator_cache.py",
        "marker": "# WIZARD_POV_NAV_READ_FIX_v2",
        "anchor": "navigator_cache = NavigatorCache()",
        "action": "append_after",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_nav_read_fix;\n"
            "pov_nav_read_fix.run(navigator_cache)"
        )
    },
    {
        "id": "pov_aiostreams_credentials_fix",
        "name": "POV AIOStreams Credentials Guard",
        "description": "Prevents AIOStreams from swallowing all scrapes when enabled but missing user credentials.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/settings.py",
        "marker": "# WIZARD_POV_AIOSTREAMS_FIX_v4",
        "anchor": "\tsettings.extend(item[1] for item in (",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\tif p not in sys.path: sys.path.append(p)\n"
            "\timport pov_aiostreams_fix\n"
            "\tsettings = pov_aiostreams_fix.enforce_credentials(settings)\n"
            "\timport pov_legacy_scrapers\n"
            "\tsettings = pov_legacy_scrapers.enabled_settings(settings)"
        )
    },
    {
        "id": "mdblist_api_redact_and_reauth_prep",
        "name": "MDBList API Redact Log",
        "description": "Redacts API keys in logs via exception class shadowing.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_REAUTH_PREP_v2",
        "anchor": "\t\tlogger('mdblist error', str(e))",
        "action": "prepend_before",
        "hook": (
            "\t\t_orig_e = e; e = type('RedactedE', (Exception,), {'__str__': lambda s: __import__('re').sub(r'apikey=[^&\\s]+', 'apikey=***', str(_orig_e)), 'response': getattr(_orig_e, 'response', None)})();\n"
        )
    },
    {
        "id": "mdblist_api_reauth_retry",
        "name": "MDBList API 401 Reauth Retry",
        "description": "Transparently recovers from expired MDBList tokens on 401.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_REAUTH_RETRY_v3",
        "anchor": "\t\tlogger('mdblist error', str(e))",
        "action": "append_after",
        "hook": (
            "\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\t\t_ai_retry = pov_mdblist_patch_logic.handle_401_reauth(_orig_e, path, params, json, method, locals().get('response'));\n"
            "\t\tif _ai_retry is not None: return _ai_retry\n"
        )
    },
    {
        "id": "mdblist_expiry_auth_mode_guard",
        "name": "MDBList expiry auth mode guard",
        "description": "Verify a legacy API-key connection before an obsolete OAuth refresh can replace it.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_EXPIRY_AUTH_v1",
        "anchor": "\tif interval + current >= expires: mdbl_refresh()",
        "action": "prepend_before",
        "hook": (
            "\tif interval + current >= expires:\n"
            "\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n"
            "\t\tif pov_mdblist_patch_logic.repair_api_key_auth(): return\n"
        )
    },
    {
        "id": "mdblist_cache_verified_reads",
        "name": "MDBList cache verified reads",
        "description": "Do not cache failed reads; recover legacy empty caches without changing account data.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/caches/mdbl_cache.py",
        "marker": "# WIZARD_POV_MDBL_CACHE_READS_v1",
        "anchor": "\tdbcur = MDBLCache().dbcur",
        "alternatives": [{"anchor": "\twith MDBLCache() as mc:\n\t\tmc.dbcur.execute(MC_BASE_GET, (string,))"}],
        "action": "prepend_before",
        "hook": "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n\treturn pov_mdblist_patch_logic.cache_list(function, string, url)\n"
    },
    {
        "id": "mdblist_response_pagination",
        "name": "MDBList bucketed response pagination",
        "description": "Preserve pagination headers for collection and watchlist JSON objects as well as native arrays.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_RESPONSE_PAGES_v1",
        "anchor": "\t\tif isinstance(result, list):", "action": "prepend_before",
        "hook": "\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n\t\tresult = pov_mdblist_patch_logic.list_response_pagination(result, response)\n"
    },
    {
        "id": "mdblist_collection_parent_projection",
        "name": "MDBList collection parent shows",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_COLLECTION_PARENTS_v1",
        "anchor": "\tresults = results['movies' if mediatype in ('movie', 'movies') else 'shows']",
        "action": "prepend_before",
        "hook": "\tif list_type == 'collection':\n\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n\t\treturn pov_mdblist_patch_logic.collection_items(results, mediatype)\n"
    },
    {
        "id": "mdblist_complete_pagination",
        "name": "MDBList complete pagination",
        "description": "Reject unavailable or incomplete pages rather than reporting an empty list. "
                       "POV 6.12 hands the request over as {'path', 'params'} (paginated_list reads both).",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_PAGES_v1",
        "anchor": "\tparams = {'limit': 1000}", "action": "prepend_before",
        "alternatives": [{"anchor": "\tif isinstance(url, dict): url, params = url['path'], url.get('params')"}],
        "hook": "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n\treturn pov_mdblist_patch_logic.paginated_list(url, MAX_LIST_ITEMS)\n"
    },
    {
        "id": "mdblist_manager_read_failure",
        "name": "MDBList manager read failure",
        "description": "Keep failed authorization out of the add/remove selection flow.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/menus/mdblist.py",
        "marker": "# WIZARD_POV_MDBL_MANAGER_READ_v1",
        "anchor": "class MdbListManager(list_helper.BaseListManager):", "action": "append_after",
        "hook": "# Guard only MDBList reads; keep native mutations.\n\tdef manage(self):\n\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic\n\t\ttry: return super().manage()\n\t\texcept pov_mdblist_patch_logic.MDBListUnavailable:\n\t\t\treturn pov_mdblist_patch_logic.notify_unavailable()\n\n"
    },
    {
        "id": "mdblist_api_scrobble_stop",
        "name": "MDBList Watch Scrobble Fix",
        "description": "Clears MDBList paused state when marking as watched.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_SCROBBLE_STOP_v2",
        "anchor": "\tsuccess = result[result_key][success_key] > 0",
        "action": "append_after",
        "hook": (
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\tpov_mdblist_patch_logic.scrobble_stop_if_watched(action, key, media, media_id, season, episode)\n"
        )
    },
    {
        "id": "mdblist_activity_failed_read",
        "name": "MDBList failed activity read",
        "description": "Preserve watched and progress data when authorization or the network fails.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_ACTIVITY_READ_v1",
        "anchor": "\t\tlogger('mdblist error', str(latest))", "action": "append_after",
        "hook": "\t\treturn 'failed'\n"
    },
    {
        "id": "mdblist_api_add_to_list_guard",
        "name": "MDBList Add to List Guard",
        "description": "Prevents crash on 404 when adding to list.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_ADD_LIST_GUARD_v2",
        "anchor": "\tif result['added']['movies'] + result['added']['shows'] == 0: return kodi_utils.notify_failed()",
        "action": "prepend_before",
        "hook": "\tif not result: return kodi_utils.notify_failed()\n"
    },
    {
        "id": "mdblist_api_add_to_coll_guard",
        "name": "MDBList Add to Collection Guard",
        "description": "Prevents crash on 404 when adding to collection.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_ADD_COLL_GUARD_v2",
        "anchor": "\tif result['updated']['movies'] + result['updated']['shows'] == 0: return kodi_utils.notify_failed()",
        "action": "prepend_before",
        "hook": "\tif not result: return kodi_utils.notify_failed()\n"
    },
    {
        "id": "mdblist_api_sync_guard",
        "name": "MDBList Sync Tuple Crash Fix",
        "description": "Prevents reset_activity tuple indices string crash.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_SYNC_GUARD_v2",
        "anchor": "\tcached = mdbl_cache.reset_activity(latest)",
        "action": "append_after",
        "hook": (
            "\tif not isinstance(cached, dict) or not isinstance(latest, dict):\n"
            "\t\ttry: mdbl_cache.clear_all_mdbl_cache_data(refresh=False)\n"
            "\t\texcept: pass\n"
            "\t\treturn 'failed'\n"
        )
    },
    {
        "id": "mdblist_api_merge_collection",
        "name": "MDBList Merge Collection to Watchlist",
        "description": "Injects Trakt Collection items into the Watchlist view.",
        "addon_id": "plugin.video.pov",
        "enabled": False,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_MERGE_COLLECTION_v2",
        "anchor": "\tif not settings.show_unaired_watchlist():",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\tpov_mdblist_patch_logic.merge_collection_to_watchlist(original_list, mediatype)\n"
        )
    },
    {
        "id": "mdblist_api_like_routes",
        "name": "MDBList Like API Routes",
        "description": "Injects missing MDBList like/unlike context menu logic routes.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_LIKE_ROUTES_v2",
        "anchor": "def delete_mdbl_list(params):",
        "action": "prepend_before",
        "hook": (
            "def mdbl_like_a_list(params):\n"
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic; pov_mdblist_patch_logic.like_a_list(params)\n\n"
            "def mdbl_unlike_a_list(params):\n"
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic; pov_mdblist_patch_logic.unlike_a_list(params)\n\n"
        )
    },
    {
        "id": "mdblist_api_account_heal",
        "name": "MDBList Account State Heal",
        "description": "Repairs broken MDBList OAuth states by recovering missing usernames.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/indexers/mdblist_api.py",
        "marker": "# WIZARD_POV_MDBL_ACCOUNT_HEAL_v2",
        "anchor": "\tif not get_setting('mdblist_user', ''): return 'no account'",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\tpov_mdblist_patch_logic.heal_mdblist_account_if_needed()\n"
        )
    },
    {
        "id": "mdblist_menu_manager_watchlist",
        "name": "MDBList Manager Watchlist Only",
        "description": "Hides collection to prevent crashes and stabilize Hebrew IDs.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/mdblist.py",
        "marker": "# WIZARD_POV_MDBL_WATCHLIST_ONLY_v2",
        "anchor": "\t\tchoices = [(i.lower(), i, '', self.icon) for i in (watchl_str, coll_str)]",
        "action": "append_after",
        "hook": "\t\tchoices = [('watchlist', watchl_str, '', self.icon)]\n"
    },
    {
        "id": "mdblist_menu_pre_search",
        "name": "MDBList Search History & Flow",
        "description": "Adds intermediate search screens and fixes blank cancellation flow.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/mdblist.py",
        "marker": "# WIZARD_POV_MDBL_PRE_SEARCH_v2",
        "anchor": "\treturn SearchMdblLists(params).build()",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\t_ai_params = pov_mdblist_patch_logic.pre_search_check(params)\n"
            "\tif _ai_params is None: return\n"
            "\tparams.update(_ai_params)\n"
        )
    },
    {
        "id": "mdblist_menu_like_append",
        "name": "MDBList Like Menu Option",
        "description": "Appends Like/Unlike to MDBList context menus natively.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/mdblist.py",
        "marker": "# WIZARD_POV_MDBL_MENU_LIKE_v2",
        "anchor": "\t\t\t\tcm_append((add2menu_str, 'RunPlugin(%s)' % build_url({'mode': 'menu_editor.add_external', 'name': name, 'iconImage': 'mdblist.png'})))",
        "action": "prepend_before",
        "hook": (
            "\t\t\t\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\t\t\t\tpov_mdblist_patch_logic.append_like_menu(cm_append, list_type, list_id)\n"
        )
    },
    {
        "id": "pov_mdblist_sort_default",
        "name": "MDBList Watchlist/Collection Sort Default",
        "description": "Uses newest-added ordering for watchlists and collections; preserves release-date sorting.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/modules/settings.py",
        "marker": "# WIZARD_POV_MDBL_SORT_DEFAULT_v2",
        "anchor": "def metadata_user_info():",
        "action": "prepend_before",
        "hook": (
            "_orig_lists_sort_order = lists_sort_order\n"
            "def lists_sort_order(setting, mediatype=None):\n"
            "\timport sys, xbmcvfs; p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'); sys.path.append(p) if p not in sys.path else None; import pov_mdblist_patch_logic;\n"
            "\treturn pov_mdblist_patch_logic.lists_sort_order_override(_orig_lists_sort_order, setting, mediatype)\n\n"
        )
    },
    {
        "id": "pov_cache_schema_repair",
        "name": "POV Cache Schema DB Patcher",
        "description": "Rebuilds transposed SQLite cache columns dynamically and migrates legacy databases.",
        "addon_id": "plugin.video.pov",
        "enabled": False,
        "target_file": "resources/lib/modules/cache.py",
        "marker": "# WIZARD_POV_CACHE_SCHEMA_v2",
        "anchor": "\tif not kodi_utils.path_exists(databases_path): kodi_utils.make_directory(databases_path)",
        "action": "prepend_before",
        "hook": (
            "\timport sys, xbmcvfs\n"
            "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "\tsys.path.append(p) if p not in sys.path else None\n"
            "\timport pov_cache_schema\n"
            "\tpov_cache_schema.run()\n"
        )
    },
    {
        "id": "pov_widget_budget_movies",
        "name": "POV Widget Rendering Budget (Movies)",
        "description": "Limits the scope of background metadata tasks for movies when rendering on the home screen to optimize speeds.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/movies.py",
        "marker": "# WIZARD_POV_WIDGET_BUDGET_MOVIES_v2",
        "anchor": "kodi_utils.add_items(__handle__, worker())",
        # POV 6.12.04 (Dec 2026) names it `handle`, not `__handle__` (a viewer's fresh install stopped on it)
        "alternatives": [{"anchor": "kodi_utils.add_items(handle, worker())"}],
        "action": "prepend_before",
        "hook": (
            "\t\t\timport sys, xbmcvfs;\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\t\timport pov_widget_budget;\n"
            "\t\t\tworker = pov_widget_budget.wrap_worker(self, worker)"
        )
    },
    {
        "id": "pov_widget_budget_tvshows",
        "name": "POV Widget Rendering Budget (TV Shows)",
        "description": "Limits the scope of background metadata tasks for TV Shows when rendering on the home screen to optimize speeds.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/tvshows.py",
        "marker": "# WIZARD_POV_WIDGET_BUDGET_TVSHOWS_v2",
        "anchor": "kodi_utils.add_items(__handle__, self.worker())",
        # POV 6.12.04 (Dec 2026) names it `handle`, not `__handle__` (a viewer's fresh install stopped on it)
        "alternatives": [{"anchor": "kodi_utils.add_items(handle, self.worker())"},
                         # POV 6.12.06 (Dec 2026): run() calls a local `worker` (build_tvshow_results)
                         {"anchor": "kodi_utils.add_items(handle, worker())", "hook": (
                             "\t\t\timport sys, xbmcvfs;\n"
                             "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
                             "\t\t\tsys.path.append(p) if p not in sys.path else None;\n"
                             "\t\t\timport pov_widget_budget;\n"
                             "\t\t\tworker = pov_widget_budget.wrap_worker(self, worker)")}],
        "action": "prepend_before",
        "hook": (
            "\t\t\timport sys, xbmcvfs;\n"
            "\t\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\t\timport pov_widget_budget;\n"
            "\t\t\tself.worker = pov_widget_budget.wrap_worker(self, self.worker)"
        )
    },
    {
        "id": "pov_next_episode_widget_budget",
        "name": "POV Next Episode Widget Budget",
        "description": "Bounds metadata for recent-history previews while keeping full directories and other sorting modes native.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/menus/episodes.py",
        "marker": "# WIZARD_POV_NEXT_EPISODE_BUDGET_v1",
        "anchor": "if self.list: kodi_utils.add_items(__handle__, self.worker())",
        # POV 6.12.04 (Dec 2026) names it `handle`, not `__handle__` (a viewer's fresh install stopped on it)
        "alternatives": [{"anchor": "if self.list: kodi_utils.add_items(handle, self.worker())"},
                         # POV 6.12.06 (Dec 2026): run() calls a local `worker` (build_episode_results)
                         {"anchor": "if self.list: kodi_utils.add_items(handle, worker())", "hook": (
                             "\t\timport sys, xbmcvfs;\n"
                             "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
                             "\t\tsys.path.append(p) if p not in sys.path else None;\n"
                             "\t\timport pov_widget_budget;\n"
                             "\t\tworker = pov_widget_budget.wrap_next_episode_worker(self, worker)")}],
        "action": "prepend_before",
        "hook": (
            "\t\timport sys, xbmcvfs;\n"
            "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\timport pov_widget_budget;\n"
            "\t\tself.worker = pov_widget_budget.wrap_next_episode_worker(self, self.worker)"
        )
    },
    {
        "id": "pov_bookmark_refresh_order",
        "name": "Fix Bookmark UI Refresh Race Condition",
        "description": "Reorders playback stopping behavior so network syncs complete before the UI refreshes, preventing empty directories.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/watched_cache.py",
        "anchor_repeats": "first",
        "marker": "# WIZARD_POV_BOOKMARK_REFRESH_LAST_v2",
        "anchor": "if refresh == 'true': kodi_utils.widget_refresh() if kodi_utils.external_browse() else kodi_utils.container_refresh()",
        "action": "prepend_before",
        "hook": (
            "\t\timport sys, xbmcvfs;\n"
            "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "\t\tsys.path.append(p) if p not in sys.path else None;\n"
            "\t\timport bookmark_refresh_order;\n"
            "\t\tbookmark_refresh_order.run(locals(), globals());\n"
            "\t\treturn\n"
        )
    },
    {
        "id": "pov_watched_lazy_mock_v2",
        "name": "Lazy Import Watch Cache (Mock Setup)",
        "description": "Intercepts and mocks heavy API module loads in memory before they are parsed.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/watched_cache.py",
        "marker": "# WIZARD_POV_WATCHED_LAZY_MOCK_v2",
        "anchor": "from caches.mdbl_cache import clear_mdbl_collection_watchlist_data",
        "action": "prepend_before",
        "hook": (
            "import sys, xbmcvfs;\n"
            "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/');\n"
            "sys.path.append(p) if p not in sys.path else None;\n"
            "import pov_watched_lazy_imports;\n"
            "pov_watched_lazy_imports.mock_modules();\n"
        )
    },
    {
        "id": "pov_watched_lazy_proxy_v2",
        "name": "Lazy Import Watch Cache (Proxy Shadows)",
        "description": "Shadows dummy globals with functional proxies and restores native import behaviors.",
        "addon_id": "plugin.video.pov",
        "enabled": True,
        "target_file": "resources/lib/caches/watched_cache.py",
        "marker": "# WIZARD_POV_WATCHED_LAZY_PROXY_v2",
        "anchor": "from indexers.trakt_api import trakt_watched_unwatched, trakt_progress, trakt_get_hidden_items, trakt_official_status",
        "alternatives": [{"anchor": "from indexers.trakt_api import trakt_get_hidden_items, trakt_official_status, trakt_progress, trakt_watched_unwatched"}],
        "action": "append_after",
        "hook": (
            "import pov_watched_lazy_imports;\n"
            "pov_watched_lazy_imports.apply_proxies(globals());\n"
        )
    }
]

# The next-episode worker fixes playcount at zero and reads resume points from
# bookmarks; it never consumes the constructor's complete TV history mapping.
PATCH_CONFIG.extend([
    {
        'id': 'pov_next_episode_constructor',
        'name': 'Scope the unused next-episode constructor history read',
        'addon_id': 'plugin.video.pov', 'enabled': True,
        'target_file': 'resources/lib/menus/episodes.py',
        'marker': '# WIZARD_POV_NEXT_CONSTRUCTOR_v1',
        'anchor': 'class Menu(Episodes):',
        'action': 'append_after',
        'hook': ('# Keep the inherited constructor unchanged outside this scoped read.\n'
                 '\tdef __init__(self, params):\n'
                 '\t\timport sys, xbmcvfs\n'
                 "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                 '\t\tif p not in sys.path: sys.path.append(p)\n'
                 '\t\timport pov_watch_history\n'
                 '\t\tpov_watch_history.next_constructor(self, super().__init__, params, ws.get_watched_info_tv)\n\n')
    },
    {
        'id': 'pov_indexed_next_history',
        'name': 'Seek the last watched episode through the existing native index',
        'addon_id': 'plugin.video.pov', 'enabled': True,
        'target_file': 'resources/lib/caches/watched_cache.py',
        'marker': '# WIZARD_POV_INDEXED_NEXT_HISTORY_v2',
        # v2: POV's get_last_episodes ("Recently Watched Episodes", already in 6.12.03) sits above get_next_episodes
        # and opens with the same two lines, and v1 landed there. The anchor now reaches the next-episode ORDER BY.
        'anchor': ('\tcommand = """\n\t\tSELECT media_id, title, last_played, season, episode\n\t\tFROM (\n'
                   '\t\t\tSELECT *, ROW_NUMBER() OVER (\n\t\t\t\tPARTITION BY media_id ORDER BY season DESC, episode DESC'),
        'action': 'prepend_before',
        'hook': ('\timport sys, xbmcvfs\n'
                 "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                 '\tif p not in sys.path: sys.path.append(p)\n'
                 '\timport pov_next_history\n'
                 '\treturn pov_next_history.next_episodes(globals(), watched_indicators)\n')
    }
])

# Provider IDs cannot be derived from labels after interface localization.
for _provider, _file in (('tmdb', 'menus/tmdb.py'), ('trakt', 'menus/trakt.py')):
    PATCH_CONFIG.append({
        'id': 'pov_' + _provider + '_stable_list_actions',
        'name': 'Stable provider action IDs: ' + _provider,
        'addon_id': 'plugin.video.pov', 'enabled': True,
        'target_file': 'resources/lib/' + _file,
        'marker': '# WIZARD_POV_' + _provider.upper() + '_LIST_ACTIONS_v1',
        'anchor': ("\t\treturn [(i.lower(), i, '', self.icon) for i in (watchl_str, fav_str)]" if _provider == 'tmdb'
                   else "\t\tchoices = [(i.lower(), i, '', self.icon) for i in (watchl_str, fav_str, coll_str)]"),
        'action': 'prepend_before',
        'hook': ("\timport sys, xbmcvfs\n"
                 "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                 "\tsys.path.append(p) if p not in sys.path else None\n"
                 "\timport pov_list_actions\n"
                 "\treturn pov_list_actions.default_choices(self, globals(), '%s')\n" % _provider),
    })
PATCH_CONFIG.extend([
    {'id': 'pov_cache_encoding_compat', 'name': 'Read legacy and JSON caches', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/__init__.py', 'marker': '# WIZARD_POV_CACHE_ENCODING_v1',
     'anchor': '\t\treturn json.loads(data_str) if data_str else None', 'action': 'prepend_before',
     'hook': ("import sys, xbmcvfs\n"
              "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "sys.path.append(p) if p not in sys.path else None\n"
              "from pov_cache_read import loads\nreturn loads(data_str)\n")},
    {'id': 'pov_safe_invoker_check', 'name': 'Safe interpreter reconciliation', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py', 'marker': '# WIZARD_POV_SAFE_INVOKER_CHECK_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': "\tlogger('POV', 'ReuseLanguageInvokerCheck Service Starting')", 'action': 'prepend_before',
     'hook': ("\timport sys, xbmcvfs\n"
              "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\tsys.path.append(p) if p not in sys.path else None\n"
              "\timport pov_invoker_safe\n\treturn pov_invoker_safe.check()\n")},
    {'id': 'pov_safe_invoker_toggle', 'name': 'Defer interpreter toggle until restart', 'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/modules/kodi_utils.py', 'marker': '# WIZARD_POV_SAFE_INVOKER_TOGGLE_v1',
     'anchor': "\tok_dialog(text=32981)",
     'action': 'prepend_before',
     'hook': ("\timport sys, xbmcvfs\n"
              "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\tsys.path.append(p) if p not in sys.path else None\n"
              "\timport pov_invoker_safe\n\treturn pov_invoker_safe.manual_toggle_applied(new_value)\n")},
])

# Keep explicit continuation exclusions independent of the watched provider.
# Read-only cloud snapshots are account/profile scoped; failed reads cannot
# restore hidden shows. No history is changed to simulate removing a title.
_continue_import = ("import sys, xbmcvfs\n"
                    "p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                    "sys.path.append(p) if p not in sys.path else None\n"
                    "import pov_continue_watching\n")
# POV's two syncs: one at a time, the service's answer whole or not at all, and the history written in one piece.
_watch_sync = ("# Preserve the native function body below.\n"
               "\ttry:\n\t\timport sys, xbmcvfs\n"
               "\t\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
               "\t\tsys.path.append(p) if p not in sys.path else None\n"
               "\t\timport pov_watch_sync\n"
               "\t\t_povil_synced = pov_watch_sync.enter('%s', globals(), force_update, init_callback)\n"
               "\texcept Exception: _povil_synced = None\n"
               "\tif _povil_synced is not None: return _povil_synced\n")
for _provider, _function, _file in (('mdblist', 'mdbl_sync_activities', 'mdblist_api'),
                                    ('trakt', 'trakt_sync_activities', 'trakt_api')):
    PATCH_CONFIG.append(
        {'id': 'pov_watch_sync_' + _provider, 'name': 'Take what was watched elsewhere whole or not at all (%s)' % _provider,
         'addon_id': 'plugin.video.pov', 'enabled': True,
         'target_file': 'resources/lib/indexers/%s.py' % _file,
         'marker': '# WIZARD_POV_WATCH_SYNC_%s_v1' % _provider.upper(),
         'anchor': 'def %s(force_update=False, init_callback=None):' % _function, 'action': 'append_after',
         'hook': _watch_sync % _provider})
PATCH_CONFIG.extend([
    {'id': 'pov_persistent_continue_exclusions', 'name': 'Honor local removals with every watched provider',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/watched_cache.py',
     'marker': '# WIZARD_POV_CONTINUE_EXCLUSIONS_v1',
     'anchor': 'def get_dropped_info_tv(watched_indicators):', 'action': 'append_after',
     'hook': _continue_import + 'return pov_continue_watching.dropped_info(globals(), watched_indicators)\n'},
    {'id': 'pov_continuation_service_prefetch', 'name': 'Prepare exclusion snapshots before opening continuation',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py',
     'marker': '# WIZARD_POV_CONTINUE_PREFETCH_v3',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': '\t\tfor i in threads: i.start()', 'action': 'prepend_before',
     # (Its own import: the hook took POV's Thread, 6.12.16 has none any more, and with the error went POV's whole service --
     # no sync with Trakt or MDBList, no setting heard. Nothing of ours may end it.)
     'hook': ("try:\n\timport sys, threading, xbmcvfs\n"
              "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\tsys.path.append(p) if p not in sys.path else None\n"
              "\timport pov_watch_sync\n"
              "\tthreads = (*threads, pov_watch_sync.keeper(self))\n"
              "except Exception as exc: logger('POV IL', 'continue watching is not prepared ahead: %r' % exc)\n")},
    # What was watched on another device is asked for at once (pov_watch_sync): POV's own first question came after its
    # service's first steps, 5 to 40 seconds on viewers' devices, and the next one half an hour later.
    {'id': 'pov_watch_keeper', 'name': 'Ask what was watched elsewhere as soon as the service starts',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/entry.py',
     'marker': '# WIZARD_POV_WATCH_KEEPER_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': "\t\tlogger('POV', 'Settings Monitor Service Starting (%s)' % ver)", 'action': 'append_after',
     'hook': ("try:\n\timport sys, xbmcvfs\n"
              "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\tsys.path.append(p) if p not in sys.path else None\n"
              "\timport pov_watch_sync\n"
              "\tpov_watch_sync.keeper(self).start()\n"
              "except Exception as exc: logger('POV IL', 'what was watched elsewhere waits for the next round: %r' % exc)\n")},
    # The service's waiting loop never asks whether Kodi closes, and Kodi stood for ever (patches/pov_closing.py; Wizard 0.5.124).
    {'id': 'pov_sync_closing', 'name': "POV's sync service ends when Kodi closes",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/entry.py',
     'marker': '# WIZARD_POV_SYNC_CLOSING_v1',
     'target_alternatives': ['resources/lib/modules/entry.py'],
     'anchor': "\tplayer = kodi_utils.xbmc_player()", 'action': 'append_after',
     'hook': ("try:\n\timport sys, xbmcvfs\n"
              "\tp = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
              "\tsys.path.append(p) if p not in sys.path else None\n"
              "\timport pov_closing\n"
              "\tplayer = pov_closing.Player(player, monitor)\n"
              "except Exception as exc: logger('POV IL', 'the sync service may hold a closing Kodi up: %r' % exc)\n")},
    {'id': 'pov_continuation_extra_sources', 'name': 'Apply exclusions to bookmarks and optional watchlists',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/episodes.py',
     'marker': '# WIZARD_POV_CONTINUE_SOURCES_v1',
     'anchor': '\t\tif callable(func): func(params_get)', 'action': 'append_after',
     'hook': _continue_import + 'pov_continue_watching.filter_episode_sources(self)\n'},
    {'id': 'pov_episode_focused_info', 'name': 'Keep episode title and synopsis available on focused previews',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/episodes.py',
     'marker': '# WIZARD_POV_EPISODE_FOCUSED_INFO_v1',
     'anchor': '\t\t\tself.append((url_params, listitem, False))', 'action': 'prepend_before',
     'hook': (_continue_import + 'import pov_episode_info\n'
              'pov_episode_info.complete(listitem, meta, item, ep_name)\n')},
    {'id': 'pov_continuation_episode_actions', 'name': 'Restore season marking and explicit continuation removal',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/episodes.py',
     'marker': '# WIZARD_POV_CONTINUE_ACTIONS_v2',
     'anchor': '\t\t\tcm.sort(key=lambda k: k[0])', 'action': 'prepend_before',
     'hook': _continue_import + 'pov_continue_watching.append_episode_actions(locals(), build_url, run_plugin)\n'},
    {'id': 'pov_continuation_show_actions', 'name': 'Keep continuation removal available on show cards',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/tvshows.py',
     'marker': '# WIZARD_POV_CONTINUE_SHOW_ACTIONS_v1',
     'anchor': '\t\t\tcm.sort(key=lambda k: k[0])', 'action': 'prepend_before',
     'hook': _continue_import + 'pov_continue_watching.append_show_actions(locals(), build_url, run_plugin)\n'},
    {'id': 'pov_continuation_show_progress', 'name': 'Include resume-only series and local favorites before pagination',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/watched_cache.py',
     'marker': '# WIZARD_POV_CONTINUE_SHOW_PROGRESS_v1',
     'anchor': "\telse: original_list = sorted(data, key=itemgetter('last_played'), reverse=True)", 'action': 'append_after',
     'hook': (_continue_import +
              "try:\n"
              "\tmerged = pov_continue_watching.complete_show_list(original_list, watched_info, dropped_info, watched_indicators, get_bookmarks)\n"
              "\tif merged is not original_list:\n"
              "\t\tif settings.lists_sort_order('progress') == 0:\n"
              "\t\t\toriginal_list = sort_for_article(merged, 'title', settings.ignore_articles())\n"
              "\t\telse: original_list = sorted(merged, key=itemgetter('last_played'), reverse=True)\n"
              "except Exception:\n"
              "\tpass  # Keep native history on older providers.\n")},
    {'id': 'pov_continuation_show_sources', 'name': 'Apply explicit exclusions to in-progress show directories',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/menus/tvshows.py',
     'marker': '# WIZARD_POV_CONTINUE_SHOW_SOURCES_v1',
     'anchor': '\t\t\tkodi_utils.add_items(__handle__, self.worker())', 'action': 'prepend_before',
     # (POV 6.12.04: `handle`)
     'alternatives': [{'anchor': '\t\t\tkodi_utils.add_items(handle, self.worker())'},
                      {'anchor': '\t\t\tkodi_utils.add_items(handle, worker())'}],  # POV 6.12.06
     'hook': _continue_import + 'pov_continue_watching.filter_show_sources(self)\n'},
    {'id': 'pov_continuation_season_picker', 'name': 'Choose a season from a show card before native marking',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/watched_cache.py',
     'marker': '# WIZARD_POV_CONTINUE_SEASON_PICKER_v1',
     'anchor': 'def mark_as_watched_unwatched_season(params):', 'action': 'append_after',
     # (POV 6.12.04 renamed it mark_season: same params)
     'alternatives': [{'anchor': 'def mark_season(params):'}],
     'hook': '# Keep native season marking below.\n' + ''.join('\t' + line + '\n' for line in
         (_continue_import + "if params.get('season') == 'choose':\n\treturn pov_continue_watching.choose_season(params, globals())\n").splitlines())},
    {'id': 'pov_continuation_local_toggle', 'name': 'Persist local continuation removal and refresh widgets',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/modules/dialogs.py',
     'marker': '# WIZARD_POV_CONTINUE_LOCAL_TOGGLE_v1',
     'anchor': 'def dropped_choice(params):', 'action': 'append_after',
     'hook': _continue_import + 'return pov_continue_watching.dropped_choice(params, globals())\n'},
    {'id': 'pov_debrid_cache_upsert', 'name': 'Update repeated debrid cache hashes without uniqueness errors',
     'addon_id': 'plugin.video.pov', 'enabled': True,
     'target_file': 'resources/lib/caches/debrid_cache.py',
     'marker': '# WIZARD_POV_DEBRID_CACHE_UPSERT_v1',
     'anchor': "SET_MANY = 'INSERT INTO debrid_data VALUES (?, ?, ?, ?)'", 'action': 'append_after',
     'hook': "SET_MANY = 'INSERT OR REPLACE INTO debrid_data VALUES (?, ?, ?, ?)'\n"},
])
for _provider, _prefix in (('trakt', 'trakt'), ('mdblist', 'mdbl')):
    PATCH_CONFIG.extend([
        {'id': 'pov_%s_continue_snapshot_invalidation' % _prefix,
         'name': 'Invalidate the continuation snapshot with native dropped activity',
         'addon_id': 'plugin.video.pov', 'enabled': True,
         'target_file': 'resources/lib/caches/%s_cache.py' % _prefix,
         'marker': '# WIZARD_POV_%s_CONTINUE_INVALIDATE_v1' % _prefix.upper(),
         'anchor': 'def clear_%s_hidden_data(list_type):' % _prefix, 'action': 'append_after',
         'hook': _continue_import + "if list_type == 'dropped': pov_continue_watching.invalidate('%s')\n" % _provider},
        {'id': 'pov_%s_verified_continue_toggle' % _prefix,
         'name': 'Verify cloud dropped writes and preserve immediate local exclusions',
         'addon_id': 'plugin.video.pov', 'enabled': True,
         'target_file': 'resources/lib/indexers/%s_api.py' % _provider,
         'marker': '# WIZARD_POV_%s_CONTINUE_TOGGLE_v2' % _prefix.upper(),
         'anchor': 'def hide_unhide_%s_items(action, mediatype, media_id, list_type):' % _prefix,
         'action': 'append_after',
         'hook': _continue_import + ("if mediatype in ('show', 'shows', 'tvshow') and list_type == 'dropped':\n"
                                    "\treturn pov_continue_watching.remote_toggle(globals(), '%s', action, mediatype, media_id, list_type)\n" % _provider)},
    ])

# A failed write to POV's results cache must not empty the results: see
# patches/pov_cache_guard.py. Module scope, so it is wrapped: a Wizard that is
# gone must never stop sources.py from importing.
PATCH_CONFIG.append({
    "id": "pov_results_cache_guard",
    "name": "Results survive a failed results-cache write",
    "description": "Wraps ExternalProvidersCache.set so a malformed or full providerscache.db costs only the cache, not every provider's results.",
    "addon_id": "plugin.video.pov",
    "enabled": True,
    "target_file": "resources/lib/modules/sources.py",
    "marker": "# WIZARD_POV_RESULTS_CACHE_GUARD_v1",
    "anchor": "from caches.providers_cache import ExternalProvidersCache",
    "action": "append_after",
    "hook": (
        "try:\n"
        "\timport sys, xbmcvfs\n"
        "\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
        "\tsys.path.append(_p) if _p not in sys.path else None\n"
        "\timport pov_cache_guard\n"
        "\tpov_cache_guard.guard(ExternalProvidersCache)\n"
        "except Exception:\n"
        "\tpass\n"
    )
})

# POV's 3-day clean-up deletes every non-POV file in its data folder,
# including the build's shortcut receipt: see patches/pov_keep_files.py.
PATCH_CONFIG.append({
    "id": "pov_keep_build_files",
    "name": "POV clean-up keeps the build's files",
    "description": "remove_old_databases keeps the build's povil* files and menu backup in POV's data folder.",
    "addon_id": "plugin.video.pov",
    "enabled": True,
    "target_file": "resources/lib/modules/cache.py",
    "marker": "# WIZARD_POV_KEEP_BUILD_FILES_v1",
    "anchor": "\tcurrent_dbs = kodi_utils.current_dbs()",
    "action": "append_after",
    "hook": (
        "try:\n"
        "\timport sys, xbmcvfs\n"
        "\t_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
        "\tsys.path.append(_p) if _p not in sys.path else None\n"
        "\timport pov_keep_files\n"
        "\tcurrent_dbs = pov_keep_files.keep(current_dbs)\n"
        "except Exception:\n"
        "\tpass\n"
    )
})

# Account Manager's sign-in window has no QR on a device without PIL: see
# patches/acctmgr_qr.py. Both ways its generate_qr gives up get a QR drawn
# by the Wizard instead (qrcode missing; qrcode present but no image).
# Optional: Account Manager updates itself, so a missing file or a moved
# anchor skips these patches and never counts as a failed install.
PATCH_CONFIG.extend([
    {
        "id": "acctmgr_qr_without_qrcode",
        "name": "Account Manager QR without qrcode",
        "description": "generate_qr draws the sign-in QR with the Wizard when the qrcode module is missing.",
        "addon_id": "script.module.acctmgr",
        "enabled": True,
        "optional": True,
        "target_file": "lib/acctmgr/modules/auth/base_auth.py",
        "marker": "# WIZARD_ACCTMGR_QR_NO_MODULE_v1",
        "anchor": "            log_utils.error('qrcode library not available - showing code/URL without QR')",
        "action": "prepend_before",
        "hook": (
            "try:\n"
            "    import sys as _povil_sys, xbmcvfs as _povil_vfs\n"
            "    _povil_p = _povil_vfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "    _povil_sys.path.append(_povil_p) if _povil_p not in _povil_sys.path else None\n"
            "    import acctmgr_qr\n"
            "    _povil_qr = acctmgr_qr.make(data, control.translatePath(QR_TEMP_DIR), QR_DIR_PREFIX, QR_FILE_NAME)\n"
            "except Exception:\n"
            "    _povil_qr = None\n"
            "if _povil_qr:\n"
            "    return _povil_qr\n"
        )
    },
    {
        "id": "acctmgr_qr_without_pil",
        "name": "Account Manager QR without PIL",
        "description": "generate_qr draws the sign-in QR with the Wizard when qrcode cannot make the image.",
        "addon_id": "script.module.acctmgr",
        "enabled": True,
        "optional": True,
        "target_file": "lib/acctmgr/modules/auth/base_auth.py",
        "marker": "# WIZARD_ACCTMGR_QR_NO_IMAGE_v1",
        "anchor": "            self._cleanup_qr_files(path)",
        "action": "append_after",
        "hook": (
            "try:\n"
            "    import sys as _povil_sys, xbmcvfs as _povil_vfs\n"
            "    _povil_p = _povil_vfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "    _povil_sys.path.append(_povil_p) if _povil_p not in _povil_sys.path else None\n"
            "    import acctmgr_qr\n"
            "    _povil_qr = acctmgr_qr.make(data, control.translatePath(QR_TEMP_DIR), QR_DIR_PREFIX, QR_FILE_NAME)\n"
            "except Exception:\n"
            "    _povil_qr = None\n"
            "if _povil_qr:\n"
            "    return _povil_qr\n"
        )
    }
])

# Account Manager's TorBox window shows TorBox's 50-character sign-in link,
# cut short to fit ("https://torbox.app/oauth/device?app..."), so a user who
# does not scan cannot read it (field report, 28 Oct 2026). TorBox's own answer
# also carries a short link for typing (friendly_verification_url,
# https://tor.box/link) and one with the code inside for the QR
# (verification_url_complete): the window shows the first, the QR the second.
PATCH_CONFIG.extend([
    {
        "id": "acctmgr_torbox_links",
        "name": "TorBox sign-in links for Account Manager",
        "description": "Keeps TorBox's short link and its code-filled link for the sign-in window.",
        "addon_id": "script.module.acctmgr",
        "enabled": True,
        "optional": True,
        "target_file": "lib/acctmgr/modules/auth/torbox.py",
        "marker": "# WIZARD_ACCTMGR_TORBOX_LINKS_v1",
        "anchor": "\t\t\turl = data.get('verification_url') or data.get('friendly_verification_url')",
        "action": "append_after",
        "hook": (
            "self._povil_links = (data.get('friendly_verification_url') or '', data.get('verification_url_complete') or '')\n"
        )
    },
    {
        "id": "acctmgr_short_link",
        "name": "Account Manager sign-in window shows the short link",
        "description": "The sign-in window shows a short link to type and puts the code-filled link in the QR.",
        "addon_id": "script.module.acctmgr",
        "enabled": True,
        "optional": True,
        "target_file": "lib/acctmgr/modules/auth/base_auth.py",
        "marker": "# WIZARD_ACCTMGR_SHORT_LINK_v1",
        "anchor": "            verification_url = str(device_data['verification_url'])",
        "action": "append_after",
        "hook": (
            "_povil_short, _povil_full = getattr(self, '_povil_links', ('', ''))\n"
            "if _povil_full:\n"
            "    device_data['qr_data'] = _povil_full\n"
            "if _povil_short:\n"
            "    verification_url = str(_povil_short)\n"
        )
    }
])

# Function anchors are at column zero; retain the extra body indentation when
# the engine dedents and reindents the hook to that anchor.
for _entry in PATCH_CONFIG:
    if (_entry['id'].startswith(('pov_persistent_continue_', 'pov_continuation_local_',
                                 'pov_trakt_continue_', 'pov_mdbl_continue_',
                                 'pov_trakt_verified_continue_', 'pov_mdbl_verified_continue_'))
            and _entry['anchor'].startswith('def ')):
        _entry['hook'] = '# Preserve the native function body below.\n' + ''.join(
            '\t' + line + '\n' for line in _entry['hook'].splitlines())

# Onyx optional source selection and Home filtering
PATCH_CONFIG.extend([{'id': 'onyx44_pov_fit',
  'name': 'Onyx · pov_fit',
  'addon_id': 'plugin.video.pov',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/sources.py',
  'marker': '# ONYX44_pov_fit_v1',
  'action': 'prepend_before',
  'anchor': 'chosen_item = open_window(',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLearn43)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          '\t\t'
          "_s44=_il44.spec_from_file_location('format_qa44',_vf44.translatePath('special://skin/scripts/engine43.py'))\n"
          '\t\t_f44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_f44)\n'
          "\t\t_f44.hook(results,'recommend','POV')\n"
          'except Exception:pass'},
 {'id': 'onyx44_pov_local',
  'name': 'Onyx · pov_local',
  'addon_id': 'plugin.video.pov',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/sources.py',
  'marker': '# ONYX44_pov_local_v1',
  'action': 'prepend_before',
  'anchor': 'return self.play_file(results, chosen_item)',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLearn43)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          '\t\t'
          "_s44=_il44.spec_from_file_location('format_qa44',_vf44.translatePath('special://skin/scripts/engine43.py'))\n"
          '\t\t_f44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_f44)\n'
          "\t\t_f44.hook(chosen_item,'observe','POV')\n"
          'except Exception:pass'},
 {'id': 'onyx44_pov_label',
  'name': 'Onyx · pov_label',
  'addon_id': 'plugin.video.pov',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/windows/sources.py',
  'marker': '# ONYX44_pov_label_v1',
  'action': 'append_after',
  'anchor': "set_property('tikiskins.name', name)",
  'hook': "if item.get('onyx43_fit'):\n\tset_property('tikiskins.name','[COLOR FFFFD591]מומלץ למכשיר[/COLOR]   '+name)"},
 {'id': 'onyx44_um_fit',
  'name': 'Onyx · um_fit',
  'addon_id': 'plugin.video.umbrella',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/sources.py',
  'marker': '# ONYX44_um_fit_v1',
  'action': 'prepend_before',
  'anchor': 'return self.sourceSelect(title, items, uncached_items, self.meta)',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLearn43)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          '\t\t'
          "_s44=_il44.spec_from_file_location('format_qa44',_vf44.translatePath('special://skin/scripts/engine43.py'))\n"
          '\t\t_f44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_f44)\n'
          "\t\t_f44.hook(items,'recommend','Umbrella')\n"
          'except Exception:pass'},
 {'id': 'onyx44_um_local',
  'name': 'Onyx · um_local',
  'addon_id': 'plugin.video.umbrella',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/sources.py',
  'marker': '# ONYX44_um_local_v1',
  'action': 'append_after',
  'anchor': 'source_index = items.index(chosen_source[0])',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLearn43)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          '\t\t'
          "_s44=_il44.spec_from_file_location('format_qa44',_vf44.translatePath('special://skin/scripts/engine43.py'))\n"
          '\t\t_f44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_f44)\n'
          "\t\t_f44.hook(chosen_source[0],'observe','Umbrella')\n"
          'except Exception:pass'},
 {'id': 'onyx44_um_label',
  'name': 'Onyx · um_label',
  'addon_id': 'plugin.video.umbrella',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/windows/source_results.py',
  'marker': '# ONYX44_um_label_v1',
  'action': 'append_after',
  'anchor': "listitem.setProperty('umbrella.provider', item.get('provider').upper())",
  'hook': "if item.get('onyx43_fit'):\n"
          "\tlistitem.setProperty('umbrella.provider','[COLOR FFFFD591]מומלץ למכשיר[/COLOR]   "
          "'+item.get('provider').upper())"},
 {'id': 'onyx44_pov_home',
  'name': 'Onyx · pov_home',
  'addon_id': 'plugin.video.pov',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/kodi_utils.py',
  'marker': '# ONYX44_pov_home_v1',
  'action': 'prepend_before',
  'anchor': 'xbmcplugin.addDirectoryItems(handle, item_list)',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLens43) + Window.IsActive(home) + "
          "!Skin.HasSetting(POVILChild)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          "\t\t_s44=_il44.spec_from_file_location('home_qa44',_vf44.translatePath('special://skin/scripts/lens43.py'))\n"
          '\t\t_l44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_l44)\n'
          '\t\t_map44=_l44.active()\n'
          '\t\titem_list=_l44.apply(item_list,_map44)\n'
          'except Exception:pass'},
 {'id': 'onyx44_um_home',
  'name': 'Onyx · um_home',
  'addon_id': 'plugin.video.umbrella',
  'enabled': True,
  'optional': True,
  'target_file': 'resources/lib/modules/control.py',
  'marker': '# ONYX44_um_home_v1',
  'action': 'append_after',
  'anchor': 'addItem = xbmcplugin.addDirectoryItem',
  'hook': 'try:\n'
          '\timport xbmc as _xb44\n'
          "\tif _xb44.getCondVisibility('Skin.HasSetting(StudioLens43) + Window.IsActive(home) + "
          "!Skin.HasSetting(POVILChild)') and _xb44.getSkinDir()=='skin.povil.onyx':\n"
          '\t\timport importlib.util as _il44, xbmcvfs as _vf44\n'
          "\t\t_s44=_il44.spec_from_file_location('home_qa44',_vf44.translatePath('special://skin/scripts/lens43.py'))\n"
          '\t\t_l44=_il44.module_from_spec(_s44)\n'
          '\t\t_s44.loader.exec_module(_l44)\n'
          '\t\t_map44=_l44.active()\n'
          '\t\tif _map44:\n'
          '\t\t\tdef addItem(*args, **kw):\n'
          "\t\t\t\tli=kw.get('listitem') if 'listitem' in kw else args[2] if len(args)>2 else None\n"
          '\t\t\t\tif not _l44.keep(li,_map44):return True\n'
          '\t\t\t\treturn xbmcplugin.addDirectoryItem(*args,**kw)\n'
          'except Exception:pass'}])

# Collect evidence during the provider's normal fetch. No polling or extra pages.
PATCH_CONFIG.extend([
    {
        "id": "pov_saved_trakt_begin", "name": "Start personal Trakt count",
        "description": "Discard any earlier pagination data before a fresh personal request.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/trakt_api.py",
        "marker": "# WIZARD_POV_SAVED_TRAKT_BEGIN_v1",
        "anchor": "\t\tlist_data = _get_trakt_paginated_list(url)", "action": "prepend_before",
        "hook": ("\t\ttry:\n"
                 "\t\t\timport sys, xbmcvfs\n"
                 "\t\t\t_sc = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
                 "\t\t\tif _sc not in sys.path: sys.path.append(_sc)\n"
                 "\t\t\timport povil_saved_counts\n"
                 "\t\t\tpovil_saved_counts.start_trakt_list()\n"
                 "\t\texcept Exception: pass\n")
    },
    {
        "id": "pov_saved_trakt_page", "name": "Check Trakt pagination",
        "description": "Observe the first page's declared size without modifying the provider result.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/indexers/trakt_api.py",
        "marker": "# WIZARD_POV_SAVED_TRAKT_PAGE_v1",
        "anchor": "if pagination: return result, int(response.headers.get('X-Pagination-Page-Count', page))",
        "action": "prepend_before",
        "hook": ("\t\tif pagination and path.startswith('/users/me/'):\n"
                 "\t\t\ttry:\n"
                 "\t\t\t\timport povil_saved_counts\n"
                 "\t\t\t\tpovil_saved_counts.trakt_page(path, response.headers, result)\n"
                 "\t\t\texcept Exception: pass\n")
    },
    {
        "id": "pov_saved_trakt_store", "name": "Store verified Trakt total",
        "description": "Tie the verified personal total to the same local cache entry.",
        "addon_id": "plugin.video.pov", "enabled": True,
        "target_file": "resources/lib/caches/trakt_cache.py",
        "marker": "# WIZARD_POV_SAVED_TRAKT_STORE_v1",
        "anchor": "tc.dbcur.execute(TC_BASE_SET, (string, json.dumps(result)))", "action": "append_after",
        "hook": ("\t\tif string.startswith(('trakt_favorites_', 'trakt_collection_', 'trakt_watchlist_')):\n"
                 "\t\t\ttry:\n"
                 "\t\t\t\timport povil_saved_counts\n"
                 "\t\t\t\tpovil_saved_counts.remember_trakt(tc.dbcur, string, result)\n"
                 "\t\t\texcept Exception: pass\n")
    }
])

_POVIL_QUALITY_PATH = ("import sys, xbmcvfs\n"
            "_povil_p = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
            "if _povil_p not in sys.path: sys.path.append(_povil_p)\n")
PATCH_CONFIG.extend([
    # A viewer, 26 Dec 2026: "the limit is 1080p and I get 4K". POV takes the episode's name out of the release's name and
    # reads the quality from what is left. A Hebrew name has only its blanks and numbers left by then: "." took every dot
    # out of the name, ".2" the first digits of 2160p, and the source was called SD. Whole words only, from now on.
    {'id': 'pov_source_name_cut', 'name': "An episode's name is taken out of a release's name as a whole, or not at all",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'lib/pov/modules/source_utils.py', 'marker': '# WIZARD_POV_SOURCE_NAME_CUT_v1',
     'anchor': "name_info = name_info.replace(episode_title, '')", 'action': 'prepend_before',
     'hook': "_povil_t = episode_title.strip('.')\n"
             "if _povil_t: name_info = ('.%s.' % name_info).replace('.%s.' % _povil_t, '.')\n"
             "episode_title = '\\x00'\n"},
    {'id': 'pov_source_quality_before_filter', 'name': "A source's quality is right before the viewer's limit is applied",
     'addon_id': 'plugin.video.pov', 'enabled': True, 'optional': True,
     'target_file': 'resources/lib/modules/sources.py', 'marker': '# WIZARD_POV_SOURCE_QUALITY_FILTER_v1',
     'anchor': "results = [i for i in results if i['quality'] in self.source.quality_filter]", 'action': 'prepend_before',
     'hook': "try:\n" + ''.join('\t%s\n' % l for l in _POVIL_QUALITY_PATH.splitlines()) + "\timport pov_source_quality_v2\n"
             "\tpov_source_quality_v2.before_filter(results)\nexcept Exception:\n\tpass\n"},
])
