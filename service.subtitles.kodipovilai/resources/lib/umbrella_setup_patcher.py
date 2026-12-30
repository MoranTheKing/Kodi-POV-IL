# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# Two independent, self-healing fixes for the opt-in Umbrella pilot.
#
# 1) EXTERNAL PROVIDER (settings only).
#    We ship CocoScrapers inside the Umbrella pack, but Umbrella starts with
#    "Enable External Providers" off and no provider chosen -- the user has to
#    find Providers -> External Providers and pick it by hand, and until they
#    do, Umbrella scrapes with far less than it could. Since the pack put
#    CocoScrapers on disk for exactly this purpose, we wire it up once:
#      provider.external.enabled = true
#      external_provider.module  = script.module.cocoscrapers
#      external_provider.name    = cocoscrapers        (Umbrella imports this)
#    Those are precisely the three values Umbrella's own picker writes (see
#    its tools.external_providers), so nothing here is a private arrangement.
#    The default is applied once. On later starts the marker is also an
#    integrity check: External Providers found off, or on with the Coco
#    name/module pair missing, is wired to Coco again (since 0.3.52 -- in this
#    build Umbrella finds practically nothing without it; see
#    ensure_external_provider). A complete different provider is the user's
#    choice and is left alone.
#
# 2) PICKED-SOURCE RELEASE NAME (code patch).
#    Our subtitle matcher scores a Hebrew subtitle against the release name of
#    the file being played. It reads that name from Window(10000), and POV
#    publishes it via pov_source_name_patcher. Umbrella publishes nothing, so
#    the matcher falls back to the URL basename: fine for AllDebrid/RD (the
#    release name is in the path) but useless for TorBox and other CDNs whose
#    URL is an opaque uuid -- every subtitle scores 0%.
#    Umbrella resolves a picked source in playItem(): the loop runs
#    sourcesResolve in a thread, then tests `if not self.url: continue`. At
#    that one line the resolved URL AND the picked source dict are both in
#    scope, which is exactly the pair POV publishes, so that is where we
#    publish. Same two property names the matcher already consumes -- no
#    change on the consumer side, and none is Umbrella-specific.
#
# 3) UMBRELLA DEFAULTS (settings only) -- two values that are worth having on
#    but that Umbrella ships off, applied once behind a marker like the rest.
#
# 4) AN UMBRELLA THAT CAME WHILE KODI WAS OPEN (0.3.141), from the build's menu.
#    In the Kodi 22 app nobody closes Kodi for it, and the steps above waited
#    for MoranSubs' next start: until then Umbrella had no outside sources at
#    all, and it looked for series under their Hebrew names. Its own service
#    did not run either (Kodi starts one when Kodi starts, or when an add-on is
#    switched on; this one was on before Kodi had seen it), and only that
#    service makes Umbrella read its settings again: an account connected that
#    evening was not seen before the next start. See set_up_in_session().
#
# 5) ITS TEXTS, UNTIL KODI HAS READ THEM (0.3.141, code patch).
#    Kodi 21 and 22 read an add-on's texts when they start, or when their own
#    installer has put it in (Kodi 23 will look again). For an Umbrella that
#    came in any other way every text was empty until the next start: menus
#    without names, and no list at all, because Umbrella puts numbers into
#    those texts and '' % 5 is an error. See ensure_texts(). Its window of
#    settings is Kodi's own and cannot be helped that way: there Kodi put
#    texts of its own with the same numbers ("Remove video extra"), so whoever
#    opens it is asked to close Kodi once.
#
# Both halves are defensive: settings writes are wrapped, the code patch is
# compile()-checked before it is written, prior versions are reverted then
# re-applied, and an Umbrella update that restructures the anchor makes us
# skip with a log line instead of guessing.
#
# EVERY settings write here goes through addon_settings_safe.apply(), never
# straight through xbmcaddon: a plain setSetting on somebody else's add-on
# makes Kodi re-serialise that add-on's WHOLE settings.xml, which can hand a
# setting we never named back its default. See addon_settings_safe.py.

import os
import re

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None

try:
    from resources.lib import kodi_utils
except Exception:
    kodi_utils = None

try:
    from resources.lib import addon_settings_safe
except Exception:
    addon_settings_safe = None


UMBRELLA_ADDON_ID = 'plugin.video.umbrella'
SOURCES_REL_PATH = 'resources/lib/modules/sources.py'

COCO_MODULE = 'script.module.cocoscrapers'
COCO_NAME = 'cocoscrapers'
PROVIDER_DONE_SETTING = '_umbrella_coco_wired_v1'

# Umbrella mutes its own settings monitor with this home-window property
# while it writes settings itself (see its control.setSettingsDict). Driving
# it the same way keeps our writes from running its change handler once per
# key -- that handler clears its settings cache, re-parses the file and
# re-reads every context-menu property each time.
UMBRELLA_GUARD_PROPERTY = 'umbrella.updateSettings'

