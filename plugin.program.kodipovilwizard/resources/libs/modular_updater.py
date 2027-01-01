import os
import xbmc
import xbmcgui
import json

from resources.libs.common.config import CONFIG
from resources.libs import kodi_command, youtube_platform
from resources.libs.common import logging
from resources.libs.common import tools
# Download/extraction and config modules are imported at their call sites.
# Loading them during startup delayed AF3's first modular check even when
# there was no addon ZIP to install.


class ModularUpdater:
    # Onyx is required for fresh installs (it is the skin they open with).
    # A device installed before it became the default gets it through
    # Switch Skin or skin_retirement; OTA never changes a chosen skin.
    ON_DEMAND_SKINS = frozenset(('skin.povil.onyx',))
    # Optional skins are never installed automatically, not even on a fresh
    # install: only Switch Skin installs them.
    OPTIONAL_SKINS = frozenset()

    @staticmethod
    def _pending_addon_receipt(addon_id):
        from resources.libs import addon_install_receipt
        return addon_install_receipt.needs_retry(
            os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID), addon_id)

    def __init__(self, background=False):
        self.background = background
        self.dialog = xbmcgui.Dialog()
        self.progress = xbmcgui.DialogProgressBG() if background else xbmcgui.DialogProgress()
        # MANIFEST_URL is mapped onto CONFIG in config.py -> init_uservars()
        # (and defined in uservar.py). getattr keeps us safe if it is missing.
        self.manifest_url = getattr(CONFIG, 'MANIFEST_URL', 'http://missing_manifest_url')

    def _version_tuple(self, ver):
        """Convert string versions (e.g. '5.12.04', '0.6.20a') into comparable
        numeric tuples.

        NOTE (fix #4): the original split-on-dot logic dropped trailing
        letters, so '0.6.20a' and '0.6.20b' compared equal and a letter-only
        bump (which our build actually uses for script.fentastic.helper) would
        never be detected. We now append the letter as an extra ordinal
        component: '0.6.20' -> (0,6,20), '0.6.20a' -> (0,6,20,1) < (0,6,20,2).
        """
        # A local Onyx preview (2.0.0~alpha25) precedes 2.0.0. Its serial
        # must not be concatenated with the patch component as 2.0.25.
        base, sep, serial = str(ver).partition('~alpha')
        if sep and serial.isdigit() and all(p.isdigit() for p in base.split('.')):
            parts = [int(p) for p in base.split('.')]
            return tuple(parts[:-1] + [parts[-1] - 1, -1, int(serial)])
        parts = []
        for chunk in str(ver).split('.'):
            num = ''.join(ch for ch in chunk if ch.isdigit())
            suffix = ''.join(ch for ch in chunk if ch.isalpha())
            parts.append(int(num) if num else 0)
            if suffix:
                parts.append(ord(suffix[0].lower()) - 96)  # a->1, b->2, ...
        return tuple(parts)

    @staticmethod
    def _on_disk(addon_id):
        """True when the addon's folder + addon.xml physically exist under
        special://home/addons -- i.e. it was extracted, regardless of whether
        Kodi currently considers it enabled."""
        try:
            from resources.libs.patches import povil_place
            return os.path.exists(os.path.join(povil_place.under(CONFIG.ADDONS, addon_id), 'addon.xml'))
        except Exception:
            return False

    @staticmethod
    def _enable_addon(addon_id):
        """Enable an installed addon in the RUNNING Kodi via JSON-RPC.

        Writing enabled=1 straight into Addons??.db (db.addon_database) does NOT
        flip Kodi's in-memory state, so after a raw zip extract an addon can sit
        DISABLED -- System.HasAddon then returns false and heal_missing_addons
        would re-download it on every launch forever (the fishenzon loop). A
        JSON-RPC SetAddonEnabled makes the enable actually stick at runtime."""
        try:
            q = json.dumps({'jsonrpc': '2.0', 'id': 1,
                            'method': 'Addons.SetAddonEnabled',
                            'params': {'addonid': addon_id, 'enabled': True}})
            response = json.loads(xbmc.executeJSONRPC(q))
            return ('error' not in response and response.get('result') in ('OK', True))
        except Exception as e:
            logging.log("[ModularUpdater] enable {0} failed: {1}".format(addon_id, e),
                        level=xbmc.LOGWARNING)
            return False

    @staticmethod
    def _runtime_addon_enabled(addon_id):
        """Fail closed if Kodi cannot prove the old service is stopped."""
        try:
            request = json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddonDetails',
                'params': {'addonid': addon_id, 'properties': ['enabled']}})
            response = json.loads(xbmc.executeJSONRPC(request))
            addon = response['result']['addon']
            if addon.get('addonid') != addon_id:
                return True
            enabled = addon.get('enabled')
            return enabled if isinstance(enabled, bool) else True
        except Exception:
            return True

    def get_local_version(self, addon_id):
        """Read the local addon.xml to find the currently installed version.

        Returns None when the addon is NOT installed on this device.
        """
        from resources.libs.patches import povil_place
        addon_xml = os.path.join(povil_place.under(CONFIG.ADDONS, addon_id), 'addon.xml')
        if not os.path.exists(addon_xml):
            return None
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(addon_xml)
            return tree.getroot().get('version')
        except Exception as e:
            logging.log("[ModularUpdater] Failed to parse local {0} XML: {1}".format(addon_id, e), level=xbmc.LOGERROR)
            return None

    def _load_manifest(self):
        """Fetch the small manifest once with an explicit network timeout."""
        try:
            logging.log('[ModularUpdater] loading manifest HTTP client', level=xbmc.LOGINFO)
            from urllib.request import Request, ProxyHandler, build_opener
            logging.log('[ModularUpdater] HTTP client ready', level=xbmc.LOGINFO)
            request = Request(self.manifest_url,
                              headers={'User-Agent': CONFIG.USER_AGENT})
            # The process-wide opener may spend unbounded time discovering a
            # Windows proxy/PAC before socket timeout starts. Direct access
            # keeps the boot check bounded on devices without a proxy.
            opener = build_opener(ProxyHandler({}))
            logging.log('[ModularUpdater] requesting manifest', level=xbmc.LOGINFO)
            with opener.open(request, timeout=8) as response:
                payload = response.read(2 * 1024 * 1024 + 1)
            logging.log('[ModularUpdater] manifest downloaded', level=xbmc.LOGINFO)
            if len(payload) > 2 * 1024 * 1024:
                raise ValueError('manifest exceeds 2 MiB')
            manifest = json.loads(payload)
            if not isinstance(manifest, dict) or not isinstance(
                    manifest.get('addons'), dict):
                raise ValueError('manifest has no addons object')
            # Only the known opt-in IDs are eligible. Ignore a malformed
            # optional section so it cannot break required build updates.
            optional = manifest.get('optional_skins')
            if isinstance(optional, dict):
                for ident in self.OPTIONAL_SKINS:
                    mod = optional.get(ident)
                    if (isinstance(mod, dict) and mod.get('id') == ident
                            and mod.get('type') == 'skin' and mod.get('version')
                            and mod.get('zip') and mod.get('sha256') and mod.get('size')):
                        manifest['addons'][ident] = mod
            return manifest
        except Exception as exc:
            logging.log('[ModularUpdater] manifest fetch failed: {0}'.format(exc),
                        level=xbmc.LOGERROR)
            return None

    def run_update_check(self):
        """Fetch manifest, diff versions, and execute necessary updates."""
        logging.log("[ModularUpdater] Starting modular update check...", level=xbmc.LOGINFO)
        # The POV version gate may replace a newer, unverified POV only when
        # this very run (a fresh installation) is what put POV on disk.
        try:
            self._pov_was_installed = self._on_disk('plugin.video.pov')
            self._umbrella_was_installed = self._on_disk('plugin.video.umbrella')
        except Exception:
            self._pov_was_installed = self._umbrella_was_installed = True

        # A previously prepared clean POV tree can be completed offline. The
        # legacy subtitle service has had a full intervening Kodi process to
        # observe its POV-writers-off setting before this code moves the host.
        if (not getattr(self, 'fresh', False) and
                getattr(globals().get('CONFIG'), 'ADDONS', None) and
                getattr(CONFIG, 'USERDATA', None)):
            try:
                from resources.libs import pov_host_handoff
                pov_host = os.path.join(CONFIG.ADDONS, 'plugin.video.pov')
                if pov_host_handoff.complete(pov_host, CONFIG.USERDATA):
                    logging.log('[ModularUpdater] Clean POV host activated and '
                                'validated; previous code retained for rollback.',
                                level=xbmc.LOGINFO)
            except Exception as exc:
                logging.log('[ModularUpdater] Clean POV handoff deferred or '
                            'rolled back: {0}'.format(exc), level=xbmc.LOGERROR)

        # A power loss in the few milliseconds between directory renames may
        # leave the old service in the private backup location. Restore it
        # before reading versions, including when the manifest is offline.
        if (getattr(globals().get('CONFIG'), 'ADDON_DATA', None) and
                getattr(CONFIG, 'ADDONS', None)):
            try:
                from resources.libs import staged_addon_install
                service_zip = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID,
                                           'ota-packages',
                                           'service.subtitles.kodipovilai_update.zip')
                staged_addon_install.recover(CONFIG.ADDONS, service_zip,
                                             'service.subtitles.kodipovilai')
            except Exception as exc:
                logging.log('[ModularUpdater] service recovery failed: {0}'.format(exc),
                            level=xbmc.LOGERROR)
                return False
            try:
                from resources.libs import addon_install_receipt
                data_dir = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID)
                pending_addons = addon_install_receipt.pending_addons(data_dir)
                if pending_addons:
                    from resources.libs import staged_addon_install
                for addon_id in pending_addons:
                    if addon_id == 'service.subtitles.kodipovilai':
                        continue
                    staged_addon_install.recover(CONFIG.ADDONS, CONFIG.ADDONS,
                                                 addon_id)
            except Exception as exc:
                logging.log('[ModularUpdater] interrupted add-on recovery failed: {0}'
                            .format(exc), level=xbmc.LOGERROR)
                return False
        # Finish a package prepared on the previous boot before any network
        # request. The old service has already acknowledged and exited; a
        # manifest outage must not strand a complete local handoff.
        # A first install being resumed (fresh) finishes it too: that run
        # prepares the swap for "the next start" and, until 0.5.51, never
        # completed it, so every start found the old MoranSubs, called the
        # install incomplete, and the service yielded on every boot (new
        # streamers, Nov 2026: only a reinstall of the app helped). With no
        # prepared package -- a clean device -- this returns at once.
        self._complete_pending_service_handoff()
        # A handoff cut off between disabling the subtitle service and
        # enabling it again leaves it disabled for good. After the handoff:
        # one cut off before its swap completes above and enables itself.
        if hasattr(self, '_heal_service_left_disabled'): self._heal_service_left_disabled()

        # 1. Fetch Remote Manifest
        self._manifest_checked = True
        manifest = self._load_manifest()
        if not manifest:
            if not self.background:
                self.dialog.ok(CONFIG.ADDONTITLE, "שגיאה בתקשורת מול שרת העדכונים.")
            return False

        addons = manifest.get('addons', {})

        if not getattr(self, 'fresh', False) and hasattr(self, '_prepare_clean_pov_host'):
            self._prepare_clean_pov_host(manifest)

        # Keep the parsed manifest so execute_updates can also apply the
        # build-config pack (skin/locale/favourites/sources/...) in the same
        # pass, at the value/id level -- without clobbering the user's keys.
        self._manifest = manifest

        # 2. Compare Versions
        #
        # FIX #2 (safety): only update addons that are ALREADY installed.
        # The manifest lists ALL build addons -- including the on-demand
        # skin and the other skins. The original
        # "install if not local_ver" branch would silently force-install
        # every missing skin onto every device on the first check, which
        # fights the build's on-demand-skin design (startup.py only ever
        # refreshes the *active* skin pack). New addons are installed by
        # their own flows (Fresh Install / Switch Skin), never here.
        #
        # If you ever DO want this updater to also install missing addons,
        # set self.install_missing = True before calling run_update_check().
        install_missing = getattr(self, 'install_missing', False)

        update_queue = []
        for addon_id, mod in addons.items():
            remote_ver = mod.get('version')
            local_ver = self.get_local_version(addon_id)

            if not remote_ver:
                continue

            pending = False
            if getattr(self, 'fresh', False):
                pending = self._pending_addon_receipt(addon_id)
            elif addon_id != 'service.subtitles.kodipovilai':
                from resources.libs import addon_install_receipt
                pending = addon_install_receipt.needs_retry(
                    os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID), addon_id)
            if not local_ver:
                if (addon_id in self.ON_DEMAND_SKINS and not pending
                        and (not getattr(self, 'fresh', False) or addon_id in self.OPTIONAL_SKINS)):
                    logging.log('[ModularUpdater] on-demand skin remains optional: {0}'
                                .format(addon_id), level=xbmc.LOGINFO)
                    continue
                if install_missing or pending:
                    update_queue.append(mod)
                else:
                    logging.log("[ModularUpdater] Skipping not-installed addon {0}".format(addon_id),
                                level=xbmc.LOGINFO)
                continue

            if pending or self._version_tuple(local_ver) < self._version_tuple(remote_ver):
                logging.log("[ModularUpdater] {0}: {1} -> {2}".format(addon_id, local_ver, remote_ver),
                            level=xbmc.LOGINFO)
                update_queue.append(mod)
            elif (addon_id == 'service.subtitles.kodipovilai'
                  and not getattr(self, 'fresh', False)
                  and self._version_tuple(local_ver) == self._version_tuple(remote_ver)
                  and self._standalone_service_on_disk()):
                # the same version number, the other edition (see
                # _standalone_service_on_disk): the build's own replaces it
                logging.log("[ModularUpdater] {0}: {1} without the handoff bridge (the standalone "
                            "edition, or a build tree before 0.3.15) -> the build's {2}".format(
                                addon_id, local_ver, remote_ver), level=xbmc.LOGINFO)
                update_queue.append(mod)

        # On a pre-modular build the old MoranSubs service still owns the
        # self-healing edits inside POV. PatchEngine intentionally refuses to
        # mix its new hooks with that tree. Keep the old repair service until
        # POV has a clean host; replacing it now would leave neither owner
        # able to repair those files after the next POV update.
        # A clean installation has no old service to hand off. Kodi reports
        # an error for an unknown addon; the conservative live-service probe
        # deliberately treats that error as running. Do not mistake an absent
        # addon on a fresh profile for a legacy service. Existing trees still
        # require the full handoff protocol, even during manual provisioning.
        initial_service_install = (getattr(self, 'fresh', False) and
                                   not self._on_disk('service.subtitles.kodipovilai'))
        if (not initial_service_install and
                any(mod.get('id') == 'service.subtitles.kodipovilai'
                    for mod in update_queue)):
            service_mod = next(mod for mod in update_queue if
                               mod.get('id') == 'service.subtitles.kodipovilai')
            if (self._standalone_service_on_disk()
                    and self._runtime_addon_enabled('service.subtitles.kodipovilai')):
                # no handoff bridge to ask: replaced now, between two videos
                self._replace_standalone_service(service_mod)
                update_queue = [mod for mod in update_queue
                                if mod.get('id') != 'service.subtitles.kodipovilai']
            elif self._runtime_addon_enabled('service.subtitles.kodipovilai'):
                # A modular MoranSubs already took over from the legacy repair
                # service; a newer modular package changes no POV ownership, so
                # it never waits for the legacy clean-host migration.  Holding
                # it back left migrated devices on old MoranSubs indefinitely.
                if self._service_update_allowed():
                    self._prepare_service_handoff(service_mod)
                else:
                    logging.log('[ModularUpdater] Keeping legacy MoranSubs until '
                                'POV patches and clean-host migration are verified.',
                                level=xbmc.LOGWARNING)
                update_queue = [mod for mod in update_queue
                                if mod.get('id') != 'service.subtitles.kodipovilai']
            elif not self._service_update_allowed():
                update_queue = [mod for mod in update_queue
                                if mod.get('id') != 'service.subtitles.kodipovilai']
                logging.log('[ModularUpdater] Service disabled, but POV handoff '
                            'is not ready.', level=xbmc.LOGWARNING)

        # 3. Execute Updates if needed
        #
        # The build-config pack carries its own version, independent of the
        # addons. A user can be up to date on code but behind on config (e.g.
        # a new skin tweak / extra repo source), so we run the update pass when
        # EITHER an addon moved OR the config moved.
        config_pending = self._config_pending(manifest)
        fresh = getattr(self, 'fresh', False)
        logging.log('[ModularUpdater] update queue={0}, config_pending={1}, fresh={2}'
                    .format(len(update_queue), config_pending, fresh), level=xbmc.LOGINFO)
        if not update_queue and not config_pending and not fresh:
            if hasattr(self, '_sync_verified_pov'): self._sync_verified_pov(manifest)
            # startup.py shows a new update note only while this is True.
            self.build_current = bool(self._record_build_identity(manifest))
            logging.log("[ModularUpdater] All modules and config are up to date.", level=xbmc.LOGINFO)
            if not self.background:
                self.dialog.ok(CONFIG.ADDONTITLE, "כל ההרחבות מעודכנות לגרסה האחרונה.")
            return True

        # Fresh install ALWAYS falls through to execute_updates even with an
        # empty queue, so provisioning + the .provisioned marker still run on a
        # device that already happens to have every addon (e.g. resuming an
        # interrupted setup whose addons all landed but whose config / marker
        # never did).
        logging.log('[ModularUpdater] entering execute_updates', level=xbmc.LOGINFO)
        success = self.execute_updates(update_queue)
        # After execute_updates: a fresh install's native phase has put POV
        # on disk by now, and finalize() verifies the hooks after this.
        if hasattr(self, '_sync_verified_pov'): self._sync_verified_pov(manifest, update_queue)
        if success:
            self.build_current = bool(self._record_build_identity(manifest))
        return success

    def _sync_verified_pov(self, manifest, queue=()):
        """Hold POV's and Umbrella's auto-update; move each to its verified pin."""
        results = {}
        for addon_id, was_installed in (('plugin.video.pov', '_pov_was_installed'),
                                        ('plugin.video.umbrella', '_umbrella_was_installed')):
            try:
                from resources.libs import pov_version_gate, db
                db_path = os.path.join(CONFIG.DATABASE, db.latest_db('Addons') or '')
                # A Wizard update in this run means the hooks in memory are the
                # old ones; a new pin may need the new ones. Next start installs.
                wizard_updating = any((mod or {}).get('id') == CONFIG.ADDON_ID for mod in queue)
                first_copy = (getattr(self, 'fresh', False) and
                              not getattr(self, was_installed, True))
                result = pov_version_gate.sync(
                    self, manifest, first_copy, CONFIG,
                    lambda msg: logging.log(msg, level=xbmc.LOGINFO), db_path,
                    install_allowed=not wizard_updating, addon_id=addon_id)
                logging.log('[ModularUpdater] {0} version gate: {1}'.format(addon_id, result),
                            level=xbmc.LOGINFO)
            except Exception as exc:
                logging.log('[ModularUpdater] {0} version gate skipped: {1}'.format(addon_id, exc),
                            level=xbmc.LOGWARNING)
                result = 'failed'
            results[addon_id] = result
        return results

    def _record_build_identity(self, manifest):
        """An OTA completion updates the build label too; never certify a failure."""
        if self._config_pending(manifest):
            return False
        for addon_id, mod in (manifest.get('addons') or {}).items():
            actual = self.get_local_version(addon_id)
            if not actual and addon_id in self.ON_DEMAND_SKINS:
                continue
            if (not actual or not mod.get('version') or
                    self._pending_addon_receipt(addon_id) or
                    self._version_tuple(actual) < self._version_tuple(mod['version'])):
                return False
        version = CONFIG.BUILDVERSION_DEFAULT
        for key in ('buildversion', 'latestversion'):
            if CONFIG.get_setting(key) != version:
                CONFIG.set_setting(key, version)
        CONFIG.BUILDVERSION = CONFIG.BUILDLATEST = version
        return True

    @staticmethod
    def _service_handoff_ready():
        """Retire the old repair service only after every active hook is sound."""
        try:
            from resources.libs.patch_engine import PatchEngine
            engine = PatchEngine()
            # run() already refuses a legacy-marked POV before writing any
            # patch. A separate legacy_pov_host_present() call normalized all
            # 80 Kodi settings a second time on x86 before the same decision.
            stats = engine.run()
            return (not any(stats.get(key) for key in (
                'legacy_host_deferred', 'anchor_missing', 'missing',
                'failed', 'malformed'))
                and sum(stats.get(key, 0) for key in (
                    'applied', 'upgraded', 'skipped_current', 'superseded')) > 0)
        except Exception as exc:
            logging.log('[ModularUpdater] Could not verify POV host: {0}'
                        .format(exc), level=xbmc.LOGWARNING)
            return False

    def _prepare_clean_pov_host(self, manifest):
        """Stage an official, hash-pinned POV while the old service remains live."""
        entry = manifest.get('pov_host_migration') or {}
        if not isinstance(entry, dict):
            return False
        version = str(entry.get('version') or '')
        sha256 = str(entry.get('sha256') or '').lower()
        if not version or len(sha256) != 64:
            return False
        try:
            from resources.libs.patch_engine import PatchEngine
            if not PatchEngine().legacy_pov_host_present():
                return False
            current = self.get_local_version('plugin.video.pov')
            if current and self._version_tuple(current) > self._version_tuple(version):
                logging.log('[ModularUpdater] Installed POV is newer than the '
                            'pinned clean host; refusing downgrade.',
                            level=xbmc.LOGWARNING)
                return False
            from resources.libs import pov_host_handoff
            host = os.path.join(CONFIG.ADDONS, 'plugin.video.pov')
            bridge = os.path.join(CONFIG.ADDONS, 'service.subtitles.kodipovilai',
                                  'resources', 'lib', 'modular_service_handoff.py')
            if not os.path.isfile(bridge):
                logging.log('[ModularUpdater] Legacy service has no migration '
                            'guard; keeping both existing addon trees.',
                            level=xbmc.LOGWARNING)
                return False
            plan = pov_host_handoff.read_plan(CONFIG.USERDATA, host)
            if (plan and plan['version'] == version and plan['sha256'] == sha256
                    and plan['stage'].is_dir() and
                    pov_host_handoff._digest_tree(plan['stage']) == plan['tree_digest']):
                return True
            ota = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID,
                               'ota-packages')
            os.makedirs(ota, exist_ok=True)
            package = os.path.join(ota, 'plugin.video.pov-clean.zip')
            self._download_background_zip(entry.get('zip'), package, entry)
            pov_host_handoff.prepare(
                package, host, CONFIG.USERDATA, version, sha256, bridge)
            tools.remove_file(package)
            xbmcgui.Dialog().notification(
                CONFIG.ADDONTITLE,
                'עדכון POV הוכן. יש לסגור את Kodi ולפתוח מחדש להשלמתו.',
                time=8000)
            logging.log('[ModularUpdater] Official clean POV staged; restart '
                        'required before activation.', level=xbmc.LOGINFO)
            return True
        except Exception as exc:
            logging.log('[ModularUpdater] Could not stage clean POV: {0}'
                        .format(exc), level=xbmc.LOGERROR)
            return False

    def _service_update_allowed(self):
        """One gate for preparing, completing and directly applying MoranSubs.

        The legacy service owns repairs of a legacy-edited POV and may only be
        replaced once the clean-host migration verifies every hook.  A modular
        (0.3+) service already gave that up, so updating it to a newer modular
        package never waits for that migration; holding it back left migrated
        devices on old MoranSubs indefinitely.  The two lines are told apart
        by version: the legacy tree is 0.2.x and the modular one 0.3+.
        """
        try:
            local = self.get_local_version('service.subtitles.kodipovilai')
            numbers = [int(''.join(ch for ch in part if ch.isdigit()) or 0)
                       for part in str(local or '').split('.')[:2]]
            if local and len(numbers) == 2 and tuple(numbers) >= (0, 3):
                return True
        except Exception:
            pass
        return bool(self._service_handoff_ready())

    @staticmethod
    def _standalone_service_on_disk():
        """Whether the MoranSubs on disk is the STANDALONE edition -- the one
        published for a Kodi without this build (tools/build_standalone_moransubs.py):
        a 0.3+ tree without the restart handoff bridge (modular_service_handoff.py)
        and without the build's subtitle chooser (subs_chooser.py).

        A viewer's log, 21 Nov 2026: the build's MoranSubs 0.3.105 was replaced
        by the standalone 0.3.106 (none of the device's repositories offers
        MoranSubs: most likely a zip installed by hand). Its service ran the
        build's steps without their modules -- "cannot import name 'subs_chooser'"
        on every press of the subtitles button -- and this updater never replaced
        it: the version matched the manifest's, and a newer one would have
        waited for a handoff bridge the standalone does not have. The legacy
        0.2.x tree also has no bridge, but it owns POV's repairs: it is never
        taken for the standalone. A build tree 0.3.0-0.3.14 matches too (the
        bridge and the chooser came together, in 0.3.15) -- just as stuck
        without the bridge, and replaced the same way."""
        try:
            base = os.path.join(CONFIG.ADDONS, 'service.subtitles.kodipovilai')
            lib = os.path.join(base, 'resources', 'lib')
            if not (os.path.isfile(os.path.join(base, 'addon.xml'))
                    and os.path.isfile(os.path.join(lib, 'translate.py'))):
                return False
            if (os.path.isfile(os.path.join(lib, 'modular_service_handoff.py'))
                    or os.path.isfile(os.path.join(lib, 'subs_chooser.py'))):
                return False
            import xml.etree.ElementTree as ET
            version = ET.parse(os.path.join(base, 'addon.xml')).getroot().get('version') or ''
            numbers = [int(''.join(ch for ch in part if ch.isdigit()) or 0)
                       for part in version.split('.')[:2]]
            return len(numbers) == 2 and tuple(numbers) >= (0, 3)
        except Exception:
            return False

    def _replace_standalone_service(self, mod):
        """The build's MoranSubs in place of a standalone one that is running.

        The standalone has no handoff bridge to acknowledge a restart handoff,
        and no POV repairs to hand over, so it is replaced the way Kodi's own
        add-on updater replaces a service: the verified package is prepared
        first, then the add-on is disabled (Kodi stops its service), swapped and
        enabled again. Never while something plays: the next start asks again."""
        from resources.libs import staged_addon_install
        addon_id = 'service.subtitles.kodipovilai'
        version = str(mod.get('version') or '')
        sha256 = str(mod.get('sha256') or '').lower()
        if not version or len(sha256) != 64:
            logging.log('[ModularUpdater] MoranSubs replacement lacks version/SHA',
                        level=xbmc.LOGERROR)
            return False
        if xbmc.getCondVisibility('Player.HasMedia'):
            logging.log('[ModularUpdater] standalone MoranSubs kept while something '
                        'plays; replaced at a later start', level=xbmc.LOGINFO)
            return False
        try:
            if not staged_addon_install.prepared_matches(
                    CONFIG.ADDONS, addon_id, version, sha256):
                ota_dir = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID,
                                       'ota-packages')
                os.makedirs(ota_dir, exist_ok=True)
                zip_path = os.path.join(ota_dir, addon_id + '_update.zip')
                self._download_background_zip(mod.get('zip'), zip_path, mod)
                staged_addon_install.install(
                    zip_path, CONFIG.ADDONS, addon_id, version, sha256,
                    defer_swap=True)
                tools.remove_file(zip_path)
        except Exception as exc:
            logging.log('[ModularUpdater] standalone MoranSubs: preparing the '
                        "build's failed: {0}".format(exc), level=xbmc.LOGERROR)
            self._note_storage_failure(exc)
            return False
        if xbmc.getCondVisibility('Player.HasMedia'):
            return False
        try:
            self._mark_service_disabled(True)
            response = json.loads(xbmc.executeJSONRPC(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
                'params': {'addonid': addon_id, 'enabled': False}})))
            if ('error' in response or response.get('result') not in ('OK', True)
                    or self._runtime_addon_enabled(addon_id)):
                raise RuntimeError('the standalone subtitle service did not disable')
            count = staged_addon_install.activate_prepared(
                CONFIG.ADDONS, addon_id, version, sha256)
            from resources.libs import db
            db.addon_database([addon_id], 1, True)
            xbmc.executebuiltin('UpdateLocalAddons')
            if not self._enable_addon(addon_id):
                xbmcgui.Dialog().notification(
                    CONFIG.ADDONTITLE,
                    'עדכון הכתוביות הותקן, אך השירות לא התחיל. יש לפתוח את Kodi מחדש.',
                    time=8000)
                raise RuntimeError('the build subtitle service could not enable')
            self._mark_service_disabled(False)
            logging.log("[ModularUpdater] MoranSubs without the handoff bridge replaced by "
                        "the build's {0}: {1} files".format(version, count), level=xbmc.LOGINFO)
            xbmcgui.Dialog().notification(
                CONFIG.ADDONTITLE, 'עדכון הכתוביות הושלם.', time=5000)
            return True
        except Exception as exc:
            # never leave the service disabled: whichever tree is on disk now,
            # enabled is better than no subtitles
            state = self._addon_enabled_state(addon_id)
            if state is True or (state is False and self._enable_addon(addon_id)):
                self._mark_service_disabled(False)
            logging.log('[ModularUpdater] standalone MoranSubs replacement failed: '
                        '{0}'.format(exc), level=xbmc.LOGERROR)
            return False

    def _prepare_service_handoff(self, mod):
        """Stage MoranSubs while the currently running service remains intact."""
        from resources.libs import staged_addon_install
        addon_id = 'service.subtitles.kodipovilai'
        bridge = os.path.join(CONFIG.ADDONS, addon_id, 'resources', 'lib',
                              'modular_service_handoff.py')
        if not os.path.isfile(bridge):
            logging.log('[ModularUpdater] Legacy MoranSubs lacks the restart '
                        'handoff bridge; keeping its live service.',
                        level=xbmc.LOGWARNING)
            return False
        version = str(mod.get('version') or '')
        sha256 = str(mod.get('sha256') or '').lower()
        if not version or len(sha256) != 64:
            logging.log('[ModularUpdater] MoranSubs handoff lacks version/SHA',
                        level=xbmc.LOGERROR)
            return False
        try:
            already = staged_addon_install.prepared_matches(
                CONFIG.ADDONS, addon_id, version, sha256)
            if not already:
                ota_dir = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID,
                                       'ota-packages')
                os.makedirs(ota_dir, exist_ok=True)
                zip_path = os.path.join(ota_dir, addon_id + '_update.zip')
                self._download_background_zip(mod.get('zip'), zip_path, mod)
                staged_addon_install.install(
                    zip_path, CONFIG.ADDONS, addon_id, version, sha256,
                    defer_swap=True)
                tools.remove_file(zip_path)
            old_plan, _ack = staged_addon_install.read_handoff(CONFIG.USERDATA)
            staged_addon_install.request_handoff(CONFIG.USERDATA, version, sha256)
            notice = staged_addon_install.claim_restart_notice(
                CONFIG.ADDONS, addon_id, version, sha256)
            previous_notice = (old_plan and old_plan.get('version') == version and
                               old_plan.get('sha256') == sha256)
            if notice and not previous_notice:
                xbmcgui.Dialog().notification(
                    CONFIG.ADDONTITLE,
                    'עדכון התרגום מוכן. יש לסגור את Kodi ולפתוח מחדש להשלמתו.',
                    time=8000)
            logging.log('[ModularUpdater] MoranSubs prepared; current service '
                        'kept until next Kodi process.', level=xbmc.LOGINFO)
            return True
        except Exception as exc:
            logging.log('[ModularUpdater] MoranSubs staging failed: {0}'.format(exc),
                        level=xbmc.LOGERROR)
            self._note_storage_failure(exc)
            return False

    @staticmethod
    def _note_storage_failure(exc):
        """Out of space: tell the user now (storage_guard), not only the log."""
        try:
            from resources.libs import storage_guard
            storage_guard.note_failure(exc)
        except Exception:
            pass

    @staticmethod
    def _service_disabled_marker():
        return os.path.join(CONFIG.USERDATA, 'kodipovil.moransubs_disabled_for_handoff')

    def _mark_service_disabled(self, disabled):
        """Written right before the handoff disables MoranSubs, removed once it
        is enabled again: a disable this updater made, never a user's."""
        path = self._service_disabled_marker()
        try:
            if disabled:
                with open(path, 'w') as handle:
                    handle.write('service.subtitles.kodipovilai')
            elif os.path.exists(path):
                os.remove(path)
        except OSError as exc:
            logging.log('[ModularUpdater] handoff marker: {0}'.format(exc), level=xbmc.LOGWARNING)

    def _heal_service_left_disabled(self):
        """QA (22 Oct 2026): Kodi closed two seconds into a handoff -- after
        MoranSubs was disabled and swapped, before it was enabled -- and it
        stayed disabled: no subtitles, no host patchers, nothing re-enabled
        it. A user closing Kodi right after an update hits the same window."""
        if not os.path.exists(self._service_disabled_marker()):
            return
        addon_id = 'service.subtitles.kodipovilai'
        state = self._addon_enabled_state(addon_id)
        if state is None:
            return                     # Kodi could not say; keep the marker
        if state is False:
            enabled = self._enable_addon(addon_id)
            logging.log('[ModularUpdater] MoranSubs was left disabled by an interrupted '
                        'update; enabled again: {0}'.format(enabled), level=xbmc.LOGWARNING)
            if not enabled:
                return
        self._mark_service_disabled(False)

    @staticmethod
    def _addon_enabled_state(addon_id):
        """True / False as Kodi reports it, None when it cannot say."""
        try:
            response = json.loads(xbmc.executeJSONRPC(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddonDetails',
                'params': {'addonid': addon_id, 'properties': ['enabled']}})))
            enabled = response['result']['addon'].get('enabled')
            return enabled if isinstance(enabled, bool) else None
        except Exception:
            return None

    def _complete_pending_service_handoff(self):
        """Swap only after the old service acknowledged a different boot."""
        from resources.libs import staged_addon_install
        plan, ack = staged_addon_install.read_handoff(CONFIG.USERDATA)
        if plan and not ack:
            monitor = xbmc.Monitor()
            for _attempt in range(40):
                if monitor.waitForAbort(0.25):
                    return False
                plan, ack = staged_addon_install.read_handoff(CONFIG.USERDATA)
                if not plan or ack:
                    break
        if not plan or not ack:
            return False
        addon_id = 'service.subtitles.kodipovilai'
        # Same gate as the preparation: a request prepared and acknowledged
        # but never completed would make the service yield on every boot.
        if (xbmc.getCondVisibility('Player.HasMedia')
                or not self._service_update_allowed()):
            return False
        if not staged_addon_install.prepared_matches(
                CONFIG.ADDONS, addon_id, plan['version'], plan['sha256']):
            staged_addon_install.clear_handoff(CONFIG.USERDATA)
            logging.log('[ModularUpdater] Prepared MoranSubs package missing; '
                        'old service remains installed.', level=xbmc.LOGERROR)
            return False
        try:
            # The acknowledged service returned without starting listeners,
            # but Kodi still marks its addon enabled. Setting enabled=True
            # again is a no-op and does NOT start the replacement service.
            # Stop/disable it explicitly before swapping, then enable the new
            # package in this boot. Never do this to a live unacknowledged one.
            self._mark_service_disabled(True)
            response = json.loads(xbmc.executeJSONRPC(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
                'params': {'addonid': addon_id, 'enabled': False}})))
            if ('error' in response or response.get('result') not in ('OK', True)
                    or self._runtime_addon_enabled(addon_id)):
                raise RuntimeError('acknowledged subtitle service did not disable')
            count = staged_addon_install.activate_prepared(
                CONFIG.ADDONS, addon_id, plan['version'], plan['sha256'])
            from resources.libs import db
            db.addon_database([addon_id], 1, True)
            xbmc.executebuiltin('UpdateLocalAddons')
            staged_addon_install.clear_handoff(CONFIG.USERDATA)
            if not self._enable_addon(addon_id):
                xbmcgui.Dialog().notification(
                    CONFIG.ADDONTITLE,
                    'עדכון הכתוביות הותקן, אך השירות לא התחיל. יש לפתוח את Kodi מחדש.',
                    time=8000)
                raise RuntimeError('updated subtitle service could not enable')
            self._mark_service_disabled(False)
            logging.log('[ModularUpdater] MoranSubs handoff complete: {0} files'
                        .format(count), level=xbmc.LOGINFO)
            xbmcgui.Dialog().notification(
                CONFIG.ADDONTITLE,
                'עדכון הכתוביות הושלם.', time=5000)
            return True
        except Exception as exc:
            staged_addon_install.clear_handoff(CONFIG.USERDATA)
            # Never leave the service disabled: whichever tree is on disk now,
            # enabled is better than no subtitles and no host patchers.
            state = self._addon_enabled_state(addon_id)
            if state is True or (state is False and self._enable_addon(addon_id)):
                self._mark_service_disabled(False)
            logging.log('[ModularUpdater] MoranSubs handoff failed: {0}'.format(exc),
                        level=xbmc.LOGERROR)
            return False

    def run_fresh_install(self):
        """Hydrate a clean device ENTIRELY from the manifest.

        Installs every addon listed in manifest.json and seeds the
        build-config pack in 'fresh' mode -- the modular replacement for the
        legacy monolithic build zip. The caller (startup) pins the build
        settings and performs the single force-close afterwards, so
        execute_updates must NOT restart/reload here (self.fresh guards it).
        """
        self.install_missing = True
        self.fresh = True
        return self.run_update_check()

    # ---- Provisioning state marker -------------------------------------------
    # A persistent file written to userdata ONLY when a fresh install has run all
    # the way to the end (every addon attempted + the config.zip applied).
    # startup.py uses it to tell a COMPLETED setup apart from one the user
    # force-closed mid-provisioning, so an interrupted setup is resumed instead
    # of being left half-built forever.
    @staticmethod
    def provision_marker_path():
        return os.path.join(CONFIG.USERDATA, 'kodipovil.provisioned')

    @classmethod
    def is_provisioned(cls):
        try:
            return os.path.exists(cls.provision_marker_path())
        except Exception:
            return False

    @classmethod
    def mark_provisioned(cls, version=''):
        try:
            with open(cls.provision_marker_path(), 'w') as fh:
                fh.write(str(version or ''))
            logging.log("[Provisioning] wrote .provisioned marker (v{0})".format(version),
                        level=xbmc.LOGINFO)
        except Exception as e:
            logging.log("[Provisioning] failed writing .provisioned marker: {0}".format(e),
                        level=xbmc.LOGERROR)

    @classmethod
    def clear_provisioned(cls):
        try:
            os.remove(cls.provision_marker_path())
        except Exception:
            pass

    def heal_missing_addons(self):
        """Strict OTA enforcement (beyond version bumps).

        Physically verify with System.HasAddon that every REQUIRED addon is
        actually installed, and silently (re)install any that are missing -- e.g.
        a content addon that timed out during a previous provisioning pass
        (YouTube), or a manifest addon that never landed. On-demand skins
        (type 'skin') are intentionally EXCLUDED: by design they are installed
        only via Switch Skin, never force-installed here.

        Reuses self._manifest if run_update_check already fetched it this run.
        """
        manifest = getattr(self, '_manifest', None)
        if not manifest:
            # run_update_check already attempted this URL on this boot. A
            # second identical request only adds another network timeout.
            if getattr(self, '_manifest_checked', False):
                return
            manifest = self._load_manifest()
            if not manifest:
                return
            self._manifest = manifest
        addons = manifest.get('addons', {})

        # 1. Manifest addons (our private addons + the third-party repos),
        #    excluding on-demand skins.
        #
        #    CRUCIAL: distinguish "absent from disk" (re-download) from "on disk
        #    but not enabled". System.HasAddon is false in BOTH cases, but an
        #    addon that is already extracted must NOT be re-downloaded -- doing so
        #    is exactly the fishenzon infinite loop (extract -> still disabled ->
        #    System.HasAddon false -> re-download -> ...). For on-disk-but-disabled
        #    we just (re)enable it via JSON-RPC; only genuinely absent addons are
        #    pulled through the modular pipeline.
        missing = []
        disabled_on_disk = []
        for addon_id, mod in addons.items():
            if mod.get('type') == 'skin':
                continue
            if xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)):
                continue
            if self._on_disk(addon_id):
                # System.HasAddon lowercases its argument, so a mixed-case id
                # (repository.Fishenzon) reads as absent even while enabled,
                # and was "enabled" again on every boot -- including the
                # MoranSubs handoff boot, where that needless call hung Kodi
                # while it restarted the service. Ask by the exact id first.
                if (addon_id != addon_id.lower()
                        and self._runtime_addon_enabled(addon_id)):
                    continue
                disabled_on_disk.append(addon_id)
            else:
                missing.append(mod)
        if disabled_on_disk:
            logging.log("[OTA-Heal] On-disk but disabled -> enabling (NOT re-downloading): "
                        "{0}".format(disabled_on_disk), level=xbmc.LOGWARNING)
            for _aid in disabled_on_disk:
                self._enable_addon(_aid)
            try:
                xbmc.executebuiltin('UpdateLocalAddons')
            except Exception:
                pass
        if missing:
            logging.log("[OTA-Heal] Missing manifest addons -> installing: {0}".format(
                [m.get('id') for m in missing]), level=xbmc.LOGWARNING)
            try:
                self.execute_updates(missing)
            except Exception as e:
                logging.log("[OTA-Heal] manifest heal failed: {0}".format(e), level=xbmc.LOGERROR)

        # What they all stand on (certifi, for one) before anything that is downloaded with it.
        try:
            from resources.libs.headless_installer import HeadlessInstaller, lost_modules, start_services
            lost = lost_modules()
            if lost:        # (not through Kodi's own installer: where no repository has one it would stand a minute for each)
                logging.log("[OTA-Heal] Modules that are gone -> bringing: {0}".format(lost), level=xbmc.LOGWARNING)
                HeadlessInstaller().install(lost)
        except Exception as e:
            logging.log("[OTA-Heal] modules: {0}: {1}".format(type(e).__name__, e), level=xbmc.LOGERROR)

        # 2. Third-party CONTENT addons (provisioned via native InstallAddon).
        #    post_install_provisioning is idempotent -- present addons are
        #    skipped -- so this re-attempts ONLY what is genuinely missing.
        missing_provision = [a for a in youtube_platform.eligible(self.PROVISION_IDS)
                             if not xbmc.getCondVisibility('System.HasAddon({0})'.format(a))]
        if missing_provision:
            logging.log("[OTA-Heal] Missing content addons -> provisioning: {0}".format(
                missing_provision), level=xbmc.LOGWARNING)
            try:
                self.post_install_provisioning()
            except Exception as e:
                logging.log("[OTA-Heal] provisioning heal failed: {0}".format(e), level=xbmc.LOGERROR)
            self.brought = [a for a in missing_provision if self._on_disk(a)]       # (inside_app.skin_back)
            # Our subtitles wait for POV and its hooks (execute_updates): where both were gone they follow now, not at the next
            # start. Kodi starts no service of an add-on that was laid in beside it.
            pov, subtitles = 'plugin.video.pov', 'service.subtitles.kodipovilai'
            if pov in missing_provision and self._on_disk(pov):
                try:
                    late = [mod for mod in missing if mod.get('id') == subtitles and not self._on_disk(subtitles)]
                    if late:
                        self.execute_updates(late)
                    start_services([ident for ident in (pov, subtitles) if self._on_disk(ident)])
                except Exception as e:
                    logging.log("[OTA-Heal] the subtitles: {0}: {1}".format(type(e).__name__, e), level=xbmc.LOGERROR)

    # Hybrid provisioning: third-party content addons are NOT vendored in our
    # manifest. The manifest ships only our private addons + the third-party
    # repositories; the content addons themselves are installed here through
    # Kodi's native InstallAddon so that (a) Kodi resolves their dependencies
    # natively (script.module.*, context.otaku, inputstream.adaptive ...) and
    # (b) they keep receiving OTA updates straight from their own developers.
    # Order matters: install the lean, reliable core content addons FIRST so the
    # build is operational fast, and keep plugin.video.otaku DEAD LAST. Otaku
    # pulls a large dependency tree and is known to spike background syncs / stall
    # for up to ~60s on a fresh install; placing it last means a transient Otaku
    # timeout can never block the core addons (POV, IdanPlus, YouTube, language
    # pack) -- heal_missing_addons() simply (re)installs Otaku on the next launch.
    # Account Manager (script.module.acctmgr + script.module.acctvwr) is not
    # here since 0.5.52: its developer retired it on 24 Nov 2026 and removed it
    # from repository.709, after which every new install stopped at 25% on it
    # and ended "incomplete". The build works without it (the services screen
    # connects POV directly). A third-party add-on is never a core requirement
    # on the strength of a repository we do not run; if the build's manifest
    # ever ships it, it arrives with the build's own add-ons.
    PROVISION_IDS = [
        'plugin.video.pov',                 # <- repository.kodifitzwell (+ patched at runtime)
        'plugin.video.idanplus',            # <- repository.Fishenzon
        'plugin.video.youtube',             # <- Kodi official repo
        'resource.language.he_il',          # <- Kodi official repo (Hebrew language pack)
        'script.xbmc.unpausejumpback',      # <- Kodi official repo (unpause jumpback)
        'plugin.video.otaku',               # <- repository.otaku (+ context.otaku); LAST: heavy
                                            #    + timeout-prone, must not block core install.
    ]
    # These are installed through Kodi's repositories, not the manifest ZIPs.
    # A completed config pack must not certify a fresh build without them.
    # Otaku and unpause-jumpback are recoverable optional additions.
    CORE_PROVISION_IDS = (
        'plugin.video.pov',
        'plugin.video.idanplus',
        'plugin.video.youtube',
        'resource.language.he_il',
    )

    def post_install_provisioning(self, per_addon_timeout=60, ids=None, step=None):
        """Installation Orchestrator (Phase 1 & Phase 2 Integration).

            This orchestrator manages the seamless transition between the Manifest installation (Phase 1)
            and the 3rd-party Headless installation (Phase 2), ensuring a single, continuous user experience.

            Workflow:
              1. Launches the custom `install_manager` GUI with the Manifest queue.
              2. Upon Phase 1 completion, keeps the GUI alive and triggers `UpdateLocalAddons` to load
                 the newly installed repository XMLs into Kodi's database.
              3. Triggers the Headless Installer to resolve 3rd-party dependencies, placing the GUI in a
                 visual "Calculating dependencies / מנתח מאגרים..." pause state.
              4. Injects the resolved Phase 2 queue dynamically into the active GUI window (resolving friendly
                 names and real addon types like `script.module`).
              5. Once the GUI successfully completes all tasks and closes, handles any unresolvable
                 binary dependencies (Native Fallback) using Kodi's non-intrusive `DialogProgressBG`,
                 coordinated with a micro-watchdog.

            Args:
                per_addon_timeout (int): Timeout per addon during native installation fallback.
                ids (list, optional): List of addon IDs to provision. Defaults to PROVISION_IDS.
                    With a list, what came is in use at once: its services are started too.
                step (callable, optional): step(done, of) of a window that somebody who has chosen these is
                    looking at; False from it: not wanted any more. The packages then come side by side.

            Note:
                Idempotent: Addons already present at the target version are skipped, making this safe
                to call both right after a fresh install AND as a startup self-heal.
            """
        import xbmc
        provision_ids = list(ids) if ids is not None else list(self.PROVISION_IDS)
        provision_ids = youtube_platform.eligible(provision_ids)

        logging.log("[Provisioning] HEADLESS provisioning of {0} addons".format(
            len(provision_ids)), level=xbmc.LOGINFO)

        # The repositories were just extracted to disk. Force Kodi to load them so
        # their addon.xml (datadir) is visible to the headless resolver.
        try:
            xbmc.executebuiltin('UpdateLocalAddons')
            if xbmc.Monitor().waitForAbort(.3 if step else 2):
                return False
        except Exception:
            pass

        installed, missing, installer = [], list(provision_ids), None
        try:
            from resources.libs.headless_installer import HeadlessInstaller, start_services
            installer = HeadlessInstaller()
            installer.step = step
            installed, missing = installer.install(provision_ids)
            logging.log("[Provisioning] headless installed={0} missing={1}".format(
                installed, missing), level=xbmc.LOGINFO)
            if ids is not None:
                start_services(installed)
        except Exception as e:
            logging.log("[Provisioning] headless installer error: {0}".format(e),
                        level=xbmc.LOGERROR)
            missing = [a for a in provision_ids
                       if not xbmc.getCondVisibility('System.HasAddon({0})'.format(a))]

        # Native fallback ONLY for what headless could not provision (and nobody has pressed "cancel" by then). Not where a
        # package of a chosen skin did not come or had no room: Kodi's own installer has the same line and the same disk,
        # and somebody would look at a window that stands still for minutes.
        hopeless = step is not None and getattr(installer, 'broken', False)
        if missing and not hopeless and not xbmc.Monitor().abortRequested() and not (step and step(0, 1) is False):
            logging.log("[Provisioning] native fallback for: {0}".format(missing),
                        level=xbmc.LOGWARNING)
            self._native_install_fallback(missing, per_addon_timeout, step=step)

        logging.log("[Provisioning] Provisioning finished", level=xbmc.LOGINFO)

        all_present = all(
            xbmc.getCondVisibility('System.HasAddon({0})'.format(a)) for a in provision_ids
        )
        return all_present

    @staticmethod
    def _confirm_native_install():
        """Only Kodi's InstallModal download question, in its actual dialog.

        Kodi 21 uses heading 24076 and body lines 24100/24101. A skin-change,
        security or unrelated Yes/No question must remain under user control.
        """
        if xbmcgui.getCurrentWindowDialogId() != 10100:
            return False
        try:
            if xbmc.getInfoLabel('Control.GetLabel(1)') != xbmc.getLocalizedString(24076):
                return False
            # Read through Kodi's GUI-info API; never wrap a control that the
            # GUI thread may still be constructing or unloading.
            body = xbmc.getInfoLabel('Control.GetLabel(9)')
            phrases = [xbmc.getLocalizedString(key) for key in (24100, 24101)]
            if not all(phrase and phrase in body for phrase in phrases):
                return False
            xbmc.executebuiltin('SendClick(10100,11)')
            return True
        except Exception:
            return False

    @staticmethod
    def _traces():
        """What Kodi's own installer leaves on the disk while it works: packages that grow, what it unpacks, and new add-ons."""
        try:
            sizes = [(name, os.path.getsize(os.path.join(CONFIG.PACKAGES, name))) for name in sorted(os.listdir(CONFIG.PACKAGES))]
            unpacked = sum(len(files) for _path, _folders, files in os.walk(os.path.join(CONFIG.ADDONS, 'temp')))
            return sizes, unpacked, sorted(os.listdir(CONFIG.ADDONS))
        except OSError:
            return None

    def _native_install_fallback(self, ids, per_addon_timeout=60, progress=None, step=None):
        """Last-resort native install for addons the headless resolver could not
        place (e.g. a dependency only in a repo we don't ship). Uses Kodi's own
        InstallAddon so Kodi pulls the remaining deps, with a MINIMAL confirmer
        thread that auto-accepts ONLY the dependency Yes/No dialog (window 10100,
        control 11 = Yes -- fixed by Kodi core regardless of skin). Unlike the old
        watchdog it NEVER closes any other dialog, so it can't eat the user's
        menus or an in-flight download.

        step(done, of): of a window that somebody who has chosen these is looking at. Asked every second: False from it
        ends the waiting, and so does Kodi doing nothing for 45 seconds.
        """
        import threading
        import time
        import xbmc
        import xbmcgui
        monitor = xbmc.Monitor()
        ids = youtube_platform.eligible(ids)
        if not ids:
            return

        # Make sure repo indexes are fresh so InstallAddon can find the addons.
        try:
            kodi_command.finish('UpdateAddonRepos', 60 if step is None else 10)
        except Exception:
            pass
        if monitor.waitForAbort(2):
            return

        stop = threading.Event()

        def _confirmer():
            while not stop.is_set():
                try:
                    if self._confirm_native_install():
                        if monitor.waitForAbort(0.8):
                            return
                        continue
                except Exception:
                    pass
                if monitor.waitForAbort(0.3):
                    return

        watcher = threading.Thread(target=_confirmer)
        watcher.daemon = True
        watcher.start()
        try:
            for position, addon_id in enumerate(ids):
                if monitor.abortRequested():
                    break
                if xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)):
                    continue
                if progress is not None:
                    # A fresh install sat at "0%" for minutes here with no
                    # sign of what it was doing (field report, Oct 2026).
                    try:
                        progress(position, len(ids), addon_id)
                    except Exception:
                        pass
                started = time.time()
                logging.log("[Provisioning] native install {0}".format(addon_id),
                            level=xbmc.LOGINFO)
                xbmc.executebuiltin('InstallAddon({0})'.format(addon_id))
                deadline = time.time() + int(per_addon_timeout)
                # A slow connection: Kodi is still downloading this add-on or
                # its dependencies. Moving on queued the next install behind
                # it and left the first one without its modules (field report:
                # YouTube without urllib3). Wait while Kodi shows a download,
                # up to 4 minutes per add-on.
                hard_deadline = started + max(int(per_addon_timeout), 240)
                landed = False
                traces, moved = self._traces() if step is not None else None, started
                while time.time() < deadline:
                    if monitor.waitForAbort(1):
                        break
                    if step is not None:
                        if step(0, 1) is False:
                            return
                        if traces != self._traces():
                            traces, moved = self._traces(), time.time()
                        elif time.time() - moved > 45:
                            break
                    if xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)):
                        landed = True
                        break
                    if (xbmc.getCondVisibility('Window.IsActive(extendedprogressdialog)') and
                            deadline - time.time() < 5 and deadline < hard_deadline):
                        deadline = min(deadline + 10, hard_deadline)
                if not landed:
                    logging.log("[Provisioning] native install did not confirm {0} "
                                "within {1}s (will self-heal next launch)".format(
                                    addon_id, per_addon_timeout), level=xbmc.LOGWARNING)
                else:
                    logging.log("[Provisioning] native install {0} landed after {1:.0f}s".format(
                        addon_id, time.time() - started), level=xbmc.LOGINFO)
        finally:
            stop.set()
            watcher.join(5)

    def _config_pending(self, manifest):
        """True when the manifest's config version is ahead of what we last
        applied on this device."""
        cfg = (manifest or {}).get('config') or {}
        remote = cfg.get('config_version')
        if not remote:
            return False
        return CONFIG.get_setting('config_applied_version') != remote

    def _install_verified_module(self, zip_path, mod, sha256):
        """Fresh and OTA use the same complete extraction and atomic swap.

        Never replace a running subtitle service. Missing or proven-disabled
        services can be installed immediately; live ones use the handoff gate.
        A previous failed in-place extraction receipt is cleared only after
        the staged package has been fully verified and activated.
        """
        from resources.libs import staged_addon_install, addon_install_receipt
        addon_id = mod['id']
        if not sha256:
            raise ValueError('add-on installation requires SHA-256')
        if (addon_id == 'service.subtitles.kodipovilai' and self._on_disk(addon_id)
                and self._runtime_addon_enabled(addon_id)):
            raise RuntimeError('refusing live MoranSubs directory swap')
        data_dir = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID)
        addon_install_receipt.begin(data_dir, addon_id, mod.get('version'), sha256)
        try:
            count = staged_addon_install.install(
                zip_path, CONFIG.ADDONS, addon_id, str(mod.get('version')), sha256)
        except PermissionError:
            # Windows, the skin Kodi has loaded: see _swap_loaded_skin. The
            # package is extracted and verified by now; only the swap failed.
            # Anything else that was refused (an old backup's removal, a
            # scanner holding a file during extraction, a read-only folder)
            # leaves no verified package: unloading the skin would gain nothing.
            if not (self._may_swap_loaded_skin(addon_id) and
                    staged_addon_install.prepared_matches(
                        CONFIG.ADDONS, addon_id, str(mod.get('version')), sha256)):
                raise
            count = self._swap_loaded_skin(addon_id, str(mod.get('version')), sha256)
        addon_install_receipt.complete(data_dir, addon_id)
        return count

    def _may_swap_loaded_skin(self, addon_id):
        """Only the skin on screen, only in the background pass, never over a video.

        The foreground installers draw their own windows with the skin and
        are left as they were: their failure keeps the verified package, and
        the next start's background pass swaps it in. Unloading the skin
        closes whatever is open, so it happens from the home screen with no
        dialog up only (a source list, a profile picker or a question that
        closed under the viewer would read as their own "cancel"); anywhere
        else the package waits for the next start.
        """
        try:
            return bool(self.background and addon_id == xbmc.getSkinDir() and
                        xbmc.getCondVisibility(
                            'Window.IsActive(home) + !System.HasActiveModalDialog + !Player.HasMedia'))
        except Exception:
            return False

    def _finish_loaded_skin_swap(self, done):
        """Foreground update: put in the loaded skin's package the install window left waiting.

        Field report with a log (17 Nov 2026, Windows): the background pass
        failed on Onyx, the viewer ran Quick Update, and the install window
        said "the installation failed" for the same reason -- Kodi holds the
        loaded skin's texture bundle open. The window is drawn by that skin,
        so it could not unload it; by now it has closed. Returns the skin's
        id when its update went in, else None (nothing waiting, a video, a
        dialog still up: the next start's background pass does it).
        """
        try:
            from resources.libs import staged_addon_install, addon_install_receipt
            skin = xbmc.getSkinDir()
            mod = ((getattr(self, '_manifest', None) or {}).get('addons') or {}).get(skin)
            if not mod or skin in done:
                return None
            version, sha256 = str(mod.get('version')), mod.get('sha256')
            if not sha256 or not staged_addon_install.prepared_matches(
                    CONFIG.ADDONS, skin, version, sha256):
                return None
            self._skin_swap_waiting = True
            if not xbmc.getCondVisibility('!System.HasActiveModalDialog + !Player.HasMedia'):
                return None
            self._swap_loaded_skin(skin, version, sha256)
            self._skin_swap_waiting = False
            addon_install_receipt.complete(
                os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID), skin)
            return skin
        except Exception as exc:
            logging.log('[ModularUpdater] loaded skin swap after the install window failed: {0}'
                        .format(exc), level=xbmc.LOGERROR)
            return None

    def _swap_loaded_skin(self, addon_id, version, sha256):
        """Swap in the update of the skin Kodi has loaded (Windows).

        Kodi keeps the loaded skin's texture bundle (media/Textures.xbt)
        open, and Windows refuses to rename a folder that holds an open
        file. So the staged swap of the ACTIVE skin failed with "Access is
        denied" at every start, the zip was downloaded again at the next
        one, and the skin never updated on a Windows device that uses it
        (QA Kodi, 17 Nov 2026: Onyx 1.0.11 -> 1.0.12; the bundle was the one
        open file out of 210). Another skin's folder, and any skin's on
        Android or Linux, renames freely.

        With the skin unloaded the folder is free (measured: the rename
        works within half a second of UnloadSkin). The package is already
        extracted and verified beside the add-ons folder, so only the two
        renames happen while nothing is drawn, and the skin is loaded again
        whatever happens -- the new one, or the old one if the swap failed.
        """
        from resources.libs import loaded_skin, staged_addon_install
        monitor = xbmc.Monitor()
        logging.log('[ModularUpdater] {0} is the loaded skin: unloading it for the swap'
                    .format(addon_id), level=xbmc.LOGINFO)
        if monitor.abortRequested():    # (a skin that is put away now would have nobody to bring it back)
            raise RuntimeError('the Wizard is being stopped')
        kodi_command.finish('UnloadSkin()')
        leaving = False
        try:
            refused = None
            for _ in range(10):
                try:
                    return staged_addon_install.activate_prepared(
                        CONFIG.ADDONS, addon_id, version, sha256)
                except PermissionError as exc:
                    refused = exc
                    # Both renames done and only the old copy's removal was
                    # refused (a scanner): the new skin is in place, and the
                    # leftover is cleared by the next start's recovery.
                    if str(self.get_local_version(addon_id)) == version:
                        return sum(len(names) for _root, _dirs, names in
                                   os.walk(os.path.join(CONFIG.ADDONS, addon_id)))
                    if monitor.waitForAbort(0.3):
                        leaving = True
                        break
            raise refused
        finally:
            if not leaving:
                loaded_skin.load(addon_id)

    def _service_staged_for_restart(self, addon_id, mod, actual):
        """MoranSubs runs, and this manifest's MoranSubs is staged to replace it at
        the next Kodi start (the handoff never swaps a live service): the build
        is complete; the normal update pass finishes the swap. Until 0.5.51 a
        resumed first install demanded the new version now, which only that
        restart can bring -- and failed on every start (new streamers, Nov 2026).
        """
        if addon_id != 'service.subtitles.kodipovilai' or not actual:
            return False
        try:
            from resources.libs import staged_addon_install
            staged = (self._service_update_allowed() and
                      staged_addon_install.prepared_matches(
                          CONFIG.ADDONS, addon_id, str(mod.get('version') or ''),
                          str(mod.get('sha256') or '').lower()))
        except Exception:
            return False
        if staged:
            logging.log('[Provisioning] MoranSubs {0} runs; {1} is staged for the next '
                        'start'.format(actual, mod.get('version')), level=xbmc.LOGINFO)
        return bool(staged)

    def _fresh_install_complete(self, manifest):
        """Certify the installed files, not the installer dialog's completion.

        The dialog may finish after individual download/extract failures. A
        .provisioned marker in that state would prevent a later retry.
        """
        missing = []
        for addon_id, mod in (manifest.get('addons') or {}).items():
            expected = mod.get('version')
            actual = self.get_local_version(addon_id)
            if not actual and addon_id in self.OPTIONAL_SKINS:
                continue
            if self._pending_addon_receipt(addon_id):
                missing.append('{0} (extraction not verified)'.format(addon_id))
            if (not expected or not actual or
                    self._version_tuple(actual) < self._version_tuple(expected)):
                if self._service_staged_for_restart(addon_id, mod, actual):
                    continue
                missing.append('{0} ({1}, expected {2})'.format(
                    addon_id, actual or 'missing', expected or 'unspecified'))
        for addon_id in youtube_platform.eligible(self.CORE_PROVISION_IDS) + ['skin.povil.onyx', 'script.fentastic.helper']:
            try:
                enabled = xbmc.getCondVisibility(
                    'System.HasAddon({0})'.format(addon_id))
            except Exception:
                enabled = False
            if not enabled:
                missing.append('{0} (native core addon unavailable)'.format(addon_id))
        config_version = (manifest.get('config') or {}).get('config_version')
        actual_config = CONFIG.get_setting('config_applied_version')
        if not config_version or actual_config != config_version:
            missing.append('config ({0}, expected {1})'.format(
                actual_config or 'missing', config_version or 'unspecified'))
        previous = getattr(self, 'last_install_issues', None)
        self.last_install_issues = missing
        if missing:
            if previous != missing:
                logging.log('[Provisioning] incomplete; retry required: {0}'
                            .format(', '.join(missing)), level=xbmc.LOGERROR)
            return False
        return True

    def _resolve_phase_two_bounded(self, timeout=60):
        """Keep a slow repository from holding the installation dialog forever.

        Repository resolution only reads indexes and prepares jobs. If it
        exceeds the deadline, its daemon worker cannot inject late jobs; the
        caller falls back to Kodi's native installer and the fresh completion
        gate still verifies the resulting addon state.
        """
        import threading

        result = {}

        def work():
            try:
                from resources.libs.headless_installer import HeadlessInstaller
                result['jobs'] = HeadlessInstaller().resolve_and_prepare(
                    tuple(youtube_platform.eligible(self.PROVISION_IDS)))
            except Exception as error:
                result['error'] = error

        worker = threading.Thread(target=work, name='KodiPOVILRepoResolver')
        worker.daemon = True
        worker.start()
        worker.join(timeout)
        if worker.is_alive():
            raise TimeoutError('repository lookup exceeded {0}s'.format(timeout))
        if 'error' in result:
            raise result['error']
        return result['jobs']

    @staticmethod
    def _download_background_zip(url, dest, entry):
        """Fetch an OTA ZIP without importing the old foreground downloader.

        The old downloader imports Requests before making a request. On some
        Kodi x86 starts that import can stall the entire background update.
        Keep partial downloads invisible to the installer and bound both the
        response size and network waits.
        """
        import urllib.request

        if not isinstance(url, str) or not (
                url.startswith('https://') or url.startswith('http://127.0.0.1:')):
            raise ValueError('unsupported OTA ZIP URL')
        expected_size = int(entry.get('size') or 0)
        limit = 256 * 1024 * 1024
        if expected_size < 0 or expected_size > limit:
            raise ValueError('invalid OTA ZIP size')
        part = dest + '.part'
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            request = urllib.request.Request(
                url, headers={'User-Agent': getattr(CONFIG, 'USER_AGENT', 'Kodi POV IL')})
            count = 0
            with opener.open(request, timeout=20) as response, open(part, 'wb') as target:
                if getattr(response, 'status', 200) != 200:
                    raise IOError('OTA ZIP HTTP status {}'.format(response.status))
                while True:
                    if xbmc.Monitor().abortRequested():
                        raise IOError('Kodi is shutting down')
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > limit or (expected_size and count > expected_size):
                        raise IOError('OTA ZIP exceeds manifest size')
                    target.write(chunk)
            if not count or (expected_size and count != expected_size):
                raise IOError('OTA ZIP size mismatch')
            os.replace(part, dest)
        finally:
            try:
                os.remove(part)
            except OSError:
                pass

    def execute_updates(self, queue):
        """Download, extract, and register the queued modules."""
        # Also protect callers that bypass run_update_check (including the
        # missing-addon healer and manual provisioning on an existing build).
        if (not getattr(self, 'fresh', False)
                and any(mod.get('id') == 'service.subtitles.kodipovilai'
                        for mod in queue)
                # (one that is not on the disk at all runs nowhere. Kodi has no answer about it, which counts as "it runs": a
                # build that had lost it never got it back; 1 Jan 2027)
                and (not self.background or
                     (self._on_disk('service.subtitles.kodipovilai') and
                      self._runtime_addon_enabled('service.subtitles.kodipovilai')) or
                     not self._service_update_allowed())):
            queue = [mod for mod in queue
                     if mod.get('id') != 'service.subtitles.kodipovilai']
            logging.log('[ModularUpdater] Refusing direct MoranSubs replacement '
                        'before clean POV handoff.', level=xbmc.LOGWARNING)
        logging.log('[ModularUpdater] ensuring package directory', level=xbmc.LOGINFO)
        tools.ensure_folders(CONFIG.PACKAGES)
        logging.log('[ModularUpdater] package directory ready', level=xbmc.LOGINFO)

        requires_restart = False
        extracted_addons = []
        failed_addons = []
        self._missing_native = []

        fresh = getattr(self, 'fresh', False)
        early_config_touched = [None]

        def _apply_config_pack():
            try:
                logging.log('[ModularUpdater] importing config_apply', level=xbmc.LOGINFO)
                from resources.libs import config_apply
                logging.log('[ModularUpdater] config_apply ready', level=xbmc.LOGINFO)
                manifest = getattr(self, '_manifest', None)
                if manifest:
                    res = config_apply.apply_config_pack(manifest, fresh=fresh, background=self.background)
                    return bool(res.get('skin_touched'))
            except Exception as e:
                logging.log("[ModularUpdater] config apply failed: {0}".format(e), level=xbmc.LOGERROR)
            return False

        class _OrchestratorProxy:
            def __init__(self, target_queue): self.target_queue = target_queue
            def append_to_queue(self, jobs):
                for j in jobs:
                    if not any(x.get('id') == j.get('id') for x in self.target_queue):
                        self.target_queue.append(j)
            def wait_for_queue_empty(self): pass
            def pause_for_resolution(self): pass
            def remove_resolution_pause(self): pass
            def mark_all_jobs_added(self): pass
            def get_installed(self): return []

        def _orchestrator(dialog):
            if queue:
                dialog.append_to_queue(queue)
                dialog.wait_for_queue_empty()

            if fresh:
                # Seed managed settings before UpdateLocalAddons can start
                # freshly extracted services with their upstream defaults.
                early_config_touched[0] = _apply_config_pack()
                # Bridge Phase 1 -> Phase 2 DB Registration so Phase 2 logic can "see" the extracted Phase 1 modules
                extracted_so_far = dialog.get_installed()
                if extracted_so_far:
                    try:
                        from resources.libs import db
                        logging.log("[ModularUpdater] Phase 1 queue complete. Synchronizing DB & VFS...", level=xbmc.LOGINFO)
                        db.addon_database(extracted_so_far, 1, True)
                        xbmc.executebuiltin('UpdateLocalAddons')

                        # CRITICAL FIX: Give Kodi 2.5 seconds to unlock the SQLite DB
                        # and process the VFS event queue so new Python modules (like certifi) load.
                        xbmc.Monitor().waitForAbort(2.5)

                        for _aid in extracted_so_far:
                            self._enable_addon(_aid)
                    except Exception as e:
                        logging.log("[ModularUpdater] Phase 1 DB sync error: {0}".format(e), level=xbmc.LOGERROR)

                dialog.pause_for_resolution()

                try:
                    logging.log("[ModularUpdater] Triggering Phase 2 Headless Resolution...", level=xbmc.LOGINFO)
                    phase2_jobs, missing_native = self._resolve_phase_two_bounded()

                    dialog.remove_resolution_pause()
                    if phase2_jobs:
                        logging.log("[ModularUpdater] Injecting {0} Phase 2 jobs to UI.".format(len(phase2_jobs)), level=xbmc.LOGINFO)
                        dialog.append_to_queue(phase2_jobs)
                    self._missing_native = missing_native
                except Exception as e:
                    logging.log("[ModularUpdater] Phase 2 resolution fatal error: {0}".format(e), level=xbmc.LOGERROR)
                    # A resolver error must not silently suppress native
                    # provisioning. The installed-state gate below will still
                    # refuse to certify an incomplete fresh install.
                    self._missing_native = [aid for aid in self.PROVISION_IDS
                                            if not xbmc.getCondVisibility(
                                                'System.HasAddon({0})'.format(aid))]
                    dialog.remove_resolution_pause()

            dialog.mark_all_jobs_added()

        if queue or fresh:
            if not self.background:
                try:
                    from resources.libs.gui.install_manager import run_install_manager
                    extracted_addons = run_install_manager(orchestrator_func=_orchestrator)
                    for _aid in extracted_addons:
                        if _aid == 'plugin.program.kodipovilwizard':
                            requires_restart = True
                    queue = []  # Consumed dynamically via UI thread.
                except Exception as _ui_err:
                    logging.log("[ModularUpdater] install-manager UI failed ({0}); "
                                "falling back to classic installer".format(_ui_err), level=xbmc.LOGWARNING)
                    proxy = _OrchestratorProxy(queue)
                    _orchestrator(proxy)

        # Fallback Classic GUI loop if UI failed (UI execution skips this because queue = [])
        if queue:
            logging.log('[ModularUpdater] classic installer: importing modules',
                        level=xbmc.LOGINFO)
            if not self.background:
                from resources.libs.downloader import Downloader
            from resources.libs import config_apply
            logging.log('[ModularUpdater] classic installer: modules ready',
                        level=xbmc.LOGINFO)
            if self.background:
                self.progress.create(CONFIG.ADDONTITLE, "מבצע עדכון רקע מודולרי...")
            else:
                self.progress.create(CONFIG.ADDONTITLE, "מבצע עדכון מודולרי...")
            logging.log('[ModularUpdater] classic installer: progress ready',
                        level=xbmc.LOGINFO)

            for i, mod in enumerate(queue, start=1):
                addon_id = mod.get('id')
                name = mod.get('name', addon_id)
                url = mod.get('zip')

                if addon_id == 'plugin.program.kodipovilwizard': requires_restart = True

                msg = "מוריד: {0}".format(tools.clean_text(name))
                percent = int((i - 1) / float(len(queue)) * 100)

                if self.background: self.progress.update(percent, message=msg)
                else: self.progress.update(percent, "[B]{0}[/B]".format(msg))

                if self.background:
                    # Keep active downloads outside the add-on tree while Kodi
                    # refreshes its database; this also isolates partial ZIPs.
                    ota_dir = os.path.join(CONFIG.ADDON_DATA, CONFIG.ADDON_ID,
                                           'ota-packages')
                    os.makedirs(ota_dir, exist_ok=True)
                else:
                    ota_dir = CONFIG.PACKAGES
                zip_path = os.path.join(ota_dir, "{0}_update.zip".format(addon_id))
                tools.remove_file(zip_path)

                try:
                    logging.log('[ModularUpdater] downloading {0}'.format(addon_id),
                                level=xbmc.LOGINFO)
                    if self.background:
                        self._download_background_zip(url, zip_path, mod)
                    else:
                        Downloader(progress_dialog_bg=False).download(url, zip_path)
                except Exception as e:
                    logging.log('[ModularUpdater] download failed for {0}: {1}'
                                .format(addon_id, e), level=xbmc.LOGERROR)
                    self._note_storage_failure(e)
                    failed_addons.append(addon_id)
                    continue

                if not os.path.exists(zip_path) or os.path.getsize(zip_path) == 0:
                    failed_addons.append(addon_id)
                    continue

                want_sha = mod.get('sha256')
                if want_sha:
                    try: got_sha = config_apply.sha256_file(zip_path)
                    except Exception: got_sha = None
                    if not got_sha or got_sha.lower() != str(want_sha).lower():
                        tools.remove_file(zip_path)
                        failed_addons.append(addon_id)
                        continue

                try:
                    logging.log('[ModularUpdater] extracting {0}'.format(addon_id),
                                level=xbmc.LOGINFO)
                    count = self._install_verified_module(zip_path, mod, want_sha)
                    logging.log('[ModularUpdater] verified and swapped {0} files for {1}'
                                .format(count, addon_id), level=xbmc.LOGINFO)
                    extracted_addons.append(addon_id)
                    logging.log('[ModularUpdater] extracted {0}'.format(addon_id),
                                level=xbmc.LOGINFO)
                except Exception as e:
                    logging.log('[ModularUpdater] extraction failed for {0}: {1}'
                                .format(addon_id, e), level=xbmc.LOGERROR)
                    self._note_storage_failure(e)
                    failed_addons.append(addon_id)
                tools.remove_file(zip_path)

            try: self.progress.close()
            except: pass

        # The foreground installers could not swap the loaded skin on Windows
        # (their windows are drawn by it). They are closed now.
        if not self.background:
            landed = self._finish_loaded_skin_swap(extracted_addons)
            if landed:
                extracted_addons.append(landed)
                if landed in failed_addons:
                    failed_addons.remove(landed)
            elif getattr(self, '_skin_swap_waiting', False):
                # the window promised "when this window closes" and the moment was
                # wrong (a video, a dialog) or the swap was refused: say when instead
                try:
                    xbmcgui.Dialog().notification(
                        CONFIG.ADDONTITLE, 'הסקין יעודכן בהפעלה הבאה של Kodi',
                        xbmcgui.NOTIFICATION_INFO, 6000)
                except Exception:
                    pass

        # 4. Database Registration for all extracted addons
        if extracted_addons:
            from resources.libs import db
            logging.log("[ModularUpdater] Registering to Addons DB: {0}".format(extracted_addons), level=xbmc.LOGINFO)
            db.addon_database(extracted_addons, 1, True)
            xbmc.executebuiltin('UpdateLocalAddons')
            # The refresh is asynchronous. A fixed sleep here can hold the
            # startup interpreter for tens of seconds while a widget-heavy
            # skin rescans add-ons. The fresh-install gate below verifies the
            # actual addon state; an unfinished scan retries on next launch.
            for _aid in extracted_addons:
                self._enable_addon(_aid)

        # A resolved job can still fail during download/extraction. Such core
        # addons were previously omitted from native fallback because only
        # resolution failures populated this list.
        if fresh:
            for addon_id in youtube_platform.eligible(self.CORE_PROVISION_IDS):
                if (addon_id not in extracted_addons and
                        addon_id not in self._missing_native and
                        not xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id))):
                    self._missing_native.append(addon_id)

        # 4a. Native Binary/Fallback handling outside of custom window loops
        if getattr(self, '_missing_native', None) and not xbmc.Monitor().abortRequested():
            try:
                bg = xbmcgui.DialogProgressBG()
                bg.create(CONFIG.ADDONTITLE, "משלים התקנות מערכת (Native)...")

                def _native_progress(position, total, addon_id):
                    bg.update(int(100 * position / max(total, 1)),
                              message="מתקין {0} ({1}/{2})...".format(addon_id, position + 1, total))
                logging.log("[Provisioning] native phase for {0}".format(self._missing_native),
                            level=xbmc.LOGINFO)
                self._native_install_fallback(self._missing_native, per_addon_timeout=60,
                                              progress=_native_progress)
                bg.close()
            except Exception as e:
                logging.log("[ModularUpdater] Native fallback failed: {0}".format(e), level=xbmc.LOGERROR)

        # 4b/4c. Build-config pack Phase
        config_skin_touched = bool(early_config_touched[0])
        # A false early result can mean failure, not successful unchanged
        # settings. Retry after dependencies have been registered/enabled.
        if (early_config_touched[0] is None or
                self._config_pending(getattr(self, '_manifest', None))):
            config_skin_touched = _apply_config_pack() or config_skin_touched
        try:
            from resources.libs import fentastic_widgets
            # Preserve saved rows before the updater's own skin reload.
            config_skin_touched = bool(fentastic_widgets.repair(reload_skin=False)) or config_skin_touched
        except Exception as exc:
            logging.log('[FENtastic widgets] update repair deferred: {}'.format(exc),
                        level=xbmc.LOGWARNING)

        if fresh:
            manifest = getattr(self, '_manifest', None) or {}
            monitor = xbmc.Monitor()
            if failed_addons:
                return False
            if self._config_pending(manifest):
                # Waiting for addon scans cannot complete a failed config.
                # Return to bounded provisioning recovery immediately.
                self._fresh_install_complete(manifest)
                return False
            # UpdateLocalAddons and enabling dependencies are asynchronous.
            # Wait for their actual state in this launch rather than leaving a
            # complete download waiting for another manual restart.
            for _ in range(20):
                if self._fresh_install_complete(manifest):
                    break
                for addon_id in youtube_platform.eligible(self.CORE_PROVISION_IDS) + ['skin.povil.onyx', 'script.fentastic.helper']:
                    if not xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)):
                        self._enable_addon(addon_id)
                if monitor.waitForAbort(1):
                    return False
            else:
                return False
            if monitor.abortRequested():
                return False
            cfg = manifest.get('config') or {}
            self.mark_provisioned(cfg.get('config_version'))
            return self.is_provisioned()

        if requires_restart:
            if not self.background:
                choice = self.dialog.yesno(
                    CONFIG.ADDONTITLE,
                    "עדכון קריטי בוצע בהצלחה.\nיש להפעיל מחדש את קודי כדי להחיל את השינויים.",
                    yeslabel="יציאה",
                    nolabel="מאוחר יותר"
                )
                if choice:
                    from resources.libs.wizard import Wizard
                    Wizard().force_close_kodi_in_5_seconds("עדכון קריטי הסתיים.")
        elif extracted_addons or config_skin_touched:
            xbmc.executebuiltin('ReloadSkin()')
            if not self.background:
                self.dialog.ok(CONFIG.ADDONTITLE, "העדכון המודולרי הסתיים בהצלחה!")

        return not failed_addons
