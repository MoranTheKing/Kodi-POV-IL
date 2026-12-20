"""The manual POV Extras dialog is independent of Onyx home autoplay."""
import copy
import json
import runpy
import textwrap
import unittest
from pathlib import Path
from unittest.mock import Mock

PATCHES = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches'
choose = runpy.run_path(str(PATCHES / 'pov_extras_trailers.py'))['choose']
HOOKS = {p['id']: p['hook'] for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
HE = 'abcde_12345'
EN = '1234-abcde6'
URL = 'plugin://plugin.video.youtube/play/?video_id='


def video(key, title, lang='he', **other):
    return dict({'key': key, 'site': 'YouTube', 'name': title, 'type': 'Trailer',
                 'iso_639_1': lang, 'published_at': None}, **other)


class ExtrasTrailers(unittest.TestCase):
    def test_unicode_rows_prefer_hebrew_but_play_only_the_exact_selection(self):
        videos = [video(EN, 'OFFICIAL', 'en'), video(HE, 'טריילר רשמי', published_at='2026-01-01'),
                  video(EN, 'duplicate', 'en'), video('abc12345678', 'קטע', type='Clip')]
        original = copy.deepcopy(videos)
        select = Mock(return_value=EN)
        self.assertEqual(choose(videos, 'poster', 'he-IL', select, 'Trailer'), URL + EN)
        self.assertEqual(videos, original)
        keys, kwargs = select.call_args
        self.assertEqual(keys[0], [HE, EN, 'abc12345678'])
        items = json.loads(kwargs['items'])
        self.assertEqual(items[0]['line1'], 'עברית  ·  טריילר רשמי')
        self.assertIn('אנגלית', items[1]['line2'])
        self.assertEqual(items[0]['icon'], 'poster')
        self.assertEqual(kwargs['heading'], 'בחירת טריילר')

    def test_empty_and_link_titles_are_distinct_and_no_markup(self):
        videos = [video(HE, '   '), video(EN, 'https://youtu.be/' + EN),
                  video('12345678901', 'פרק [CR] ראשון\nבקרוב')]
        select = Mock(return_value=None)
        self.assertEqual(choose(videos, '', 'he', select, 'Trailer'), 'canceled')
        names = [r['line1'] for r in json.loads(select.call_args[1]['items'])]
        self.assertTrue(all('טריילר' in n and 'http' not in n for n in names[:2]))
        self.assertNotEqual(names[0], names[1])
        self.assertIn('פרק', names[2])
        self.assertNotIn('[', names[2])
        self.assertNotIn('\n', names[2])

    def test_only_valid_youtube_ids_go_to_youtube(self):
        select = Mock()
        invalid = [None, {}, video(HE, 'other', site='Vimeo'), video(EN + '&a=b', 'bad')]
        self.assertIsNone(choose(invalid, '', 'he', select, 'Trailer'))
        self.assertEqual(choose(invalid + [video(HE, 'טריילר')], '', 'he', select, 'Trailer'), URL + HE)
        select.assert_not_called()

    def test_english_ui_and_cancel(self):
        select = Mock(return_value=None)
        videos = [video(HE, 'טריילר'), video(EN, 'Trailer', 'en')]
        self.assertEqual(choose(videos, '', 'en', select, 'Trailer'), 'canceled')
        self.assertEqual(select.call_args[0][0][0], EN)
        self.assertEqual(select.call_args[1]['heading'], 'Trailer')
        self.assertEqual(json.loads(select.call_args[1]['items'])[1]['line1'], 'טריילר')

    def test_no_videos_keeps_pov_fallback(self):
        hook = textwrap.indent(HOOKS['pov_extras_trailers'], '\t')
        env = {}
        exec('def choice(all_trailers, trailer_url):\n' + hook +
             '\n\tif not all_trailers: return trailer_url\n', env)
        self.assertEqual(env['choice']([], URL + HE), URL + HE)

    def run_player(self, event, playing=False, url=URL + HE):
        # Exercise the actual hooks in the pinned POV player's wait loop.
        hooks = [textwrap.indent(HOOKS['pov_extras_trailer_' + suffix], pad)
                 for suffix, pad in [('failed', '\t\t'), ('timeout', '\t')]]
        player, close, callback = Mock(), Mock(), Mock()
        player.playback_event = event
        player.isPlayingVideo.return_value = playing
        code = ('def play():\n\tfor i in range(50):\n\t\tsleep()\n'
                '\t\tif player.playback_event: break\n' + hooks[0] + hooks[1] +
                '\tif callable(close_action): close_action()\n'
                '\tif player.playback_event is not False and callable(callback): callback()\n')
        env = dict(player=player, url=url, close_action=close, callback=callback, sleep=Mock())
        exec(code, env)
        env['play']()
        return env['sleep'].call_count, close.call_count, callback.call_count

    def test_failed_and_timed_out_stay_in_extras(self):
        self.assertEqual(self.run_player(None), (1, 0, 0))
        self.assertEqual(self.run_player(False), (50, 0, 0))

    def test_success_and_other_players_keep_pov_behavior(self):
        self.assertEqual(self.run_player(True), (1, 1, 1))
        self.assertEqual(self.run_player(False, playing=True), (50, 1, 0))
        self.assertEqual(self.run_player(None, url='file.mp4'), (50, 1, 1))