# CocoScrapers ships with 4 of its 16 providers on (torrentio, bitsearch,
# eztv, torrentdownload) -- the rest sit unused unless the user goes hunting
# through its settings. These five need no credential, no API key and no URL
# of their own, so they pay off with nothing to configure: comet and
# mediafusion are aggregators reaching indexers the shipped four do not, and
# knaben, torrentgalaxy and 1337x are plain indexers with their own catalogues.
# comet and mediafusion went out first, on their own, so the cost of adding
# them could be measured against nothing else in flight -- that came back at
# about 4-5 seconds a search, which is the budget the remaining three are
# joining. Everything left off needs a credential, a self-hosted URL or is
# anime-only, which is a per-user decision and not a default.
COCO_PROVIDERS = (
    'provider.comet',
    'provider.mediafusion',
    'provider.knaben',
    'provider.torrentgalaxy',
    'provider.1337x',
)
# Turned on ONCE EACH. The marker holds the keys we have already switched on
# rather than a plain "done", so a provider a user has since turned back off
# is never switched on again, while a provider added to the list later still
# reaches devices that took the earlier round.
COCO_PROVIDERS_DONE_SETTING = '_umbrella_coco_providers_v2'
# ...and the round that shipped as a plain 'done' flag covered exactly these.
COCO_PROVIDERS_LEGACY_SETTING = '_umbrella_coco_providers_v1'
COCO_PROVIDERS_LEGACY_KEYS = ('provider.comet', 'provider.mediafusion')

# Two Umbrella values that are worth having on but that Umbrella ships off.
#   sources.retryall -- when a picked source fails to play, try the next one
#     instead of dropping the user back to an empty screen. A dead link is
#     the single most common thing that goes wrong at play time and this is
#     the difference between "it just played" and "it did nothing".
#   scrapers.timeout -- the ceiling on a source search, not its length:
#     Umbrella stops the moment every provider has answered, and a full
#     search measures about 4-5 seconds. The shipped 60 is only ever reached
#     by a provider that has stopped answering, so it is 60 seconds of
#     watching a progress bar for nothing. 45 keeps roughly nine times the
#     headroom a real search needs while cutting a hung one short sooner.
# Applied once each, and the timeout only while it still reads exactly what
# Umbrella shipped -- a user who has already moved that slider has said what
# they want and we do not argue.
#   imdb.Showmeta.check / imdb.Showtitle.check -- scrape a series under the
#     name the trackers use, not the name we display.
#
#     Field report: "In Treatment S02E12 gives sources for completely different
#     shows." The log, same episode, same evening:
#
#         22:53  tvshowtitle='In Treatment' -> In.Treatment.S02E12... played
#         23:01  tvshowtitle='בטיפול'        -> unplayable, three times
#
#     Umbrella scrapes with the title it is handed. No torrent is named
#     "בטיפול S02E12", so the only results are whatever matched the S02E12
#     pattern alone -- anime, in the screenshot that came with the report.
#
#     Umbrella already solves this, for films only. sources.play() calls
#     imdb_meta_chk(), which asks IMDb for the canonical title by id and
#     replaces the one it was given -- and its own defaults are asymmetric:
#
#         movies:   imdb.Moviemeta.check = true    imdb.Movietitle.check = true
#         tv shows: imdb.Showmeta.check  = false   imdb.Showtitle.check  = false
#
#     On an English build the asymmetry is invisible. On this one it is the
#     whole difference between films that work and series that do not. Both
#     show-side flags are needed: the parent decides whether the lookup happens
#     at all, the child whether the title is replaced. imdb.Showyear.check is
#     deliberately left alone -- the year is not what is wrong here, and
#     changing more than the reported fault is how a fix earns a bug report of
#     its own. POV is unaffected either way: it keeps the original title for
#     scraping already, which is why it filters correctly on the same device.
#   umbrella.externalWarning -- Umbrella's first start opens a page of English
#     that tells how to choose a package of outside sources. We have chosen it.
UMBRELLA_DEFAULTS = (
    ('sources.retryall', 'true', None),
    ('scrapers.timeout', '45', '60'),
    ('imdb.Showmeta.check', 'true', None),
    ('imdb.Showtitle.check', 'true', None),
    ('umbrella.externalWarning', 'true', None),
)
UMBRELLA_DEFAULTS_DONE_SETTING = '_umbrella_defaults_v1'


MARKER = '# AI_SUBS_UMBRELLA_SOURCE_NAME_v2'
# v2 also hands the source that resolved to the build's source memory (the
# Wizard's pov_source_remember, shared with POV), when the build is there.

# The viewer's option (the Wizard's setting, off unless chosen): a title whose
# last source is remembered plays it at once instead of opening the list.
PICK_MARKER = '# AI_SUBS_UMBRELLA_PLAY_REMEMBERED_v1'
# The line in play() that decides between Umbrella's list and its autoplay.
_PICK_ANCHOR = "\t\t\t\tif (preference and not url) or (not preference and select == '0'):\n"
_PICK_REVERT_RE = re.compile(
    r"[ \t]*#[ \t]*AI_SUBS_UMBRELLA_PLAY_REMEMBERED_v\d+.*?except Exception: pass[ \t]*\r?\n",
    re.DOTALL,
)
_WIZARD_PATCHES = 'special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/'

