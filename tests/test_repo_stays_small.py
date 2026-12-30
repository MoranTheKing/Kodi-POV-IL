"""The repository stays small (the owner, 17 Nov 2026: "never again hundreds of unused files and 4 GB of old
versions").

It had grown to 3.9 GB and 4,729 files: every packaged version ever published was still in dist/ and repo/zips,
and every update note had left its pointer file behind. This test runs in CI with every build and before every
push, so a superseded package, a second packaged version or a forgotten pointer file fails the build instead of
piling up. A new package is added HERE on purpose, with the reason it has to be in the repository.
"""
import importlib.util
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = r'\d+(?:\.\d+)*'
# Every package the repository may hold, and why it is here and not only in a release.
PACKAGES = (
    # what the platform packages and the Wizard fetch by this exact path
    r'dist/Kodi-POV-IL-(?:AF3-deps|AF3-fonts|AF3-skin|AF3-studios|AcctMgr|Umbrella)-pack\.zip',
    r'dist/Kodi-POV-IL-platform-deps\.zip',      # the app's bootstrap modules (build-apk.yml)
    r'wizard-new/plugin\.program\.kodipovilwizard-latest\.zip',  # the Pages fallback
    r'plugin\.program\.kodipovilwizard/resources/bootstrap/config\.zip',
    # MoranSubs' own Telegram libraries (telethon, pyaes, pyasn1, rsa) as ONE zip it imports from: 198 files would
    # take the repository past its file count (tools/build_telethon_bundle.py; a viewer, 6 Dec 2026)
    r'service\.subtitles\.kodipovilai/resources/lib/vendor/telethon_bundle\.zip',
    # the standalone MoranSubs channel: the repository add-on, and ONE packaged version (+ its "latest" copy)
    r'repo/repository\.kodipovilai-1\.0\.0\.zip',
    r'repo/zips/repository\.kodipovilai/repository\.kodipovilai-1\.0\.0\.zip',
    r'dist/service\.subtitles\.kodipovilai-latest\.zip',
    r'dist/service\.subtitles\.kodipovilai-' + VERSION + r'\.zip',
    r'repo/zips/service\.subtitles\.kodipovilai/service\.subtitles\.kodipovilai-' + VERSION + r'\.zip',
    # the older looks of Onyx, each one press away: as files they are 9.5 MB and more, and most viewers never open them
    # (scripts/look60.py reads them; tests/onyx_looks.py opens them)
    r'skin\.povil\.onyx/looks/(?:onyx4|onyx3|classic)\.zip',
)
# Measured on 17 Nov 2026: 3,365 files, 420.6 MB (302 MB of it the packs above). Room for ordinary growth only.
# Unified Onyx replaces 325 legacy files with 425 and removes the optional tree.
# (25 Dec 2026: 3,803 -- the stage of Onyx 4.0 brought nine files of tests and one of the Wizard)
# (27 Dec 2026: 3,852 -- the Kodi 22 app brought 18: six of the Wizard, three of Onyx, four tests, its workflow and tools/kodi22)
# (30 Dec 2026: 3,899 -- the move to Kodi 22 and the cures after it brought 47 since: 18 tests, twelve modules of the Wizard,
# four of MoranSubs, its tools, pages and trial on GitHub. A stray empty file went.)
MAX_FILES = 3950
# The on-demand chart adds exactly one layout, one dialog and its offline data
# reader. Keep the original ceiling for every other file and the same total MB.
ONYX_WEEKLY_FILES = {
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxWeekly31.xml',
    'skin.povil.onyx/scripts/week_data31.py',
    'skin.povil.onyx/scripts/weekly31.py',
}
# Personal schedule, loaded only on demand. No new media, daemon or archive.
# Account for only the three named sources, within the existing 13 MB skin cap.
ONYX_CALENDAR_FILES = {
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxCalendar40.xml',
    'skin.povil.onyx/scripts/lineup40.py',
    'skin.povil.onyx/scripts/plan40.py',
}
ONYX_ARRIVAL_FILES = {
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxArrivals41.xml',
    'skin.povil.onyx/scripts/arrivals41.py',
    'skin.povil.onyx/scripts/fresh42.py',
}
ONYX_HOME_FILES = {
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxBoard43.xml',
    'skin.povil.onyx/scripts/board43.py',
    'skin.povil.onyx/scripts/engine43.py',
    'skin.povil.onyx/scripts/evenings44.py',
    'skin.povil.onyx/scripts/evidence43.py',
    'skin.povil.onyx/scripts/expand43.py',
    'skin.povil.onyx/scripts/lens43.py',
    'skin.povil.onyx/scripts/motion44.py',
    'skin.povil.onyx/scripts/rooms43.py',
}
# On-demand cinema UI and a compact catalog of IDs and localized metadata.
# Keep the skin's aggregate limit unchanged and count only these new sources separately.
ONYX_CINEMA_FILES = {
    'skin.povil.onyx/scripts/cinema51.py',
    'skin.povil.onyx/scripts/memory51.py',
    'skin.povil.onyx/scripts/journeys51.json',
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxCinema51.xml',
}
# Onyx 3.0, the living look (the owner, 22 Dec 2026: it replaces the look before it, and going back has to be one
# press). Three parts, each with a ceiling of its own, so everything else keeps the ceilings it had:
# the look before it, only the files that differ (test_onyx_living.py fails on one kept twice for nothing) ...
ONYX_CLASSIC, ONYX_CLASSIC_MAX = 'skin.povil.onyx/looks/classic.zip', (1, 1.3)
# ... the pictures the hall is drawn with (its numerals are 60 of them) ...
ONYX_LIVING, ONYX_LIVING_MAX = 'skin.povil.onyx/media/povil/living/', (125, 4.5)
# ... and its own windows and scripts.
ONYX_LIVING_FILES = {
    'skin.povil.onyx/resources/ChildHome.xml',
    'skin.povil.onyx/resources/guests/plugin.video.pov/contextmenu.xml',
    'skin.povil.onyx/resources/guests/plugin.video.pov/episodes.xml',
    'skin.povil.onyx/resources/guests/plugin.video.pov/progress_media.xml',
    'skin.povil.onyx/resources/guests/plugin.video.pov/sources_info.xml',
    'skin.povil.onyx/resources/guests/plugin.video.pov/sources_results.xml',
    'skin.povil.onyx/resources/guests/plugin.video.umbrella/playnext.xml',
    'skin.povil.onyx/resources/guests/plugin.video.umbrella/playnext_stillwatching.xml',
    'skin.povil.onyx/resources/guests/plugin.video.umbrella/skip_intro.xml',
    'skin.povil.onyx/resources/guests/plugin.video.umbrella/source_progress.xml',
    'skin.povil.onyx/resources/guests/plugin.video.umbrella/source_results.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/LivingEnd60.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/LivingPick60.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/LivingRecap60.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/LivingWall60.xml',
    'skin.povil.onyx/scripts/living60.py',
    'skin.povil.onyx/scripts/look60.py',
    'skin.povil.onyx/scripts/ridge60.py',
    'skin.povil.onyx/scripts/story60.py',
    'skin.povil.onyx/scripts/subs60.py',
    'skin.povil.onyx/xml/Custom_LivingGallery.xml',
    'skin.povil.onyx/xml/Custom_LivingSend.xml',
}
ONYX_LIVING_FILES_MAX_MB = 0.75
# The characters step out of the picture (the owner, 24 Dec 2026: the big update of the skin). The look before it ships
# beside it as well, again only the files that differ (both of them packed: see PACKAGES) ...
ONYX_THREE, ONYX_THREE_MAX = 'skin.povil.onyx/looks/onyx3.zip', (1, 1.6)
# ... the drawings of the stage, with the outlines of the most watched films and the line of every known one ...
ONYX_STAGE, ONYX_STAGE_MAX = 'skin.povil.onyx/media/povil/deep/', (320, 7)
ONYX_PLACES, ONYX_PLACES_MAX = 'skin.povil.onyx/media/povil/inf/', (24, 0.5)
# ... and its own windows and scripts.
ONYX_STAGE_FILES = {
    'skin.povil.onyx/resources/skins/Default/1080i/DeepHello62.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfDive.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfDuel.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfEnd.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfGuess.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfMosaic.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfPuzzle.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/InfRest.xml',
    'skin.povil.onyx/scripts/cams.json',
    'skin.povil.onyx/scripts/cut62.py',
    'skin.povil.onyx/scripts/deep62.py',
    'skin.povil.onyx/scripts/guess62.json',
    'skin.povil.onyx/scripts/hello62.py',
    'skin.povil.onyx/scripts/inf61.py',
    'skin.povil.onyx/scripts/inf62.py',
    'skin.povil.onyx/scripts/later62.py',
    'skin.povil.onyx/scripts/letters.json',
    'skin.povil.onyx/scripts/open62.py',
    'skin.povil.onyx/scripts/wall62.py',
    'skin.povil.onyx/scripts/ask62.py',
    'skin.povil.onyx/scripts/dive62.py',
    'skin.povil.onyx/scripts/tv62.py',
    'skin.povil.onyx/scripts/wait62.py',
    'skin.povil.onyx/xml/Custom_LivingSafe.xml',
    'skin.povil.onyx/resources/login/ProfileLogin.xml',
    'skin.povil.onyx/resources/guests/service.subtitles.kodipovilai/script.moransubs.chooser.xml',
}
ONYX_STAGE_FILES_MAX_MB = 1.25
# Onyx 4.0.2 (25 Dec 2026): "subtitle settings" in every player, a button a viewer asked for on live channels: its picture,
# plain and chosen, in the family of the others (tools/skin_onyx/gen_icons.py draws it).
ONYX_BUTTON_FILES = {
    'skin.povil.onyx/media/povil/osd/subset_fo.png',
    'skin.povil.onyx/media/povil/osd/subset_nf.png',
}
# Onyx 5.0, the giants (the owner, 26 Dec 2026: another design altogether). The look before it ships beside it as well, only
# the files that differ, its pictures of the most watched films among them (test_onyx5_home.py fails on one kept twice) ...
ONYX_FOUR, ONYX_FOUR_MAX = 'skin.povil.onyx/looks/onyx4.zip', (1, 6.5)
# ... the drawings of its world: the letters' light, the floor, the ways, the numerals and rings, and a figure with a sky of
# its own for whatever is no film (a channel, the radio, a genre, a toy of the children's room) ...
ONYX_GIANTS, ONYX_GIANTS_MAX = 'skin.povil.onyx/media/povil/five/', (400, 16.5)
# ... what the device itself draws a person, a name and a tower with ...
ONYX_KIT, ONYX_KIT_MAX = 'skin.povil.onyx/scripts/kit/', (24, 1.75)
# ... the pictures of the tiles of the settings row, plain and chosen ...
ONYX_TILES, ONYX_TILES_MAX = 'skin.povil.onyx/media/povil/osd/pw_', (40, 0.75)
# ... and its own windows and scripts.
# (... the two sounds: the opening, and a name that comes to stand ...)
ONYX_SOUNDS, ONYX_SOUNDS_MAX = 'skin.povil.onyx/sounds/onyx/', (2, 1.1)
ONYX_FIVE_FILES = {
    'skin.povil.onyx/extras/none.xsp',              # (a list with nothing in it: Kodi keeps the items of a row whose address becomes empty)
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxHello5.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxMore5.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxNight5.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxNow5.xml',
    'skin.povil.onyx/resources/skins/Default/1080i/OnyxStuck5.xml',
    'skin.povil.onyx/scripts/draw5.py',
    'skin.povil.onyx/scripts/five5.py',
    'skin.povil.onyx/scripts/five_about.py',
    'skin.povil.onyx/scripts/hello5.py',
    'skin.povil.onyx/scripts/more5.py',
    'skin.povil.onyx/scripts/night5.py',
    'skin.povil.onyx/scripts/now5.py',
    'skin.povil.onyx/scripts/out5.py',
    'skin.povil.onyx/scripts/stuck5.py',
}
# 27 Dec 2026, Kodi 22: the build may be inside the app itself. Where an add-on is (povil_place.py, the Wizard's file, for the
# skin's own scripts and for the menu's copy of the Wizard's), and the Wizard's script from the copy that is used.
ONYX_PLACE_FILES = {
    'skin.povil.onyx/scripts/povil_place.py',
    'skin.povil.onyx/scripts/povil_wizard.py',
    'skin.povil.onyx/scripts/povil_menu/resources/libs/patches/povil_place.py',
}
# 28 Dec 2026, the quick start: the script that is awake before the home is there (its row, its chores, its two living scripts),
# and the window without a picture that holds Kodi's other services back until the first row stands. (And the picture of the home
# that the next start shows first: 16 KB before it.)
ONYX_START_FILES = {
    'skin.povil.onyx/scripts/wake12.py',
    'skin.povil.onyx/xml/Custom_1186_First.xml',
}
ONYX_FIVE_FILES_MAX_MB = 0.5
ONYX_MAX_FILES = 425
ONYX_MAX_MB = 19.5              # 13 before 3.0, 14.5 before the stage, 16.5 before the giants: every window stands on their floor,
                                # each name a second time for two lines, and the parts are drawn in the window itself (18.6)
