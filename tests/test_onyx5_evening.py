"""Onyx 5's features for the evening: one more episode and that's it, night mode, "stuck?", going on at once.

Every test here is a way in which one of them went wrong when it was read by somebody else before the release."""
import json
import pathlib
import tempfile
import unittest

from onyx5_kodi import SKIN, Kodi


@unittest.skipUnless((SKIN / 'scripts/more5.py').exists(), 'the skin here is older than Onyx 5')
class Evening(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.k = Kodi(self.dir.name)

    def tearDown(self):
        self.k.close()
        self.dir.cleanup()

    def ep(self, n, file='', at=0., show='Bluey', num='82728', total=1200., season=1):
        self.k.play(file or 'http://a/%s/%d/%d' % (num, season, n), total, at, content='episodes', show=show, title='part %d' % n, tmdb=num, season=season, episode=n)

    def said(self, n, kids=True):
        m = self.k.script('more5')
        self.k.go(m.keep, n, kids)
        self.k.run(.3)
        return m

    def left(self):
        return self.k.strings.get('More5', '')[:2]

    def night(self):
        return self.k.window('Night5')


class More(Evening):
    """One more episode and that's it."""

    def test_the_last_one_ends_in_good_night(self):
        self.said(1)
        self.k.props['povil.tab'] = 'kids'
        self.ep(1)
        self.k.go(self.k.script('more5').watch)
        self.k.run(3)
        self.assertEqual(self.k.props.get('five.last'), '1')          # "this is the last one", for some seconds
        self.k.run(12)
        self.assertNotIn('five.last', self.k.props)
        self.k.run(1170)
        self.assertIsNone(self.night())
        self.k.run(20)
        self.assertIsNotNone(self.night())
        self.assertEqual(self.k.windows[0].p['kids'], '1')
        self.assertIsNone(self.k.film)
        self.assertEqual(self.k.strings['Sleep5Of'], '82728')

    def test_two_then_one_then_night(self):
        self.said(2)
        self.k.props['povil.tab'] = 'kids'
        self.ep(1, at=1000)
        self.k.go(self.k.script('more5').watch)
        self.k.run(150)
        self.ep(2)
        self.k.run(2)
        self.assertEqual(self.left(), '1k')
        self.k.run(1230)
        self.assertIsNotNone(self.night())

    def test_an_add_on_that_closes_every_window_does_not_lock_the_player_for_good(self):
        """POV: Dialog.Close(all,true) after every start. The window is off the screen, its script waits for ever and stopped everything that was played, until Kodi was restarted."""
        self.k.props['povil.tab'] = 'kids'
        m = self.k.script('more5')
        self.k.go(m.night, dict(title='Bluey', num='82728'), True)
        self.k.run(3)
        self.ep(6)
        self.k.run(1)
        self.k.builtin('Dialog.Close(all,true)')
        self.k.run(3)
        self.assertIsNone(self.k.film)
        self.assertIsNotNone(self.night(), 'it comes back')
        self.night().onClick(6211)
        self.k.run(1)
        self.k.props['povil.tab'] = 'movies'
        self.k.play('http://film', 5000, content='movies', title='Heat', tmdb='949')
        self.k.run(1)
        self.k.builtin('Dialog.Close(all,true)')
        self.k.run(30)
        self.assertIsNotNone(self.k.film)
        self.assertEqual(self.k.windows, [])

    def test_the_box_is_switched_off_under_good_night(self):
        self.said(1)
        self.k.go(self.k.script('more5').night, {}, True)
        self.k.run(2)
        self.assertNotIn('More5', self.k.strings)
        self.assertIn('Sleep5', self.k.strings)

    def test_the_same_episode_from_another_source_is_the_same(self):
        self.said(1)
        self.k.props['povil.tab'] = 'kids'
        self.ep(3, at=780)
        self.k.go(self.k.script('more5').watch)
        self.k.run(5)
        self.ep(3, 'http://lighter', at=790)
        self.k.run(60)
        self.assertIsNotNone(self.k.film)
        self.assertEqual(self.left(), '1k')
        self.k.run(400)
        self.assertIsNotNone(self.night())

    def test_stopped_by_mistake_and_the_same_one_goes_on(self):
        self.said(1)
        self.k.props['povil.tab'] = 'kids'
        self.ep(3, at=780)
        self.k.go(self.k.script('more5').watch)
        self.k.run(5)
        self.k.stop()
        self.k.run(60)
        self.assertIsNone(self.night())
        self.ep(3, 'http://again', at=785)
        self.k.go(self.k.script('more5').watch)
        self.k.run(100)
        self.assertIsNotNone(self.k.film)
        self.k.run(400)
        self.assertIsNotNone(self.night())

    def test_stopped_and_another_one_is_taken(self):
        self.said(1)
        self.k.props['povil.tab'] = 'kids'
        self.ep(3, at=780)
        self.k.go(self.k.script('more5').watch)
        self.k.run(5)
        self.k.stop()
        self.k.run(60)
        self.ep(4)
        self.k.go(self.k.script('more5').watch)
        self.k.run(6)
        self.assertIsNone(self.k.film)
        self.assertIsNotNone(self.night())

    def test_next_in_the_middle_every_time_adds_up(self):
        """Half an episode and "next", again and again: it was no limit at all."""
        self.said(1)
        self.k.props['povil.tab'] = 'kids'
        self.k.go(self.k.script('more5').watch) if self.ep(1, at=600) is None else None
        self.k.run(60)
        self.ep(2, at=600)
        self.k.run(60)
        self.ep(3)
        self.k.run(5)
        self.assertIsNotNone(self.night())

    def test_channels_and_films_do_not_count_for_a_grown_up(self):
        self.said(1, False)
        for k in range(4):
            self.k.play('pvr://%d' % k, 1800, 1700, content='livetv', title='news')
            self.k.go(self.k.script('more5').watch)
            self.k.run(20)
        self.k.play('http://film', 5000, 4990, content='movies', title='Heat', tmdb='949')
        self.k.run(60)
        self.assertEqual(self.left(), '1a')
        self.assertEqual(self.k.windows, [])

    def test_the_childrens_number_leaves_the_film_of_the_parents_alone(self):
        self.said(1)
        self.k.props['povil.tab'] = 'movies'
        self.k.play('http://film', 5000, 3500, content='movies', title='Heat', tmdb='949')
        self.k.go(self.k.script('more5').watch)
        self.k.run(1600)
        self.assertIsNone(self.night())
        self.assertNotIn('Sleep5', self.k.strings)

    def test_what_was_said_yesterday_is_over(self):
        self.said(2, False)
        self.k.run(12 * 3600)
        self.ep(1, at=1190)
        self.k.go(self.k.script('more5').watch)
        self.k.run(3)
        self.assertNotIn('More5', self.k.strings)
        self.assertIsNotNone(self.k.film)

    def test_morning_wakes_them(self):
        self.k.go(self.k.script('more5').night, dict(num='82728'), True)
        self.k.run(2)
        self.night().onClick(6211)
        self.k.run(10 * 3600)
        m = self.k.script('more5')
        self.assertTrue(m.asleep())
        self.k.run(3600)
        self.assertFalse(m.asleep())
        self.k.run(.2)
        self.assertNotIn('Sleep5', self.k.strings)
        self.assertNotIn('Sleep5Of', self.k.strings)

    def test_a_child_does_not_take_the_limit_away_from_the_player(self):
        self.said(2)
        self.ep(1)
        self.k.answers = [lambda head, l: -1]
        self.k.go(self.k.script('more5').ask, False)          # (the button of the player says nothing about children)
        self.k.run(1)
        self.assertEqual(len(self.k.asked), 1)
        self.assertIn('כמה זה', self.k.asked[0][0])
        self.assertIsNone(self.k.window('More5'))
        self.assertEqual(self.left(), '2k')

    def test_a_grown_up_answers(self):
        self.said(2)

        def right(head, l):
            a, b = [int(x) for x in head.rstrip('?').split('כמה זה')[1].split('×')]
            return l.index(str(a * b))
        self.k.answers = [right]
        self.k.go(self.k.script('more5').ask, True)
        self.k.run(1)
        self.k.window('More5').onClick(6203)
        self.k.run(1)
        self.assertEqual(self.left(), '3k')

    def test_nobody_guesses_again_and_again(self):
        self.said(2)
        self.k.answers = [lambda head, l: next(i for i, x in enumerate(l) if int(x) != self.sum(head))] * 9
        for _ in range(5):
            self.k.go(self.k.script('more5').ask, True)
            self.k.run(2)
        self.assertEqual(len(self.k.asked), 1)
        self.assertIn('אפשר לנסות שוב', self.k.said[-1])
        self.k.run(200)
        self.k.go(self.k.script('more5').ask, True)
        self.k.run(2)
        self.assertEqual(len(self.k.asked), 2)

    @staticmethod
    def sum(head):
        a, b = [int(x) for x in head.rstrip('?').split('כמה זה')[1].split('×')]
        return a * b

    def test_two_quick_presses_open_one_window(self):
        m, n = self.k.script('more5'), self.k.script('more5')
        self.k.go(m.ask, False)
        self.k.go(n.ask, False)
        self.k.run(1)
        self.assertEqual(len(self.k.windows), 1)

    def test_one_more_after_all(self):
        self.k.go(self.k.script('more5').night, {}, False)
        self.k.run(2)
        self.night().onClick(6212)
        self.k.run(1)
        self.assertEqual(self.left(), '1a')
        self.assertNotIn('Sleep5', self.k.strings)

    def test_they_sleep_on_every_tab_but_others_play(self):
        self.k.go(self.k.script('more5').night, dict(num='82728'), True)
        self.k.run(2)
        self.night().onClick(6211)
        self.k.run(1)
        self.k.props['povil.tab'] = 'continue'
        self.ep(7)
        self.k.go(self.k.script('more5').guard)
        self.k.run(3)
        self.assertIsNone(self.k.film)
        self.night().onClick(6211)
        self.k.run(1)
        self.ep(1, show='Fargo', num='60622')
        self.k.go(self.k.script('more5').guard)
        self.k.run(3)
        self.assertIsNotNone(self.k.film)

    def test_the_trailer_of_the_home_is_nobody_who_plays(self):
        self.k.strings['Sleep5'] = str(int(self.k.clock.now) + 3600)
        self.k.props.update({'povil.tab': 'kids', 'povil.tr.on': '1'})
        self.k.play('http://clip', 100, content='movies', title='a trailer')
        self.k.go(self.k.script('more5').guard)
        self.k.run(2)
        self.assertEqual(self.k.windows, [])


class Night(Evening):
    """Night mode: the volume goes down, the quiet parts up."""

    def on(self):
        self.k.bools.add('Night5')
        self.k.go(self.k.script('night5').go)

    def test_louder_words_and_everything_as_before_afterwards(self):
        for v in (100, 74, 45):
            self.k.volume = v
            self.k.play('http://film', 5000, 100, content='movies')
            self.on()
            self.k.run(8)
            self.assertEqual((self.k.volume, self.k.amp['http://film']), (v - 20, 15))
            self.k.bools.discard('Night5')
            self.k.run(8)
            self.assertEqual((self.k.volume, self.k.amp['http://film']), (v, 0))
            self.k.stop()
            self.k.run(3)

    def test_what_somebody_had_amplified_already(self):
        self.k.amp['http://quiet'] = 6
        self.k.play('http://quiet', 5000, 100, content='movies')
        self.on()
        self.k.run(8)
        self.assertEqual(self.k.amp['http://quiet'], 15)
        self.k.bools.discard('Night5')
        self.k.run(8)
        self.assertEqual(self.k.amp['http://quiet'], 6)

    def test_the_volume_was_changed_during_the_film(self):
        self.k.volume = 90
        self.k.play('http://film', 5000, 100, content='movies')
        self.on()
        self.k.run(8)
        self.k.volume = 60
        self.k.stop()
        self.k.run(5)
        self.assertEqual(self.k.volume, 80)

    def test_never_louder_than_before(self):
        self.k.strings['Night5Low'] = '100a80'
        self.k.volume = 100          # (it was put back, but Kodi closed before that was written down)
        self.k.go(self.k.script('night5').back)
        self.k.run(3)
        self.assertEqual(self.k.volume, 100)
        self.k.volume, self.k.strings['Night5Low'] = 30, '30a10'
        self.k.go(self.k.script('night5').back)
        self.k.run(3)
        self.assertEqual(self.k.volume, 30)

    def test_kodi_closes_in_the_middle(self):
        self.k.play('http://film', 5000, 100, content='movies')
        self.on()
        self.k.run(8)
        self.k.props['five.quit'] = '1'
        self.k.run(3)
        self.assertEqual((self.k.volume, self.k.strings['Night5Low']), (80, '100a80'))          # both as they are: the next start puts them back
        self.k.props.clear()
        self.k.stop()
        self.k.go(self.k.script('night5').back)
        self.k.run(3)
        self.assertEqual((self.k.volume, 'Night5Low' in self.k.strings), (100, False))

    def test_the_channels_of_the_night_sound_as_always_the_next_day(self):
        self.k.play('pvr://11', 9000, 500, content='livetv')
        self.on()
        self.k.run(8)
        self.k.play('pvr://12', 9000, 500, content='livetv')
        self.k.run(8)
        self.k.bools.discard('Night5')
        self.k.run(8)
        self.k.stop()
        self.k.run(3)
        self.assertEqual(self.k.amp, {'pvr://11': 15, 'pvr://12': 0})
        self.assertIn('Night5Was', self.k.bools)
        self.k.play('pvr://11', 9000, 500, content='livetv')
        self.k.go(self.k.script('night5').go)          # (the timer povil_day)
        self.k.run(8)
        self.assertEqual(self.k.amp, {'pvr://11': 0, 'pvr://12': 0})
        self.assertNotIn('Night5Was', self.k.bools)
        self.k.run(1)
        f = next(pathlib.Path(self.dir.name).rglob('night5.json'))
        self.assertNotIn('pvr', f.read_text())          # (no address is ever written down)

    def test_off_and_on_again_to_hear_the_difference(self):
        for wait in (.4, 1., 1.5, 2., 3.):
            self.k.volume = 100
            self.k.play('http://film%s' % wait, 9000, 100, content='movies')
            self.on()
            self.k.run(8)
            self.k.bools.discard('Night5')
            self.k.run(wait)
            self.on()          # (the timer starts it again: whoever comes second goes, the first one goes on)
            self.k.run(10)
            self.assertEqual((self.k.volume, self.k.amp['http://film%s' % wait]), (80, 15), wait)
            self.k.bools.discard('Night5')
            self.k.run(8)
            self.assertEqual((self.k.volume, self.k.amp['http://film%s' % wait]), (100, 0), wait)
            self.k.stop()
            self.k.run(3)

    def test_sound_that_went_to_the_television_untouched_goes_there_again(self):
        self.k.play('http://film', 5000, 100, content='movies', through=True)
        self.on()
        self.k.run(8)
        self.assertEqual((self.k.passes, self.k.amp['http://film']), (False, 15))
        self.k.stop()
        self.k.run(3)
        self.assertTrue(self.k.passes)


class Stuck(Evening):
    """The film stops all the time: whose fault is it?"""

    def look(self, net, live=False, **k):
        self.k.props['qa.stuck'] = json.dumps(dict(net=net, **k))
        m = self.k.script('stuck5')
        w = m.Stuck('OnyxStuck5.xml')
        self.k.go(w.doModal)
        self.k.until(lambda: w.p.get('done'))
        w.over()
        return w

    def test_every_answer(self):
        m = self.k.script('stuck5')
        for (net, file, need, live, hard, near), v in {(0., None, None, False, False, False): 'off', (4., None, None, True, False, False): 'livenet', (40., None, None, True, False, False): 'live', (40., None, None, True, True, False): 'box',
                                                       (5., 5., 8., False, False, False): 'net', (90., 5., 8., False, False, False): 'file', (90., 90., 8., False, True, False): 'box', (90., 90., 8., False, False, False): 'ok',
                                                       (0., None, None, False, False, True): 'home', (None, None, None, False, False, False): 'none', (None, None, None, True, False, False): 'none',
                                                       (90., 0., 8., False, False, False): 'mute', (90., 0., None, False, False, False): 'mute', (90., 0., None, False, True, False): 'mute', (None, 0., None, False, False, False): 'off', (90., None, None, False, False, False): 'part',
                                                       (90., None, None, False, True, False): 'box', (90., 30., None, False, False, False): 'ok'}.items():
            self.assertEqual(m.judge(net, file, need, live, hard, near), v, (net, file, need, live, hard, near))

    def test_no_sentence_speaks_of_numbers_nobody_measured(self):
        m = self.k.script('stuck5')
        self.assertNotIn('{need}', m.SAY['livenet'][1])
        for v, (head, text) in m.SAY.items():
            self.assertTrue(head and text, v)
            text.format(net=1, file=1, need=1)

    def measured(self, film, house=(40., 0, True)):
        """What is said when the file's server gives (megabits a second, size, did it answer) and the house has 40."""
        self.k.play('http://film', 7200, 600)
        m = self.k.script('stuck5')
        m.pictures = lambda: ['a' * 27]
        m.pour = lambda work, stop: house if 'image.tmdb.org' in work[0][0] else film
        w = m.Stuck('OnyxStuck5.xml')
        self.k.go(w.doModal)
        self.k.until(lambda: w.p.get('done'))
        w.over()
        return w

    def test_a_source_without_a_word_is_never_called_fine(self):
        w = self.measured((0., 0, False))
        self.assertEqual((w.p['verdict'], w.p['s2'], w.p['n2']), ('mute', 'bad', 'לא עונה'))
        self.assertNotIn('נראה תקין', w.p['say'])
        self.assertEqual(w.limit['gb'], 7.2)          # (and "a lighter one" is a light one, though nobody knows how big this one is)

    def test_without_the_internet_nothing_is_called_fine_but_the_box(self):
        w = self.measured((0., 0, False), (0., 0, False))
        self.assertEqual((w.p['verdict'], w.p['s1'], w.p['s2'], w.p['s3']), ('off', 'bad', 'dim', 'good'), 'nobody has looked at the file: no "fine" under it')

    def test_a_source_that_does_not_tell_its_size(self):
        w = self.measured((0., 0, True))
        self.assertEqual((w.p['verdict'], w.p['s2'], w.p['n2']), ('part', 'dim', 'לא ידוע'))
        self.assertLess(w.limit['gb'], 10)

    def test_a_large_file_that_comes_slowly(self):
        w = self.measured((9., 20 * 10 ** 9, True))
        self.assertEqual(w.p['verdict'], 'file')
        self.assertEqual(w.limit['gb'], round(9 * .55 * 7200 / 8e3, 2))

    def test_a_channel_is_not_at_home(self):
        self.k.play('pvr://11', 0, 0, content='livetv')
        w = self.look(4.)
        self.assertEqual((w.p['verdict'], w.p['n2']), ('livenet', 'שידור חי'))
        self.assertNotIn('0.0', w.p['why'])


class GoOn(Evening):
    """Kodi opens on what was being watched."""

    def setUp(self):
        super().setUp()
        self.k.bools.add('Hello5')
        self.f = pathlib.Path(self.dir.name) / 'profile/addon_data/skin.povil.onyx/now5.json'
        self.f.parent.mkdir(parents=True)

    def was(self, **k):
        d = dict(dict(kind='tvshow', num='82728', title='Bluey', season=2, episode=4, at=600, total=1200, when=int(self.k.clock.now) - 3600, over=False, said=0), **k)
        l = json.loads(self.f.read_text()) if self.f.exists() else []
        self.f.write_text(json.dumps(l + [d]))

    def open(self):
        m = self.k.script('now5', 'more5')
        self.k.go(m.open_)
        self.k.run(3)
        return m, self.k.window('Now5')

    def test_it_offers_the_minute(self):
        self.was()
        _, w = self.open()
        self.assertEqual(w.p['title5'], 'Bluey')
        self.assertIn('נשארו 10 דקות', w.p['left'])

    def test_whoever_sleeps_is_not_offered(self):
        self.was()
        self.k.strings.update(Sleep5=str(int(self.k.clock.now) + 3600), Sleep5Of='82728')
        self.assertIsNone(self.open()[1])

    def test_but_the_series_of_the_parents_is(self):
        self.was()
        self.was(num='60622', title='Fargo')
        self.k.strings.update(Sleep5=str(int(self.k.clock.now) + 3600), Sleep5Of='82728')
        self.assertEqual(self.open()[1].p['title5'], 'Fargo')

    def test_no_answer_is_not_the_end_of_the_season(self):
        import types
        import sys
        for answers, want in (({'season/2': None, 'season/3': dict(episodes=[dict(episode_number=1, air_date='2020-01-01')])}, None), ({'season/2': dict(status_code=25), 'season/3': dict(episodes=[dict(episode_number=1, air_date='2020-01-01')])}, None),
                              ({'season/2': dict(episodes=[dict(episode_number=4)]), 'season/3': dict(episodes=[dict(episode_number=1, air_date='2020-01-01')])}, (3, 1)), ({'season/2': dict(episodes=[dict(episode_number=5, air_date='2020-01-01')])}, (2, 5)),
                              ({'season/2': dict(episodes=[dict(episode_number=5, air_date='2030-01-01')])}, None)):
            m = self.k.script('now5', 'more5')
            read = lambda path, answers=answers: next((v for k, v in answers.items() if k in path), None)
            sys.modules['catalog22'], sys.modules['onyx21'] = types.SimpleNamespace(provider=lambda o: read), types.SimpleNamespace()
            try:
                n = m.ahead(dict(num='82728', season=2, episode=4))
            finally:
                del sys.modules['catalog22'], sys.modules['onyx21']
            self.assertEqual(n and (n['season'], n['episode']), want)

    def test_another_episode_keeps_its_own_minute(self):
        m = self.k.script('now5', 'more5')
        self.k.go(m.play, dict(kind='tvshow', num='82728', title='Bluey', season=2, episode=4, at=600, total=1200, over=False))
        self.k.run(3)
        self.ep(5, season=2)          # (Back in the list of sources, and another one)
        self.k.run(5)
        self.assertLess(self.k.at(), 10)
        self.k.stop()
        self.k.go(m.play, dict(kind='tvshow', num='82728', title='Bluey', season=2, episode=4, at=600, total=1200, over=False))
        self.k.run(3)
        self.ep(4, season=2)
        self.k.run(5)
        self.assertGreater(self.k.at(), 590)


if __name__ == '__main__':
    unittest.main()