# The single line in playItem() that means "this picked source resolved".
_ANCHOR = "\t\t\t\t\tif not self.url: continue\n"

_REVERT_RE = re.compile(
    r"[ \t]*#[ \t]*AI_SUBS_UMBRELLA_SOURCE_NAME_v\d+.*?except Exception: pass[ \t]*\r?\n",
    re.DOTALL,
)


def _log(msg, level='INFO'):
    if kodi_utils is None:
        return
    try:
        kodi_utils.log('umbrella_setup_patcher: ' + msg, level=level)
    except Exception:
        pass


def _addon():
    # Not xbmcaddon.Addon(): Kodi writes "EXCEPTION: Unknown addon id"
    # at ERROR level before it raises, so asking that way leaves a red
    # line in the log of every device that simply does not have it. See
    # addon_presence.
    try:
        from resources.lib import addon_presence
        return addon_presence.addon(UMBRELLA_ADDON_ID)
    except Exception:
        return None


def _settle(wiring, failed=(), waits=(2.0, 8.0)):
    """Read the wiring again once Umbrella has had its turn, and put back
    anything it undid. Returns the keys still not at their value; `failed`
    (the first write's) stands if Kodi quits before the first look.

    Umbrella's settings monitor can blank the names from a stale in-memory
    copy of its settings (see ensure_external_provider), so the write is
    looked at again after a pause, and once more after a longer one for a
    slow box."""
    failed = list(failed)
    try:
        import xbmc
        monitor = xbmc.Monitor()
    except Exception:
        monitor = None
    for wait in waits:
        if monitor is not None:
            try:
                if monitor.waitForAbort(wait):
                    return failed
            except Exception:
                pass
        # A new Addon object every look: one made earlier keeps the settings
        # it loaded then and would not see what Umbrella wrote since.
        addon = _addon()
        if addon is None:
            return failed
        try:
            lost = [(k, v) for k, v in wiring
                    if (addon.getSetting(k) or '').strip() != v]
        except Exception:
            return failed
        failed = []
        if not lost:
            continue
        _log('Umbrella undid {0} after the wiring -- writing again'.format(
            ', '.join(k for k, _v in lost)), 'WARNING')
        _changed, _restored, failed = addon_settings_safe.apply(
            UMBRELLA_ADDON_ID, tuple(lost),
            guard_property=UMBRELLA_GUARD_PROPERTY)
    return failed


def ensure_external_provider(waits=(2.0, 8.0)):
    """Point Umbrella at the CocoScrapers we ship with it, then self-heal.

    The first run is still a one-time default.  On later starts the marker is
    also an integrity witness: External Providers switched off, or on with
    one or both Coco identifiers gone, is wired to Coco again.  Only a
    complete custom provider is a user choice and stays untouched.

    An off switch used to count as a choice too.  In this build Umbrella finds
    practically nothing without an external provider -- apart from files
    already in the debrid cloud, its own scrapers need accounts this build
    does not set up -- and Umbrella switches the toggle off by itself when its
    provider picker is backed out of.  Field report, 24 Oct 2026: TorBox
    connected, POV found sources, Umbrella answered every search with no
    results until External Providers was turned back on by hand.

    `waits`: see _settle(); none for an Umbrella whose service does not run.
    """
    addon = _addon()
    if addon is None:
        return 'not_installed'
    marker_done = False
    try:
        from resources.lib import kodi_utils as _ku
        marker_done = ((_ku.get_setting(PROVIDER_DONE_SETTING, '') or '')
                       == 'done')
    except Exception:
        pass
    try:
        enabled = (addon.getSetting('provider.external.enabled') or '').strip()
        module = (addon.getSetting('external_provider.module') or '').strip()
        name = (addon.getSetting('external_provider.name') or '').strip()
    except Exception:
        return 'read_failed'

    if marker_done:
        if enabled == 'true' and module == COCO_MODULE and name == COCO_NAME:
            return 'unchanged'
        # A different complete pair is a provider the user picked and is none
        # of our business. Off or partial: wired again below (the docstring
        # says why).
        if module not in ('', COCO_MODULE) or name not in ('', COCO_NAME):
            return 'unchanged'
    elif enabled == 'true' and module and name and (
            module != COCO_MODULE or name != COCO_NAME):
        # The user reached the provider picker before our one-time default.
        # Record that the choice has been seen so a later start does not
        # replace it with the provider bundled by this build.
        try:
            from resources.lib import kodi_utils as _ku
            _ku.set_setting(PROVIDER_DONE_SETTING, 'done')
        except Exception:
            pass
        return 'unchanged'
    # Only wire it if CocoScrapers is really on disk -- pointing Umbrella at a
    # missing module would make it warn on every source search.
    if xbmcvfs is not None:
        try:
            p = xbmcvfs.translatePath(
                'special://home/addons/' + COCO_MODULE + '/addon.xml')
            if not os.path.isfile(p):
                return 'no_cocoscrapers'
        except Exception:
            return 'no_cocoscrapers'
    if addon_settings_safe is None:
        return 'write_failed'
    # The toggle FIRST. Umbrella's settings monitor runs checkModules(),
    # which blanks both names whenever it reads the toggle off -- and it
    # reads it from the service's in-memory copy of the settings, which can
    # still say off after our write. Measured in the QA Kodi (24 Oct 2026):
    # the toggle stuck, both names came back empty -- still no sources. The
    # order does not prevent that; _settle() is what makes the wiring hold:
    # it looks again and writes back whatever was lost, and by then Umbrella's
    # copy says on.
    wiring = (('provider.external.enabled', 'true'),
              ('external_provider.module', COCO_MODULE),
              ('external_provider.name', COCO_NAME))
    changed, _, failed = addon_settings_safe.apply(
        UMBRELLA_ADDON_ID, wiring, guard_property=UMBRELLA_GUARD_PROPERTY)
    if changed:
        failed = _settle(wiring, failed, waits)
    if failed:
        # Half-wired is worse than unwired, and marking it done would make
        # that permanent. Leave the marker off so the next startup retries.
        _log('CocoScrapers not fully wired ({0}) -- will retry next startup'
             .format(', '.join(failed)), 'WARNING')
        return 'write_failed'
    # Marker goes down even when there was nothing to change. It now only
    # separates the first run (a custom provider the user enabled before us
    # is recorded there and kept) from later starts, which repair off or
    # partial wiring.
    try:
        from resources.lib import kodi_utils as _ku
        _ku.set_setting(PROVIDER_DONE_SETTING, 'done')
    except Exception:
        pass
    if not changed:
        return 'unchanged'
    if marker_done and enabled != 'true':
        _log('External Providers was off -- CocoScrapers switched back on '
             '(Umbrella finds no sources without it)')
        return 'reenabled'
    if marker_done:
        _log('repaired incomplete CocoScrapers provider wiring')
        return 'repaired'
    _log('CocoScrapers wired as Umbrella\'s external provider')
    return 'patched'


