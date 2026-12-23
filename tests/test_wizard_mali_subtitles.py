"""Wizard 0.5.102: subtitles that never appear with Kodi 22 on a Mali-4xx chip (Mi Box S; a viewer, 23 Dec 2026).

Kodi 22 draws subtitles at depth -1.0, the very edge of what a chip draws, and that chip family leaves it out. The
Wizard changes one line in the two vertex shaders of Kodi's text, on Android and on that family only.
"""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / 'plugin.program.kodipovilwizard'
SOURCE = ROOT / 'resources/libs/mali_subtitles.py'

HEADER = b'''/*
 *  Copyright (C) 2024 Team Kodi
 *  This file is part of Kodi - https://kodi.tv
 *
 *  SPDX-License-Identifier: GPL-2.0-or-later
 *  See LICENSES/README.md for more information.
 */

#version 100

'''
# Kodi's own (22.0 beta 1, beta 2, RC 1, RC 2 and the Piers branch of 23 Dec 2026: the same bytes)
SIMPLE = HEADER + b'''attribute vec4 m_attrpos;
attribute vec4 m_attrcol;
attribute vec4 m_attrcord0;
attribute vec4 m_attrcord1;
varying vec4 m_cord0;
varying vec4 m_cord1;
varying vec4 m_colour;
uniform mat4 m_matrix;
uniform float m_depth;

void main()
{
  gl_Position = m_matrix * m_attrpos;

  // set rendering depth
  gl_Position.z = m_depth * gl_Position.w;
  m_colour    = m_attrcol;
  m_cord0     = m_attrcord0;
  m_cord1     = m_attrcord1;
}
'''
CLIP = SIMPLE.replace(b'  gl_Position = m_matrix * m_attrpos;\n',
                      b'  vec4 position = m_attrpos;\n'
                      b'  position.xy = clamp(position.xy, m_shaderClip.xy, m_shaderClip.zw);\n'
                      b'  gl_Position = m_matrix * position;\n')
# the viewer's own log, the lines around the name
LOG = ('2026-12-23 12:38:53.436 T:9279     info <general>: GL_VENDOR = ARM\n'
       '2026-12-23 12:38:53.436 T:9279     info <general>: GL_RENDERER = %s\n'
       '2026-12-23 12:38:53.436 T:9279     info <general>: GL_VERSION = OpenGL ES 2.0 4c7e41645\n')


class MaliSubtitlesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.logs = self.home / 'temp'
        self.shaders = self.home / 'assets/system/shaders/GLES/2.0'
        self.logs.mkdir()
        self.shaders.mkdir(parents=True)
        self.android, self.answer, self.screens = True, True, []
        self.true, self.properties, self.waited = {'Window.IsActive(home)', 'System.IdleTime(3)'}, {}, 0
        self.logged, self.asked, self.closed = [], [], []
        self.settings, self.version = {}, '22.0-BETA1 (21.90.801) Git:20260630-4da7a0799e'
        test = self

        xbmc = types.ModuleType('xbmc')
        xbmc.LOGINFO, xbmc.LOGWARNING = 1, 2
        xbmc.getCondVisibility = lambda what: test.android if what == 'System.Platform.Android' else what in test.true

        def wait(seconds):
            """A second passes: the next screen of the story, and Kodi's end after the last one."""
            test.waited += 1
            if not test.screens:
                return True
            test.true, test.properties = test.screens.pop(0)
            return False
        xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=wait)
        xbmc.getInfoLabel = lambda label: test.version if label == 'System.BuildVersion' else ''
        vfs = types.ModuleType('xbmcvfs')
        vfs.translatePath = lambda path: {'special://logpath/': str(test.logs),
                                          'special://xbmc/': str(test.home / 'assets') + os.sep}[path]
        gui = types.ModuleType('xbmcgui')

        def yesno(*args, **kwargs):
            test.asked.append((args, kwargs))
            return test.answer
        gui.Dialog = lambda: types.SimpleNamespace(yesno=yesno)
        gui.Window = lambda number: types.SimpleNamespace(
            getProperty=lambda key: test.properties.get(key, '') if number == 10000 else '')
        common = types.ModuleType('resources.libs.common')
        common.logging = types.SimpleNamespace(log=lambda text, level=None: test.logged.append(text))
        config = types.ModuleType('resources.libs.common.config')
        config.CONFIG = types.SimpleNamespace(get_setting=lambda key: test.settings.get(key, ''),
                                              set_setting=test.settings.__setitem__)
        wizard = types.ModuleType('resources.libs.wizard')
        wizard.Wizard = lambda: types.SimpleNamespace(force_close_kodi_in_5_seconds=test.closed.append)
        patcher = mock.patch.dict(sys.modules, {
            'xbmc': xbmc, 'xbmcvfs': vfs, 'xbmcgui': gui, 'resources': types.ModuleType('resources'),
            'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': common,
            'resources.libs.common.config': config, 'resources.libs.wizard': wizard})
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location('mali_subtitles_under_test', SOURCE)
        self.mali = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mali)

    def kodi22(self, simple=SIMPLE, clip=CLIP, chip='Mali-450 MP'):
        self.shaders.joinpath('gles_shader_simple.vert').write_bytes(simple)
        self.shaders.joinpath('gles_shader_clip.vert').write_bytes(clip)
        self.logs.joinpath('kodi.log').write_text(LOG % chip, encoding='utf-8')

    def files(self):
        return {path.name: path.read_bytes() for path in self.shaders.iterdir()}

    def test_the_viewers_box_gets_both_files_once(self):
        self.kodi22()
        self.assertTrue(self.mali.ensure())
        now = self.files()
        self.assertEqual(sorted(now), ['gles_shader_clip.vert', 'gles_shader_simple.vert'])     # nothing left beside
        for name, was in (('gles_shader_simple.vert', SIMPLE), ('gles_shader_clip.vert', CLIP)):
            lines, before = now[name].split(b'\n'), was.split(b'\n')
            self.assertEqual(len(lines), len(before))
            changed = [(a, b) for a, b in zip(before, lines) if a != b]
            self.assertEqual(changed, [(b'  gl_Position.z = m_depth * gl_Position.w;',
                                        b'  gl_Position.z = 0.99 * m_depth * gl_Position.w; '
                                        b'// WIZARD_MALI_SUBTITLES_v1')])
        self.assertFalse(self.mali.ensure())                                # done: no second write, no question
        self.assertEqual(self.files(), now)

    def test_a_new_kodi_version_gets_it_again(self):
        self.kodi22()
        self.assertTrue(self.mali.ensure())
        self.kodi22()                                                       # Kodi unpacked its own files
        self.assertTrue(self.mali.ensure())
        self.assertIn(b'0.99 * m_depth', self.files()['gles_shader_simple.vert'])

    def test_every_other_chip_and_system_is_left_alone(self):
        for chip in ('Mali-G31', 'Mali-G310', 'Mali-T820', 'Mali-T860', 'Mali-G57 MC2', 'Adreno (TM) 540',
                     'NVIDIA Tegra', 'PowerVR Rogue GE8300', 'Mali-4', 'Mali-4500'):
            self.kodi22(chip=chip)
            self.assertFalse(self.mali.ensure(), chip)
            self.assertEqual(self.files(), {'gles_shader_simple.vert': SIMPLE, 'gles_shader_clip.vert': CLIP}, chip)
        self.android = False
        self.kodi22()
        self.assertFalse(self.mali.ensure())
        self.assertEqual(self.files()['gles_shader_simple.vert'], SIMPLE)
        self.assertEqual(self.logged, [])

    def test_the_family(self):
        for chip in ('Mali-400 MP', 'Mali-450 MP', 'Mali-470 MP', 'Mali450'):
            self.kodi22(chip=chip)
            self.assertEqual(self.mali.chip(str(self.logs)), chip)

    def test_the_chip_is_read_from_this_starts_log(self):
        self.logs.joinpath('kodi.old.log').write_text(LOG % 'Mali-450 MP', encoding='utf-8')
        self.assertEqual(self.mali.chip(str(self.logs)), '')
        self.logs.joinpath('kodi.log').write_text('no graphics lines (log level)\n', encoding='utf-8')
        self.assertEqual(self.mali.chip(str(self.logs)), '')
        self.assertEqual(self.mali.chip(str(self.home / 'nowhere')), '')
        self.assertFalse(self.mali.ensure())

    def test_kodi_21_has_nothing_to_change(self):
        self.logs.joinpath('kodi.log').write_text(LOG % 'Mali-450 MP', encoding='utf-8')
        self.shaders.joinpath('gles_shader.vert').write_bytes(b'void main() {}\n')
        self.assertFalse(self.mali.ensure())
        self.assertEqual(self.files(), {'gles_shader.vert': b'void main() {}\n'})
        self.assertEqual(self.asked, [])

    def test_a_shader_kodi_wrote_otherwise_is_not_touched_and_neither_is_the_other(self):
        for other in (SIMPLE.replace(b'm_depth * gl_Position.w', b'0.999 * m_depth * gl_Position.w'),
                      SIMPLE.replace(b'gl_Position.z = m_depth * gl_Position.w;', b''),
                      SIMPLE + b'// gl_Position.z = m_depth * gl_Position.w;\n', b''):
            self.kodi22(simple=other)
            self.assertFalse(self.mali.ensure())
            self.assertEqual(self.files(), {'gles_shader_simple.vert': other, 'gles_shader_clip.vert': CLIP})

    def test_a_write_that_fails_leaves_kodis_file_whole(self):
        self.kodi22()
        with mock.patch.object(self.mali.os, 'replace', side_effect=OSError('read-only')):
            self.assertFalse(self.mali.ensure())
        self.assertEqual(self.files(), {'gles_shader_simple.vert': SIMPLE, 'gles_shader_clip.vert': CLIP})
        self.assertIn('read-only', self.logged[-1])

    def test_one_file_that_fails_does_not_hide_the_one_that_was_changed(self):
        self.kodi22()
        real = os.replace

        def replace(fresh, path):
            if path.endswith('clip.vert'):
                raise OSError('no space left')
            real(fresh, path)
        with mock.patch.object(self.mali.os, 'replace', replace):
            self.assertTrue(self.mali.ensure())                             # the file of ordinary subtitles is in
        self.assertEqual(self.files(), {'gles_shader_simple.vert': self.mali.patched(SIMPLE)[1],
                                        'gles_shader_clip.vert': CLIP})

    def test_what_a_killed_start_left_is_in_nobodys_way(self):
        self.kodi22()
        self.shaders.joinpath('gles_shader_simple.vert.povil').write_bytes(b'half a sha')
        self.assertTrue(self.mali.ensure())
        self.assertEqual(self.files()['gles_shader_simple.vert'], self.mali.patched(SIMPLE)[1])

    def test_where_the_depth_decides_what_covers_what_nothing_is_changed(self):
        self.kodi22()
        head = ('Contents of special://profile/advancedsettings.xml are...\n<advancedsettings>\n  <gui>\n'
                '    <fronttobackrendering>%s</fronttobackrendering>\n  </gui>\n</advancedsettings>\n')
        self.logs.joinpath('kodi.log').write_text(head % 'true' + LOG % 'Mali-450 MP', encoding='utf-8')
        self.assertFalse(self.mali.ensure())
        self.assertEqual(self.files()['gles_shader_simple.vert'], SIMPLE)
        self.logs.joinpath('kodi.log').write_text(head % 'false' + LOG % 'Mali-450 MP', encoding='utf-8')
        self.assertTrue(self.mali.ensure())

    def test_a_start_cut_between_the_two_files_is_finished_by_the_next(self):
        self.kodi22()
        self.shaders.joinpath('gles_shader_simple.vert').write_bytes(self.mali.patched(SIMPLE)[1])
        self.assertTrue(self.mali.ensure())
        self.assertIn(b'0.99 * m_depth', self.files()['gles_shader_clip.vert'])

    def test_line_ends_are_kept(self):
        self.assertEqual(self.mali.patched(SIMPLE.replace(b'\n', b'\r\n')),
                         ('patched', self.mali.patched(SIMPLE)[1].replace(b'\n', b'\r\n')))

    def test_closing_is_offered_and_only_done_on_yes(self):
        self.assertTrue(self.mali.offer_restart())
        self.assertEqual(len(self.closed), 1)
        self.assertFalse(self.mali.offer_restart())                         # once for this Kodi version
        self.assertEqual((len(self.asked), len(self.closed)), (1, 1))
        self.version, self.answer = '22.0-RC2', False
        self.assertFalse(self.mali.offer_restart())
        self.assertEqual((len(self.asked), len(self.closed)), (2, 1))

    def test_the_trailer_behind_the_home_does_not_keep_the_question_away(self):
        """QA, 23 Dec 2026: with trailers on (the build's default) the question was skipped, and never came again."""
        self.true, self.properties = self.true | {'Player.HasVideo'}, {'povil.tr.on': 'movie-1'}
        self.assertTrue(self.mali.offer_restart())
        self.assertEqual((len(self.asked), self.waited), (1, 0))

    def test_the_trailers_own_mark_is_the_one_asked_for(self):
        trailers = (ROOT / 'resources/libs/trailers.py').read_text(encoding='utf-8')
        self.assertIn("\nASK, ON = 'povil.tr.ask', '%s'\n" % self.mali.TRAILER, trailers)

    def test_it_waits_for_its_moment_and_then_asks(self):
        home, rest, film, over = ('Window.IsActive(home)', 'System.IdleTime(3)', 'Player.HasVideo',
                                  'System.HasActiveModalDialog')
        self.true = {film, rest}                                            # watching, full screen
        self.screens = [({home, rest, film}, {}),                           # home, the film still on
                        ({rest}, {}),                                       # another window
                        ({home, rest, over}, {}),                           # a window over the home
                        ({home}, {}),                                       # pressing
                        ({home, rest}, {})]
        self.assertTrue(self.mali.offer_restart())
        self.assertEqual((len(self.asked), self.waited, self.screens), (1, 5, []))

    def test_kodi_that_ends_while_it_waits_is_not_marked_as_asked(self):
        self.true = {'Player.HasVideo'}
        self.assertFalse(self.mali.offer_restart())
        self.assertEqual((self.asked, self.settings), ([], {}))

    def test_a_box_that_unpacks_kodis_files_at_every_start_is_asked_once(self):
        for _ in range(3):
            self.kodi22()
            if self.mali.ensure():
                self.mali.offer_restart()
        self.assertEqual(len(self.asked), 1)

    def test_start_up_asks_only_after_a_change_and_not_a_child(self):
        text = (ROOT / 'startup.py').read_text(encoding='utf-8')
        start = text.index("# KODI-POV-IL - Kodi 22 shows no subtitles on a Mali-4xx chip")
        repair = text.index("# KODI-POV-IL - Kodi's own settings back at Kodi's defaults")
        offer = text.index("# KODI-POV-IL - the subtitles fix above was made now")
        self.assertLess(start, repair)
        self.assertLess(repair, offer)                                      # it waits: nothing comes after it
        self.assertNotIn('# KODI-POV-IL', text[offer + 1:])
        block = text[start:repair] + text[offer:]
        for build, changed, child, want in (('b', True, None, ['ensure', 'offer']), ('b', False, None, ['ensure']),
                                            ('b', True, {'age': 7}, ['ensure']), ('', True, None, [])):
            calls = []
            module = types.SimpleNamespace(ensure=lambda: calls.append('ensure') or changed,
                                           offer_restart=lambda: calls.append('offer'))
            libs = types.ModuleType('resources.libs')
            libs.mali_subtitles = module
            with mock.patch.dict(sys.modules, {'resources.libs': libs}):
                exec(compile(block, 'startup block', 'exec'), {
                    'CONFIG': types.SimpleNamespace(get_setting=lambda key: build),
                    'profile_age_guard': types.SimpleNamespace(active_policy=lambda: child),
                    'logging': types.SimpleNamespace(log=lambda *a, **k: calls.append('log')),
                    'xbmc': types.SimpleNamespace(LOGWARNING=2)})
            self.assertEqual(calls, want)


if __name__ == '__main__':
    unittest.main()