MAX_TOTAL_MB = 450
MAX_FILE_MB = 72


def tracked():
    try:
        out = subprocess.run(['git', 'ls-files', '-z'], cwd=str(ROOT), capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    # every path git tracks: CI rebuilds dist/ before the tests run, so a tracked file may be absent from the
    # folder there -- what counts is what the repository holds, not what a build left on disk
    return [name for name in out.decode('utf-8').split('\0') if name]


class RepositoryStaysSmallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = tracked()
        if cls.files is None:
            raise unittest.SkipTest('not a git checkout')

    def test_every_package_in_the_repository_is_one_it_needs(self):
        packages = [f for f in self.files if f.lower().endswith(('.zip', '.apk', '.ipk', '.exe', '.7z', '.rar'))]
        strangers = [f for f in packages if not any(re.fullmatch(pattern, f) for pattern in PACKAGES)]
        self.assertEqual(strangers, [], 'a package that belongs in a release, not in git: every copy stays in the '
                                        'history for good. Remove it, or name it in PACKAGES with the reason')

    def test_one_packaged_moransubs_version_and_no_older_one(self):
        """A new standalone version is published in the same commit that removes the one before it."""
        for folder, pattern in (('dist', r'dist/service\.subtitles\.kodipovilai-(%s)\.zip' % VERSION),
                                ('repo/zips', r'repo/zips/service\.subtitles\.kodipovilai/'
                                              r'service\.subtitles\.kodipovilai-(%s)\.zip' % VERSION)):
            versions = [m.group(1) for m in (re.fullmatch(pattern, f) for f in self.files) if m]
            self.assertLessEqual(len(versions), 1, '%s holds more than one packaged version: %s' % (folder, versions))
        dist = [f for f in self.files if re.fullmatch(r'dist/service\.subtitles\.kodipovilai-(%s)\.zip' % VERSION, f)]
        repo = [f for f in self.files if re.fullmatch(
            r'repo/zips/service\.subtitles\.kodipovilai/service\.subtitles\.kodipovilai-(%s)\.zip' % VERSION, f)]
        self.assertEqual([os.path.basename(f) for f in dist], [os.path.basename(f) for f in repo])

    def test_the_old_wizard_and_its_build_are_gone_for_good(self):
        """The owner, 21 Nov 2026: the old Wizard (0.1.x) carried a skin removed from the build, and nobody is
        to have it. Its packages, its source, its Kodi source page and the old build it installed left GitHub;
        build.txt, which a device still on it reads, offers nothing to download, only a note."""
        old = [f for f in self.files if f.startswith(('wizard/source/', 'wizard/release_manifests/',
                                                     'wizard/assets/build_versions/'))
               or f in ('wizard/index.html', 'addons/service.subtitles.kodipovilai/resources/staged_wizard.zip')
               or re.fullmatch(r'(?:dist|wizard)/plugin\.program\.kodipovilwizard-.*\.zip', f)
               or re.fullmatch(r'dist/Kodi-POV-IL-FENtastic-.*\.zip', f)]
        self.assertEqual(old, [])
        build = (ROOT / 'wizard/assets/build.txt').read_text(encoding='utf-8')
        self.assertNotIn('plugin.program.kodipovilwizard', build)
        for field in ('url', 'minor', 'gui', 'zip'):
            self.assertNotRegex(build, r'(?m)^%s="https://(?!.*/build_menu_screenshots/)' % field)

    def test_the_whole_tree_stays_within_its_size(self):
        sizes = {f: (ROOT / f).stat().st_size for f in self.files if (ROOT / f).is_file()}
        total = sum(sizes.values()) / 1048576.0
        living = {f for f in self.files if f.startswith((ONYX_CLASSIC, ONYX_LIVING, ONYX_THREE, ONYX_STAGE, ONYX_PLACES,
                                                              ONYX_FOUR, ONYX_GIANTS, ONYX_KIT, ONYX_TILES, ONYX_SOUNDS))}
        living |= ONYX_LIVING_FILES | ONYX_STAGE_FILES | ONYX_FIVE_FILES
        onyx = [f for f in self.files if f.startswith('skin.povil.onyx/') and f not in living]
        self.assertLessEqual(len(set(onyx) - ONYX_WEEKLY_FILES - ONYX_CALENDAR_FILES - ONYX_ARRIVAL_FILES - ONYX_HOME_FILES - ONYX_CINEMA_FILES - ONYX_BUTTON_FILES - ONYX_PLACE_FILES - ONYX_START_FILES), ONYX_MAX_FILES, 'Onyx source files')
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_CINEMA_FILES), 332 * 1024)      # (232 before its window stood on the stage)
        self.assertLessEqual(sum(sizes.get(f, 0) for f in ONYX_HOME_FILES), 240 * 1024)
        # (3.0: the ranking's first places stand on pillars, each drawn in the window itself; 5.0: these windows stand on
        # the floor of the giants, with its light, its crowd and its names, each drawn in the window itself: 124, 80 and 48 before)
        self.assertLessEqual(sum(sizes.get(f, 0) for f in ONYX_WEEKLY_FILES), 190 * 1024)
        self.assertLessEqual(sum(sizes.get(f, 0) for f in ONYX_CALENDAR_FILES), 140 * 1024)
        self.assertLessEqual(sum(sizes.get(f, 0) for f in ONYX_ARRIVAL_FILES), 92 * 1024)
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_BUTTON_FILES), 20 * 1024)      # (12 before the buttons were coins of gold)
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_START_FILES), 28 * 1024)
        self.assertLessEqual(sum(sizes.get(f, 0) for f in onyx), ONYX_MAX_MB * 1048576)
        for folder, (count, megabytes) in ((ONYX_CLASSIC, ONYX_CLASSIC_MAX), (ONYX_LIVING, ONYX_LIVING_MAX), (ONYX_THREE, ONYX_THREE_MAX),
                                           (ONYX_STAGE, ONYX_STAGE_MAX), (ONYX_PLACES, ONYX_PLACES_MAX),
                                           (ONYX_FOUR, ONYX_FOUR_MAX), (ONYX_GIANTS, ONYX_GIANTS_MAX), (ONYX_KIT, ONYX_KIT_MAX),
                                           (ONYX_TILES, ONYX_TILES_MAX), (ONYX_SOUNDS, ONYX_SOUNDS_MAX)):
            part = [f for f in self.files if f.startswith(folder)]
            self.assertLessEqual(len(part), count, folder)
            self.assertLessEqual(sum(sizes.get(f, 0) for f in part), megabytes * 1048576, folder)
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_LIVING_FILES), ONYX_LIVING_FILES_MAX_MB * 1048576)
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_STAGE_FILES), ONYX_STAGE_FILES_MAX_MB * 1048576)
        self.assertLessEqual(sum((ROOT / f).stat().st_size for f in ONYX_FIVE_FILES), ONYX_FIVE_FILES_MAX_MB * 1048576)
        self.assertLessEqual(len([f for f in self.files if f not in living]), MAX_FILES)
        self.assertLessEqual(total, MAX_TOTAL_MB, 'tracked megabytes: was 420.6 after the clean-up')
        big = {f: round(size / 1048576.0, 1) for f, size in sizes.items() if size > MAX_FILE_MB * 1048576}
        self.assertEqual(big, {})

    def test_nothing_built_or_cached_is_tracked(self):
        junk = [f for f in self.files if '/__pycache__/' in '/' + f or f.endswith(('.pyc', '.pyo', '.log', '.tmp', '.bak'))
                or os.path.basename(f) in ('Thumbs.db', '.DS_Store')]
        self.assertEqual(junk, [])