def _already_done(marker_setting):
    """The keys this marker says we have already applied once."""
    try:
        from resources.lib import kodi_utils as _ku
        raw = _ku.get_setting(marker_setting, '') or ''
    except Exception:
        return set()
    return set(k for k in (p.strip() for p in raw.split(',')) if k)


def _record_done(marker_setting, keys):
    try:
        from resources.lib import kodi_utils as _ku
        _ku.set_setting(marker_setting, ','.join(sorted(keys)))
    except Exception:
        pass


def ensure_coco_providers():
    """Switch on the extra CocoScrapers providers, once each. Returns a short
    status string; never raises."""
    try:
        from resources.lib import addon_presence
        if not addon_presence.installed(COCO_MODULE):
            return 'not_installed'
    except Exception:
        return 'not_installed'
    if addon_settings_safe is None:
        return 'write_failed'
    done = _already_done(COCO_PROVIDERS_DONE_SETTING)
    if not done:
        # First run under the per-key marker. Devices that took the earlier
        # round carry a plain 'done' flag, and it stood for exactly the two
        # providers that round shipped -- inherit that, so those two are not
        # switched back on for anyone who has since switched them off.
        try:
            from resources.lib import kodi_utils as _ku
            if (_ku.get_setting(COCO_PROVIDERS_LEGACY_SETTING, '')
                    or '') == 'done':
                done = set(COCO_PROVIDERS_LEGACY_KEYS)
        except Exception:
            pass
    todo = [k for k in COCO_PROVIDERS if k not in done]
    if not todo:
        return 'unchanged'
    changed, _, failed = addon_settings_safe.apply(
        COCO_MODULE, tuple((k, 'true') for k in todo))
    # Only what really landed is recorded as done -- a provider whose write
    # failed stays on the list and is tried again at the next startup, instead
    # of being written off forever on one bad boot.
    _record_done(COCO_PROVIDERS_DONE_SETTING,
                 done | set(k for k in todo if k not in failed))
    if changed:
        _log('CocoScrapers providers enabled: '
             + ', '.join(k.split('.', 1)[-1] for k in changed))
        return 'patched'
    return 'unchanged'


def ensure_umbrella_defaults():
    """Apply the handful of Umbrella values worth having on, once each.
    Returns a short status string; never raises."""
    addon = _addon()
    if addon is None:
        return 'not_installed'
    if addon_settings_safe is None:
        return 'write_failed'
    done = _already_done(UMBRELLA_DEFAULTS_DONE_SETTING)
    wanted = []
    seen = set()
    for key, value, only_if in UMBRELLA_DEFAULTS:
        seen.add(key)
        if key in done:
            continue
        if only_if is not None:
            # Guarded value: touch it only while it still reads exactly what
            # Umbrella shipped. Anything else is a choice somebody made.
            try:
                if (addon.getSetting(key) or '').strip() != only_if:
                    continue
            except Exception:
                continue
        wanted.append((key, value))
    if not wanted:
        # Nothing to write, but we did look -- and a key whose guard said
        # "the user has moved this, leave it" is settled for good. Recording
        # it is what stops us revisiting the decision if they later happen to
        # put the slider back where Umbrella shipped it.
        _record_done(UMBRELLA_DEFAULTS_DONE_SETTING, done | seen)
        return 'unchanged'
    changed, _, failed = addon_settings_safe.apply(
        UMBRELLA_ADDON_ID, tuple(wanted),
        guard_property=UMBRELLA_GUARD_PROPERTY)
    # Everything we settled is marked -- what we wrote, and what the guard
    # told us to leave alone. Not what we tried and failed to write.
    _record_done(UMBRELLA_DEFAULTS_DONE_SETTING,
                 done | set(k for k in seen if k not in failed))
    if changed:
        _log('Umbrella defaults applied: ' + ', '.join(changed))
        return 'patched'
    return 'unchanged'


# Home properties. The first is ours, see note_absent(). The others are
# Umbrella's: its service sets the one, to true or to false, once it listens to
# the settings; the other is the copy of the settings that Umbrella reads, made
# at its first question and made again by nobody but that service.
ABSENT_PROPERTY = 'moransubs.umbrella_absent'
SERVICE_PROPERTY = 'umbrella.debug.reversed'
COPY_PROPERTY = 'umbrella_settings'


def _settings_are_there(addon_id):
    return os.path.isfile(xbmcvfs.translatePath(
        'special://profile/addon_data/' + addon_id + '/settings.xml'))


def note_absent():
    """service.py: Kodi starts without Umbrella. Whichever comes in this
    session is for set_up_in_session().

    Where the settings of an earlier one were removed with it, our notes of
    what was done to them say nothing about the next one: without this it kept
    its English names and opened its page of help."""
    import xbmcgui
    from resources.lib import umbrella_language_patcher as language
    xbmcgui.Window(10000).setProperty(ABSENT_PROPERTY, 'true')
    for addon_id, notes in (
            (UMBRELLA_ADDON_ID, (PROVIDER_DONE_SETTING,
                                 UMBRELLA_DEFAULTS_DONE_SETTING,
                                 language.API_LANGUAGE_DONE_SETTING,
                                 language.FILTER_DONE_SETTING)),
            (COCO_MODULE, (COCO_PROVIDERS_DONE_SETTING,
                           COCO_PROVIDERS_LEGACY_SETTING))):
        if _settings_are_there(addon_id):
            continue
        for note in notes:
            if kodi_utils.get_setting(note, ''):
                kodi_utils.set_setting(note, '')


def _arrived(monitor, seconds):
    """The Wizard lays the files down first, the scraper's last, and tells
    Kodi afterwards."""
    import xbmc
    for _second in range(seconds):
        if all(xbmc.getCondVisibility('System.HasAddon(' + addon_id + ')')
               for addon_id in (UMBRELLA_ADDON_ID, COCO_MODULE)):
            return True
        if monitor.waitForAbort(1):
            break
    return False


def set_up_in_session(patience=120):
    """What MoranSubs' start does with Umbrella's settings, for one that came
    after it, and a start of its service. repair_hosts.py asks for it, which
    the Wizard runs whenever Umbrella's files have changed. Returns what was
    done: nothing when Umbrella was here before Kodi started (an update needs
    none of this) or is set up already. One without a settings file is new,
    whatever was here before: removed with its settings and added again."""
    import xbmc
    import xbmcgui
    from resources.lib import source_settings_reload, umbrella_language_patcher
    home = xbmcgui.Window(10000)
    word = home.getProperty(ABSENT_PROPERTY)
    if word == 'busy' or (word != 'true' and
                          _settings_are_there(UMBRELLA_ADDON_ID)):
        return {}
    if word != 'true':
        note_absent()
        home.clearProperty(SERVICE_PROPERTY)    # said by the one that went
    home.setProperty(ABSENT_PROPERTY, 'busy')
    monitor, done = xbmc.Monitor(), {}
    try:
        if not _arrived(monitor, patience):
            return {'umbrella': 'not here yet'}
        # The language before the filters that hang on it, as at a start.
        for name, step in (
                ('language', umbrella_language_patcher.ensure_api_language),
                ('filters', umbrella_language_patcher.ensure_content_filters_sane),
                ('defaults', ensure_umbrella_defaults),
                ('providers', ensure_coco_providers),
                ('scraper', lambda: ensure_external_provider(waits=()))):
            try:
                done[name] = step()
            except Exception as error:
                done[name] = type(error).__name__
        # Whoever opened Umbrella meanwhile had it copied without all this.
        home.clearProperty(COPY_PROPERTY)
        done['service'] = source_settings_reload.start_service(
            lambda: not home.getProperty(SERVICE_PROPERTY), monitor)
        return done
    finally:
        over = (done.get('service') in ('runs', 'started')
                and done.get('scraper') in ('patched', 'unchanged',
                                            'repaired', 'reenabled'))
        # Not over: the next time that the Wizard asks, or Kodi's next start.
        home.setProperty(ABSENT_PROPERTY, '' if over else 'true')