class ReleasePruningTests(unittest.TestCase):
    """The rolling release drops what the new manifest superseded (.github/scripts/prune_release_assets.py)."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('prune_release_assets', ROOT / '.github/scripts/prune_release_assets.py')
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    @staticmethod
    def manifest(**versions):
        link = 'https://github.com/o/r/releases/download/addons-latest/'
        return {'addons': {name: {'zip': link + '%s-%s.zip' % (name, version)} for name, version in versions.items()},
                'config': {'zip': link + 'config-2.0.12.zip'},
                'pov_host_migration': {'mirror': link + 'official-plugin.video.pov-6.11.03.zip'}}

    def test_only_older_versions_of_what_the_manifests_name_are_removed(self):
        current = self.manifest(**{'plugin.program.kodipovilwizard': '0.5.3', 'skin.povil.onyx': '1.0.13',
                                   'plugin.program.orderfavourites-hebrew': '1.4.13', 'script.fentastic.helper': '0.6.21'})
        previous = self.manifest(**{'plugin.program.kodipovilwizard': '0.5.2', 'skin.povil.onyx': '1.0.12',
                                    'plugin.program.orderfavourites-hebrew': '1.4.13', 'script.fentastic.helper': '0.6.21'})
        assets = ['config-2.0.12.zip', 'official-plugin.video.pov-6.11.03.zip', 'official-plugin.video.pov-6.10.22.zip',
                  'plugin.program.kodipovilwizard-0.5.0.zip', 'plugin.program.kodipovilwizard-0.5.2.zip',
                  'plugin.program.kodipovilwizard-0.5.3.zip', 'plugin.program.kodipovilwizard-latest.zip',
                  'plugin.program.orderfavourites-hebrew-1.4.12.zip', 'plugin.program.orderfavourites-hebrew-1.4.13.zip',
                  'script.fentastic.helper-0.6.20a.zip', 'script.fentastic.helper-0.6.21.zip',
                  'skin.povil.onyx-1.0.11.zip', 'skin.povil.onyx-1.0.12.zip', 'skin.povil.onyx-1.0.13.zip',
                  'repository.otaku-1.0.zip', 'notes.txt']
        delete, keep, unknown = self.m.plan(assets, current, previous)
        self.assertEqual(delete, ['official-plugin.video.pov-6.10.22.zip', 'plugin.program.kodipovilwizard-0.5.0.zip',
                                  'plugin.program.orderfavourites-hebrew-1.4.12.zip', 'script.fentastic.helper-0.6.20a.zip',
                                  'skin.povil.onyx-1.0.11.zip'])
        self.assertIn('plugin.program.kodipovilwizard-0.5.2.zip', keep, 'the manifest before: devices may still be reading it')
        self.assertIn('plugin.program.kodipovilwizard-latest.zip', keep)
        self.assertEqual(unknown, ['notes.txt', 'repository.otaku-1.0.zip'], 'not named by a manifest: left for a person')

    def run_main(self, current, previous, assets, *extra):
        import contextlib
        import io
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as raw:
            paths = {}
            for name, value in (('m', current), ('p', previous)):
                paths[name] = os.path.join(raw, name + '.json')
                with open(paths[name], 'w', encoding='utf-8') as out:
                    out.write(value if isinstance(value, str) else json.dumps(value))
            paths['a'] = os.path.join(raw, 'assets.txt')
            with open(paths['a'], 'w', encoding='utf-8') as out:
                out.write('\n'.join(assets))
            text = io.StringIO()
            ran = []
            real = self.m.subprocess.run
            self.m.subprocess.run = lambda command, **kwargs: ran.append(command) or type('R', (), {'returncode': 0})()
            try:
                with contextlib.redirect_stdout(text):
                    code = self.m.main(['--manifest', paths['m'], '--previous', paths['p'], '--assets', paths['a']] + list(extra))
            finally:
                self.m.subprocess.run = real
        return code, text.getvalue(), ran

    def test_nothing_is_deleted_when_anything_looks_wrong(self):
        good = self.manifest(**{'skin.povil.onyx': '1.0.13'})
        assets = ['config-2.0.12.zip', 'official-plugin.video.pov-6.11.03.zip', 'skin.povil.onyx-1.0.13.zip',
                  'skin.povil.onyx-1.0.11.zip']
        # a manifest that cannot be read, a manifest naming a file the release lacks, an implausibly long list
        for current, previous, listed, extra in (('{broken', good, assets, ()),
                                                 (good, good, assets[:2] + assets[3:], ()),
                                                 (good, good, assets + ['skin.povil.onyx-1.0.%d.zip' % n for n in range(1, 11)],
                                                  ('--max', '5'))):
            code, said, ran = self.run_main(current, previous, listed, '--delete', *extra)
            self.assertEqual((code, ran), (0, []), said)
            self.assertIn('nothing deleted', said)
        code, said, ran = self.run_main(good, good, assets)                   # a dry run names and deletes nothing
        self.assertEqual(ran, [])
        self.assertIn('would delete: skin.povil.onyx-1.0.11.zip', said)
        code, said, ran = self.run_main(good, good, assets, '--delete')
        self.assertEqual(ran, [['gh', 'release', 'delete-asset', 'addons-latest', 'skin.povil.onyx-1.0.11.zip', '--yes']])

    def test_the_build_prunes_after_the_manifest_is_in_place_and_never_fails_on_it(self):
        workflow = (ROOT / '.github/workflows/build-and-release.yml').read_text('utf-8')
        save = workflow.index('cp manifest.json "$RUNNER_TEMP/manifest.previous.json"')
        self.assertLess(save, workflow.index('python .github/scripts/gen_manifest.py'))
        step = workflow.index('- name: Remove superseded packages from the release')
        self.assertGreater(step, workflow.index('- name: Commit manifest.json'))
        self.assertGreater(step, workflow.index('- name: Verify every manifest target exists on release'))
        self.assertIn('continue-on-error: true', workflow[step:step + 200])


if __name__ == '__main__':
    unittest.main()