def _sources_path(rel_path=SOURCES_REL_PATH):
    if xbmcvfs is None:
        return ''
    try:
        base = xbmcvfs.translatePath(
            'special://home/addons/' + UMBRELLA_ADDON_ID + '/')
    except Exception:
        return ''
    p = os.path.join(base, *rel_path.split('/'))
    return p if os.path.isfile(p) else ''


def _block(eol):
    t = '\t' * 5
    raw = [
        MARKER + ' -- publish the picked release name for the subtitle matcher',
        'try:',
        '\timport xbmcgui as _ai_g',
        '\t_ai_w = _ai_g.Window(10000)',
        "\t_ai_n = (resolve_items[i].get('name') or '') if isinstance(resolve_items[i], dict) else ''",
        '\tif _ai_n:',
        "\t\t_ai_w.setProperty('subs.player_filename', _ai_n)",
        "\t\t_ai_w.setProperty('pov_picked_source_name', _ai_n)",
        "\t\t_ai_w.setProperty('pov_picked_source_url', self.url or '')",
        '\timport sys as _ai_s, xbmcvfs as _ai_v',
        "\t_ai_p = _ai_v.translatePath('" + _WIZARD_PATCHES + "')",
        '\tif _ai_p not in _ai_s.path: _ai_s.path.append(_ai_p)',
        '\timport pov_source_remember as _ai_m',
        '\t_ai_m.umbrella_capture(meta, resolve_items[i])',
        'except Exception: pass',
    ]
    return ''.join(t + ln + eol for ln in raw)


def _pick_block(eol):
    """Before Umbrella decides between its list and its autoplay: when the
    list was not asked for by name (force_selection) and the viewer chose the
    option, the remembered source is resolved; if it plays, Umbrella goes
    straight on to the player, and if it does not the list opens as usual."""
    t = '\t' * 4
    raw = [
        PICK_MARKER + ' -- the viewer\'s option: play the source this title played last',
        'try:',
        "\tif not preference and not force_selection and select == '0':",
        '\t\timport sys as _ai_s, xbmcvfs as _ai_v',
        "\t\t_ai_p = _ai_v.translatePath('" + _WIZARD_PATCHES + "')",
        '\t\tif _ai_p not in _ai_s.path: _ai_s.path.append(_ai_p)',
        '\t\timport pov_source_remember as _ai_m',
        "\t\t_ai_r = _ai_m.umbrella_pick({'tmdb': tmdb, 'season': season, 'episode': episode}, items)",
        '\t\tif _ai_r:',
        '\t\t\t_ai_u = self.sourcesAutoPlay(_ai_r)',
        "\t\t\tif _ai_u and _ai_u != 'close://':",
        "\t\t\t\turl, preference = _ai_u, {'povil_remembered': True}",
        '\t\t\t\t_ai_m.umbrella_published(_ai_r[0], self.url)',
        'except Exception: pass',
    ]
    return ''.join(t + ln + eol for ln in raw)


def ensure_source_name_published():
    """Make Umbrella publish the picked source's release name + URL, the way
    POV does, so subtitle matching works for opaque CDN links too. Returns a
    short status string; never raises."""
    path = _sources_path()
    if not path:
        return 'not_installed'
    try:
        # newline='' or Python's universal-newline translation strips every
        # \r on the way in, while the write below is raw -- so patching a
        # CRLF copy of this file would rewrite the WHOLE file as LF, not just
        # the inserted lines. sources.py ships LF today, but the Umbrella pack
        # this build installs already ships two of its siblings as CRLF, and
        # an Umbrella self-update can flip it either way.
        with open(path, 'r', encoding='utf-8', newline='') as f:
            original = f.read()
    except Exception as e:
        _log('read failed: {0}'.format(e), 'WARNING')
        return 'read_failed'
    if MARKER in original and PICK_MARKER in original:
        return 'unchanged'
    eol = '\r\n' if '\r\n' in original[:4096] else '\n'
    content = _PICK_REVERT_RE.sub('', _REVERT_RE.sub('', original))
    anchor = _ANCHOR if eol == '\n' else _ANCHOR.replace('\n', eol)
    n = content.count(anchor)
    if n != 1:
        _log('playItem resolved-source anchor found {0} time(s), need 1 -- '
             'Umbrella restructured; leaving the file alone'.format(n),
             'WARNING')
        return 'unmatched'
    new_content = content.replace(anchor, anchor + _block(eol), 1)
    # The option's own block: left out, with a line in the log, when Umbrella's
    # play() no longer has the line it stands before -- the name block above
    # (subtitle matching) must not wait for it.
    pick_anchor = _PICK_ANCHOR if eol == '\n' else _PICK_ANCHOR.replace('\n', eol)
    if new_content.count(pick_anchor) == 1 and 'force_selection' in new_content:
        new_content = new_content.replace(pick_anchor, _pick_block(eol) + pick_anchor, 1)
    else:
        _log('play() list-or-autoplay line found {0} time(s), need 1 -- the '
             '"play the last source" option stays out of Umbrella'.format(
                 new_content.count(pick_anchor)), 'WARNING')
    if new_content == original:
        # (the option's block has no place in this Umbrella, and the name block
        # is already the current one: nothing to write at every start)
        return 'unchanged'
    try:
        compile(new_content, path, 'exec')
    except SyntaxError as e:
        _log('patched content would not compile -- skipping ({0})'.format(e),
             'WARNING')
        return 'compile_failed'
    tmp = path + '.aitmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(new_content)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        _log('write failed: {0}'.format(e), 'WARNING')
        return 'write_failed'
    _log('Umbrella now publishes the picked release name for subtitle matching')
    return 'patched'


CONTROL_REL_PATH = 'resources/lib/modules/control.py'
TEXTS_MARKER = '# AI_SUBS_UMBRELLA_TEXTS_v1'
_TEXTS_END = '# AI_SUBS_UMBRELLA_TEXTS end'
_TEXTS_ANCHOR_RE = re.compile(
    r'^getLangString = [^\r\n]*getLocalizedString[ \t]*\r?\n', re.MULTILINE)
_TEXTS_REVERT_RE = re.compile(
    r'^# AI_SUBS_UMBRELLA_TEXTS_v\d+.*?^' + _TEXTS_END + r'[ \t]*\r?\n'
    r'|^\t\tif not settings_have_names\(\)[^\r\n]*\r?\n',
    re.DOTALL | re.MULTILINE)
_SETTINGS_ANCHOR_RE = re.compile(
    r'^def openSettings\([^\r\n]*\r?\n\ttry:\r?\n(?:\t\thide\(\)\r?\n)?',
    re.MULTILINE)
_TEXTS_BLOCK = TEXTS_MARKER + r""" -- a text that Kodi does not know yet
# Kodi reads them when it starts. Until then those of an Umbrella that came, or changed, while Kodi is open are empty.
def getLangString(ident, ask=getLangString, texts={}):
	text = ask(ident)
	if text: return text
	if not texts:
		import json, os, re		# nothing of the file's own: it differs from version to version
		found, folder = {0: ''}, xbmcaddon.Addon().getAddonInfo('path')
		try: language = json.loads(xbmc.executeJSONRPC('{"jsonrpc": "2.0", "id": 1, "method": "Settings.GetSettingValue", "params": {"setting": "locale.language"}}'))['result']['value']
		except Exception: language = ''
		for name in (language, 'resource.language.en_gb'):
			try:
				with open(os.path.join(folder, 'resources', 'language', name, 'strings.po'), encoding='utf-8') as po: lines = po.read()
			except Exception: continue
			for number, english, words in re.findall(r'^msgctxt "#(\d+)"\s*^msgid ((?:".*"\s*)+)(?:^msgstr[ \t]*((?:".*"\s*)*))?', lines, re.M):
				english, words = (''.join(re.findall(r'"(.*)"', part)) for part in (english, words))
				if name.endswith('en_gb'): words = words or english
				if words: found.setdefault(int(number), words.replace('\\n', '\n').replace('\\"', '"'))
		texts.update(found)		# all at once: other threads ask too
	return texts.get(ident, '')

def settings_have_names():
	# Kodi's own window: it takes the names from Kodi and from nowhere else.
	if xbmcaddon.Addon().getLocalizedString(32001) or not getLangString(32001): return True
	if xbmcgui.Dialog().yesno('Umbrella', 'כדי להיכנס להגדרות של אמברלה צריך לסגור את קודי ולפתוח אותו שוב, פעם אחת בלבד.\nלסגור עכשיו?', nolabel='אחר כך', yeslabel='לסגור עכשיו'): xbmc.executebuiltin('Quit')
	return False
""" + _TEXTS_END + '\n'


def ensure_texts():
    """Umbrella finds its texts in its own files while Kodi has none for it.
    Returns a short status string; never raises."""
    path = _sources_path(CONTROL_REL_PATH)
    if not path:
        return 'not_installed'
    try:
        with open(path, 'r', encoding='utf-8', newline='') as f:
            original = f.read()
        content = _TEXTS_REVERT_RE.sub('', original)
        anchors = _TEXTS_ANCHOR_RE.findall(content)
        if len(anchors) != 1:
            _log('control.py asks Kodi for its texts at {0} place(s), need 1 '
                 '-- leaving the file alone'.format(len(anchors)), 'WARNING')
            return 'unmatched'
        eol = '\r\n' if anchors[0].endswith('\r\n') else '\n'
        content = content.replace(
            anchors[0], anchors[0] + _TEXTS_BLOCK.replace('\n', eol), 1)
        doors = _SETTINGS_ANCHOR_RE.findall(content)
        if len(doors) == 1:
            content = content.replace(
                doors[0], doors[0] + '\t\tif not settings_have_names(): return'
                '  ' + TEXTS_MARKER + eol, 1)
        else:
            _log('openSettings() found {0} time(s), need 1 -- its settings '
                 'open with wrong names until Kodi starts again'.format(
                     len(doors)), 'WARNING')
        if content == original:
            return 'unchanged'
        compile(content, path, 'exec')
        with open(path + '.aitmp', 'w', encoding='utf-8', newline='') as f:
            f.write(content)
        os.replace(path + '.aitmp', path)
    except Exception as e:
        _log('Umbrella\'s texts: {0!r}'.format(e), 'WARNING')
        try:
            os.remove(path + '.aitmp')
        except OSError:
            pass
        return 'failed'
    return 'patched'


def _personal_order_source(source, filename):
    """Scope each anchor to its real function, and validate before any write."""
    import ast
    marker = '# POVIL_PERSONAL_ORDER_v1'
    if marker in source: return source
    tree = ast.parse(source)
    lines = source.splitlines(True)
    eol = '\r\n' if '\r\n' in source[:4096] else '\n'
    edits = []
    def insert(name, anchor, hook, after=False):
        nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
        if len(nodes) != 1: raise ValueError('ambiguous list function: ' + name)
        node = nodes[0]
        found = [i for i in range(node.lineno - 1, node.end_lineno) if anchor in lines[i]]
        if len(found) != 1: raise ValueError('changed list anchor: ' + name)
        i = found[0] + int(after)
        edits.append((i, hook.replace('\n', eol)))
    if filename in ('movies.py', 'tvshows.py'):
        media = 'movies' if filename == 'movies.py' else 'shows'
        # Both direct directory calls and create_directory=False widget calls.
        for function, fetch, setting in (
                ('traktWatchlist', "self.list = traktsync.fetch_watch_list(", media + '.watchlist'),
                ('traktCollection', "self.list = traktsync.fetch_collection(", media + '.collection'),
                ('get_mdbuser_watchlist', 'self.list = cache.get(mdblist.get_user_watchlist,', media + '.watchlist'),
                ('get_mdbuser_collection', 'self.list = cache.get(mdblist.get_user_collection,', media + '.watchlist')):
            insert(function, fetch, "\t\t\tif _povil_order: _povil_order.umbrella_personal_sort(self, %r, getSetting)\n" % setting, True)
        insert('trakt_userList', 'self.sort() # sort before local pagination',
               "\t\tif _povil_order: _povil_order.umbrella_personal_sort(self, %r, getSetting, url)\n" % media)
        insert('mbd_user_lists', 'list_url = self.mbdlist_list_items % (list_id)',
               "\t\t\t\tif _povil_order: list_url += '&povil_personal=1'\n", True)
        insert('mdb_list_items', 'q = dict(parse_qsl(urlsplit(url).query))',
               "\t\tif _povil_order: url = _povil_order.personal_mdbl_url(url, getSetting('sort.%s.type') in ('', '0'))\n" % media)
    elif filename == 'favourites.py':
        nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'getFavourites']
        if len(nodes) != 1: raise ValueError('changed local favourites')
        node = nodes[0]
        found = [i for i in range(node.lineno - 1, node.end_lineno) if 'SELECT * FROM %s' in lines[i]]
        if len(found) != 1: raise ValueError('changed local favourites query')
        i = found[0]
        lines[i] = lines[i].replace('SELECT * FROM %s', 'SELECT * FROM %s ORDER BY rowid DESC')
    for i, hook in sorted(edits, reverse=True): lines.insert(i, hook)
    # Imports in a host must never depend on resources.lib from another addon:
    # the top-level resources package already belongs to Umbrella here.
    import_at = next((n.lineno - 1 for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))), None)
    if import_at is None: raise ValueError('missing host imports')
    block = (marker + '\ntry:\n'
             '    import sys, xbmcvfs\n'
             "    _povil_path = xbmcvfs.translatePath('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches/')\n"
             '    if _povil_path not in sys.path: sys.path.append(_povil_path)\n'
             '    import pov_mdblist_patch_logic as _povil_order\n'
             "    if not all(hasattr(_povil_order, name) for name in ('personal_mdbl_url', 'umbrella_personal_sort')): _povil_order = None\n"
             'except Exception: _povil_order = None\n')
    lines.insert(import_at, block.replace('\n', eol))
    result = ''.join(lines)
    compile(result, filename, 'exec')
    return result


def ensure_personal_list_order():
    """Newest-first personal lists and local favourites, without startup API calls."""
    if xbmcvfs is None: return 'not_installed'
    base = xbmcvfs.translatePath('special://home/addons/plugin.video.umbrella/resources/lib/')
    if not os.path.isdir(base): return 'not_installed'
    changes = []
    try:
        for relative in ('menus/movies.py', 'menus/tvshows.py', 'modules/favourites.py'):
            path = os.path.join(base, *relative.split('/'))
            with open(path, encoding='utf-8', newline='') as f: original = f.read()
            result = _personal_order_source(original, relative.split('/')[-1])
            if result != original: changes.append((path, result))
    except (OSError, ValueError, SyntaxError) as e:
        _log('personal list order skipped: ' + str(e), 'WARNING')
        return 'unmatched'
    for path, content in changes:
        tmp = path + '.aitmp'
        try:
            with open(tmp, 'w', encoding='utf-8', newline='') as f: f.write(content)
            os.replace(tmp, path)
        except OSError:
            try: os.remove(tmp)
            except OSError: pass
            return 'write_failed'
    return 'patched' if changes else 'unchanged'
