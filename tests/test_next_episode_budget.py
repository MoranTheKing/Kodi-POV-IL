"""The "next episode" list: in the viewer's order, and built from the shows that belong in it."""
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

PATCHES = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('next_episode_' + name, PATCHES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


budget, after, history = (load(name) for name in ('pov_widget_budget', 'pov_next_known', 'pov_next_history'))
NEVER = '1970-01-01T00:00:00Z'
NOW = time.mktime((2026, 12, 29, 20, 0, 0, 0, 0, -1))


def day(days):
    return time.strftime('%Y-%m-%d', time.localtime(NOW + days * 86400))


def at(days, hours=0):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(NOW + days * 86400 + hours * 3600))


class Tile:
    def __init__(self, thumb='', **properties):
        self.properties, self.art, self.set = properties, {'thumb': thumb, 'fanart': 'keep-original-fanart'}, []

    def getProperty(self, key): return self.properties.get(key, '')

    def setProperty(self, key, value):
        self.properties[key] = value
        self.set.append(key)

    def getArt(self, key): return self.art.get(key, '')

    def setArt(self, values): self.art.update(values)


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.policy = None
        for context in (patch.dict(sys.modules, {
                'profile_age_guard': types.SimpleNamespace(active_policy=lambda: self.policy),
                'pov_next_known': after, 'pov_next_history': history,
                'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: self.folder),
                'xbmc': types.SimpleNamespace(log=lambda text, level: (self.said if level == 2 else self.told).append(text),
                                              LOGINFO=1, LOGWARNING=2)}),
                patch.object(after.time, 'time', lambda: self.now)):
            context.start()
            self.addCleanup(context.stop)
        self.now, self.said, self.told = NOW, [], []

    def known(self):
        return after.Known(self.folder)


class NextEpisodeBudgetTests(Case):
    def setUp(self):
        super().setUp()
        # 24 shows, each watched an hour after the one before, up to its first episode; the second came out long ago
        self.rows = [{'last_played': at(-3, i), 'id': str(i), 'season': 1, 'episode': 1} for i in range(24)]
        self.obj = types.SimpleNamespace(is_widget=True, list_type='next_episode_pov',
            params={'widget_limit': '12'}, resinsert=NEVER, list=self.rows, items=[],
            nextep_settings={'sort_key': 'pov_last_played', 'sort_direction': True,
                             'include_unaired': False, 'sort_airing_today_to_top': False})
        self.processed, self.skip, self.out = [], set(), {}

    def native(self):
        """What POV does: one tile for each show that has a next episode, sorted."""
        self.processed.append([int(row['id']) for row in self.obj.list])
        for row in reversed(self.obj.list):             # (ten threads: in no order)
            came = self.out.get(int(row['id']), day(-900))
            if int(row['id']) in self.skip or (came > day(0) and not self.obj.nextep_settings['include_unaired']):
                continue
            self.obj.append(('plugin://plugin.video.pov/?mode=play_media&mediatype=episode&tmdb_id=%s&season=%d&episode=%d' % (
                row['id'], row['season'], row['episode'] + 1), Tile(pov_last_played=row.get('last_played', NEVER), pov_first_aired=came,
                                                                    pov_unaired='true' if came > day(0) else 'false'), False))
        self.obj.items.sort(key=lambda k: k[1].getProperty('pov_last_played'), reverse=self.obj.nextep_settings['sort_direction'])
        self.obj.items.sort(key=lambda k: k[1].getProperty('pov_unaired') == 'true')
        return self.obj.items

    def build(self):
        self.processed = []
        shown = budget.wrap_next_episode_worker(self.obj, self.native)()
        self.assertIs(self.obj.list, self.rows)
        self.assertEqual(self.said, [])
        return [int(after._offers(url)[0]) for url, _, _ in shown]

    def test_preview_selects_recent_entries_instead_of_database_order(self):
        self.assertEqual(self.build(), list(range(23, 11, -1)))
        self.assertEqual([len(part) for part in self.processed], [12])

    def test_completed_shows_backfill_to_keep_a_full_row(self):
        self.skip = set(range(15, 24))
        self.assertEqual(self.build(), list(range(14, 2, -1)))
        self.assertEqual([len(part) for part in self.processed], [12, 10])

    def test_shows_without_a_next_episode_are_not_asked_again(self):
        self.skip = set(range(15, 24))
        known = self.known()
        for show in self.skip:
            known.learn(show, 1, 1, 'n')
        known.save()
        self.assertEqual(self.build(), list(range(14, 2, -1)))
        self.assertEqual(self.processed, [list(range(14, 2, -1))])
        self.rows[20]['episode'] = 5                    # watched on: nobody knows
        self.skip.discard(20)
        self.assertEqual(self.build(), [20] + list(range(14, 3, -1)))

    def test_ascending_sort_uses_native_last_played_order(self):
        self.obj.nextep_settings['sort_direction'] = False
        self.out[0] = day(0)
        self.assertEqual(self.build(), list(range(12)))

    def test_other_sorts_today_and_child_keep_native_worker(self):
        for key, value in [('sort_key', 'pov_name'), ('sort_key', 'pov_first_aired'), ('sort_airing_today_to_top', True)]:
            before = self.obj.nextep_settings.copy()
            self.obj.nextep_settings[key] = value
            self.assertEqual(budget.wrap_next_episode_worker(self.obj, self.native), self.native)
            self.obj.nextep_settings = before
        self.policy = {'age': 7}
        self.assertEqual(budget.wrap_next_episode_worker(self.obj, self.native), self.native)
        self.policy = None
        for rows in ([], [{'last_played': 5}], ['1']):
            self.obj.list = rows
            self.assertEqual(budget.wrap_next_episode_worker(self.obj, self.native), self.native)

    def test_the_whole_list_stands_in_the_same_order_and_misses_nothing(self):
        self.out[3], self.skip = day(0), {7}
        for change in (lambda: setattr(self.obj, 'params', {}), lambda: setattr(self.obj, 'is_widget', False)):
            change()
            self.assertEqual(self.build(), [23, 3] + [i for i in range(22, -1, -1) if i not in (3, 7)])
            self.assertEqual([len(part) for part in self.processed], [24])

    def test_native_failure_restores_source_list(self):
        def fail(): raise RuntimeError('worker failure')
        with self.assertRaises(RuntimeError): budget.wrap_next_episode_worker(self.obj, fail)()
        self.assertIs(self.obj.list, self.rows)

    def test_a_fault_of_ours_leaves_povs_list(self):
        for name in ('plan', 'in_order', 'learn_from', 'folder'):
            with patch.object(after, name, side_effect=ZeroDivisionError()):
                shown = budget.wrap_next_episode_worker(self.obj, self.native)()
            self.assertEqual([int(after._offers(url)[0]) for url, _, _ in shown], list(range(23, 11, -1)), name)
            self.assertIs(self.obj.list, self.rows)
            self.assertIn('ZeroDivisionError', self.said.pop())

    def test_unaired_entries_do_not_displace_earlier_aired_episodes(self):
        self.obj.nextep_settings['include_unaired'] = True
        self.out = {i: day(3) for i in range(20, 24)}
        self.assertEqual(self.build(), list(range(19, 7, -1)))
        self.assertEqual([len(part) for part in self.processed], [12, 10])
        self.assertEqual(self.build(), list(range(19, 7, -1)))          # and now it is known which ones wait
        self.assertEqual(self.processed, [list(range(19, 7, -1))])

    def test_what_is_still_to_come_fills_the_end(self):
        self.obj.nextep_settings['include_unaired'] = True
        self.out = {i: day(3) for i in range(8, 24)}
        for _ in range(2):
            self.assertEqual(self.build(), list(range(7, -1, -1)) + [23, 22, 21, 20])

    def test_a_new_season_far_ahead_is_not_looked_at_every_time(self):
        self.obj.nextep_settings['include_unaired'] = True
        known = self.known()
        for show in range(4, 24):
            known.learn(show, 1, 1, 'w', day(20 if show > 5 else 6), following=(2, 1))
        known.save()
        self.out = {4: day(6), 5: day(6)}
        self.skip = set(range(6, 24))
        self.assertEqual(self.build(), [3, 2, 1, 0, 5, 4])
        self.assertEqual(self.processed, [[3, 2, 1, 0], [5, 4]])

    def test_an_episode_that_just_came_out_stands_among_the_first(self):
        self.out = {15: day(-3), 13: day(0)}
        self.assertEqual(self.build(), [23, 13, 22, 21, 20, 19, 18, 17, 16, 15, 14, 12])        # 15: out before it was watched last
        self.rows[2]['last_played'] = at(-40)
        self.out[2] = day(0)
        self.assertNotIn(2, self.build())                       # (nobody knows it yet: the keeper of the service looks)
        known = self.known()
        known.learn(2, 1, 1, 'a', day(0), following=(1, 2))
        known.save()
        self.assertEqual(self.build()[:4], [23, 13, 2, 22])
        self.assertEqual(self.build()[:4], [23, 13, 2, 22])

    def test_one_that_waited_for_today(self):
        self.obj.nextep_settings['include_unaired'] = True
        self.rows[2]['last_played'] = at(-7)
        known = self.known()
        known.learn(2, 1, 1, 'w', day(1), following=(1, 2))
        known.save()
        self.out[2] = day(1)
        self.assertNotIn(2, self.build())
        self.now += 86400
        for row in self.rows:
            if row['id'] not in ('2', '23'): row['last_played'] = at(-9, int(row['id']) / 100)
        self.out[2] = day(0)                                    # (Tile's "today" is NOW's: it is out)
        self.assertEqual(self.build()[:2], [23, 2])

    def test_favourites_that_were_never_started_stay_behind(self):
        for number in range(3, 12):
            self.rows[number] = {'id': number, 'season': 1, 'episode': 0, 'unwatched': True}
            self.out[number] = day(0)
        self.obj.params['widget_limit'] = '20'
        for _ in range(2):
            self.assertEqual(self.build(), list(range(23, 11, -1)) + [2, 1, 0] + [3, 4, 5, 6, 7])

    def test_hd_preview_art_keeps_explicit_original_custom_urls_and_other_art(self):
        original = 'https://image.tmdb.org/t/p/original/episode.jpg'
        custom = 'https://custom.example/episode.jpg'
        items = [('', Tile(original), False), ('', Tile(custom), False)]
        self.obj.meta_user_info = {'image_resolution': {'still': 'original', 'poster': 'original'}}
        budget._preview_art(self.obj, items)
        self.assertEqual(items[0][1].getArt('thumb'), original)
        self.obj.meta_user_info['image_resolution']['poster'] = 'w780'
        budget._preview_art(self.obj, items)
        self.assertEqual(items[0][1].getArt('thumb'), 'https://image.tmdb.org/t/p/w1280/episode.jpg')
        self.assertEqual(items[1][1].getArt('thumb'), custom)
        self.assertEqual(items[0][1].getArt('fanart'), 'keep-original-fanart')


class TimesTests(Case):
    """From when a show counts in the row."""

    def test_what_came_out_since(self):
        self.assertEqual(after.counted_from([], NEVER), [])
        same = [(at(-1), day(-300)), (at(-3), day(-9)), (at(-400), day(-401)), (NEVER, day(0)), ('', day(0)), (at(-9), ''), (at(-9), None)]
        self.assertEqual(after.counted_from(same, NEVER), [played for played, _ in same])
        out = after.counted_from([(at(-1), day(-300)), (at(-30), day(-3)), (at(-9), day(-5))], NEVER)
        self.assertEqual(out[0], at(-1))
        for time, begun in zip(out[1:], (after._midnight(day(-3), NEVER), after._midnight(day(-5), NEVER))):
            self.assertTrue(0 < history._epoch(begun) - history._epoch(time) < 5, (time, begun))

    def test_those_of_one_day_stand_by_when_their_shows_were_watched(self):
        shows = [(at(-60), day(-2)), (at(-7), day(-2)), (at(-30), day(-2)), (at(-20), day(-1))]
        for last in (at(-6), at(0)):                            # (before they came out; and today)
            out = after.counted_from(shows + [(last, '')], NEVER)
            self.assertEqual(sorted(range(5), key=lambda n: out[n], reverse=True), [4, 3, 1, 2, 0])

    def test_what_was_watched_last_keeps_the_first_place(self):
        last = at(0, -30)
        out = after.counted_from([(at(-7), day(0)), (last, day(0)), (at(-6), day(0)), (at(-400), day(-1))], NEVER)
        self.assertEqual(out[1], last)
        self.assertEqual(sorted(range(4), key=lambda n: out[n], reverse=True), [1, 2, 0, 3])
        self.assertTrue(all(at(0, -31) < time < last for time in (out[0], out[2])))

    def test_written_as_each_history_writes_it(self):
        for never, wanted in ((NEVER, '%Y-%m-%dT%H:%M:%SZ'), ('1970-01-01T00:00:00.000Z', '%Y-%m-%dT%H:%M:%S.000Z'), ('1970-01-01 00:00:00', '%Y-%m-%d %H:%M:%S')):
            local = ' ' in never
            write = lambda seconds: time.strftime(wanted, (time.localtime if local else time.gmtime)(seconds))
            midnight = time.mktime((2026, 12, 29, 0, 0, 0, 0, 0, -1))
            out = after.counted_from([(write(NOW - 9 * 86400), day(0)), (write(NOW), '')], never)
            self.assertEqual(out[0], write(midnight - 1), never)
            out = after.counted_from([(write(NOW - 9 * 86400), day(0)), (write(midnight - 60), '')], never)
            self.assertEqual(out, [write(midnight - 61), write(midnight - 60)])


class KnownTests(Case):
    def learn(self, *what, **more):
        known = self.known()
        known.learn(*what, **more)
        return known.save()

    def test_only_for_the_place_it_was_found_for(self):
        self.learn('5', 2, 3, 'a', day(-9), following=(2, 4))
        self.assertEqual(self.known().of(5, 2, 3), ('a', day(-9), 2, 4))
        for place in ((5, 2, 4), (5, 3, 3), (6, 2, 3), (5, None, None)):
            self.assertEqual(self.known().of(*place)[0], None)

    def test_how_long_it_is_believed(self):
        self.learn(1, 1, 1, 'a', day(-9)); self.learn(2, 1, 1, 'n'); self.learn(3, 1, 1, 'n', ended=True)
        self.learn(4, 1, 1, 'w', day(3)); self.learn(5, 1, 1, 'w', day(100))
        said = lambda: ''.join(self.known().of(show, 1, 1)[0] or '-' for show in range(1, 6))
        self.assertEqual(said(), 'annww')
        self.now = NOW + 3.5 * 86400
        self.assertEqual(said(), 'annaw')
        self.now = NOW + 5 * 86400
        self.assertEqual(said(), 'a-na-')
        self.now = NOW + 31 * 86400
        self.assertEqual(said(), 'a--a-')
        self.now = NOW - 86400                                   # the clock went back
        self.assertEqual(said(), 'a----')

    def test_a_damaged_or_foreign_file_is_an_empty_one(self):
        path = os.path.join(self.folder, after.FILE)
        for text in ('', '{', '[1,2]', '{"5": 3}', '{"5": [1]}', '\udcff'):
            with open(path, 'w', encoding='utf-8', errors='surrogateescape') as out:
                out.write(text)
            self.assertEqual(self.known().rows, {}, text)
        self.learn(5, 1, 1, 'n')
        self.assertEqual(self.known().of(5, 1, 1)[0], 'n')
        self.assertEqual([name for name in os.listdir(self.folder) if name.endswith('.tmp')], [])

    def test_two_that_write_at_once(self):
        one, two = self.known(), self.known()
        one.learn(1, 1, 1, 'n'); two.learn(2, 1, 1, 'n')
        one.save(); two.save()
        self.assertEqual(sorted(self.known().rows), ['1', '2'])

    def test_nothing_new_is_not_written(self):
        self.learn(1, 1, 1, 'a', day(-9)); self.learn(2, 1, 1, 'n')
        with patch.object(after.Known, '_write', side_effect=AssertionError('written')):
            self.learn(1, 1, 1, 'a', day(-9)); self.learn(2, 1, 1, 'n')
            self.now += 90000
            self.learn(1, 1, 1, 'a', day(-9))
            with self.assertRaises(AssertionError): self.learn(2, 1, 1, 'n')            # looked at again: believed for longer

    def test_what_stands_in_front(self):
        self.assertFalse(self.known().save())
        self.assertFalse(self.learn(1, 1, 1, 'n'))
        self.assertFalse(self.learn(2, 1, 1, 'a', day(-90)))
        self.assertFalse(self.learn(3, 1, 1, 'w', day(1)))
        self.assertTrue(self.learn(4, 1, 1, 'a', day(-3)))
        self.assertFalse(self.known().save())
        self.now += 86400
        self.assertTrue(self.known().save())                     # the third came out today
        self.assertFalse(self.known().save())
        with open(os.path.join(self.folder, after.FRONT), encoding='utf-8') as source:
            self.assertEqual(source.read(), '3 %s\n4 %s' % (day(1), day(-3)))

    def test_a_file_that_cannot_be_replaced_now(self):
        with patch.object(after.os, 'replace', side_effect=PermissionError()):
            self.learn(1, 1, 1, 'n')
        self.assertEqual(os.listdir(self.folder), [])


class LookAheadTests(Case):
    """By POV's own rules, for the shows no row has looked at."""

    def setUp(self):
        super().setUp()
        self.shows, self.asked, self.seasons = {}, [], {}
        today = date.fromisoformat(day(0))

        def tvshow_meta(item, user, current):
            self.asked.append(item['id'])
            meta = self.shows[item['id']]
            if isinstance(meta, Exception): raise meta
            return meta

        def pointer(meta, season, episode):                     # (as in POV 6.12.16)
            info = next((i for i in meta.get('season_data', []) if i['season_number'] == season), None)
            if info and episode >= info['episode_count']: return season + 1, 1, True
            return season, episode + 1, False

        def adjusted(text, hours):
            if not text: return None, None
            moved = (datetime.fromisoformat(text + ' 20:00:00') + timedelta(hours=hours)).date()
            return moved, str(moved)
        self.offset = 0
        context = patch.dict(sys.modules, {
            'modules': types.ModuleType('modules'), 'indexers': types.ModuleType('indexers'),
            'indexers.metadata': types.SimpleNamespace(tvshow_meta=tvshow_meta, season_episodes_meta=lambda season, meta, user: self.seasons.get((meta['id'], season))),
            'modules.settings': types.SimpleNamespace(metadata_user_info=dict, date_offset=lambda: 0),
            'modules.utils': types.SimpleNamespace(get_datetime=lambda: today, get_next_episode_pointer=pointer, adjust_premiered_date=adjusted),
            'pov_air_time': types.SimpleNamespace(hours=lambda meta, offset: self.offset)})
        context.start()
        self.addCleanup(context.stop)
        sys.modules['modules'].settings = sys.modules['modules.settings']

    def show(self, ident, *seasons, status='Returning Series'):
        """seasons: for each, the days on which its episodes come out (None: nobody knows)."""
        self.shows[ident] = dict(id=ident, status=status, total_seasons=len(seasons),
                                 season_data=[dict(season_number=n, episode_count=len(days)) for n, days in enumerate(seasons, 1)])
        for number, days in enumerate(seasons, 1):
            self.seasons[ident, number] = [dict(episode=n, premiered=when is not None and day(when)) for n, when in enumerate(days, 1)]

    def look(self, *places, go_on=lambda took: True):
        known = self.known()
        after.look_ahead(known, [dict(id=show, season=season, episode=episode) for show, season, episode in places], go_on)
        known.save()
        return [known.of(*place) for place in places]

    def test_every_answer(self):
        self.show('1', [-30, -23, -16])
        self.show('2', [-300, -290], [-20, -13, 8])
        self.show('3', [-300, -290], status='Ended')
        self.show('4', [-300, None])
        self.show('5', [-300], [40, 47])
        self.show('6', [-300], [])                                # the second season has been announced, and nothing more
        self.assertEqual(self.look(('1', 1, 1), ('2', 1, 2), ('2', 2, 2), ('3', 1, 2), ('4', 1, 1), ('5', 1, 1), ('6', 1, 1))[1:],
                         [after.NOBODY_KNOWS, ('w', day(8), 2, 3), ('n', '', 0, 0), ('n', '', 0, 0), ('w', day(40), 2, 1), ('n', '', 0, 0)])
        self.assertEqual(self.look(('1', 1, 1), ('2', 1, 2)), [('a', day(-23), 1, 2), ('a', day(-20), 2, 1)])
        self.now += 20 * 86400                  # (what has ended is believed for longer)
        self.assertEqual([self.known().of('3', 1, 2)[0], self.known().of('4', 1, 1)[0]], ['n', None])

    def test_the_day_of_the_viewers_own_clock(self):
        self.show('1', [-9, 0])
        self.assertEqual(self.look(('1', 1, 1)), [('a', day(0), 1, 2)])
        os.remove(self.known().path)
        self.offset = 9
        self.assertEqual(self.look(('1', 1, 1)), [('w', day(1), 1, 2)])

    def test_what_cannot_be_read_now_stays_unknown_and_is_tried_later(self):
        self.show('1', [-9, -2]); self.show('4', [-9, -2])
        self.shows.update({'2': {}, '3': {'blank_entry': True, 'id': '3', 'season_data': [dict(season_number=1, episode_count=1)]}, '5': OSError()})
        self.seasons['4', 1] = []
        for shows, found in (('231', [None, None, 'a']), ('145', ['a', None, None])):
            places = [(show, 1, 1) for show in shows]
            rows = [dict(id=show, season=1, episode=1) for show in shows]
            for hours, asked in ((0, shows), (1, ''), (6, shows.replace('1', '')), (1, '')):       # (also after the second try)
                with self.subTest(shows=shows, hours=hours):
                    if asked == shows and os.path.exists(self.known().path): os.remove(self.known().path)
                    self.now += hours * 3600
                    self.asked.clear()
                    self.assertEqual([row[0] for row in self.look(*places)], found)
                    self.assertEqual(self.asked, list(asked))
                    self.assertEqual(list(self.known().unknown(rows)), [])
        self.assertEqual(list(self.known().unknown([dict(id='4', season=1, episode=2)])), [('4', 1, 2)])       # (the viewer has gone on)

    def test_when_nothing_answers_no_show_is_to_blame(self):
        for number in range(9): self.shows[str(number)] = OSError()
        places = [(str(n), 1, 1) for n in range(9)]
        self.look(*places)
        self.assertEqual(self.asked, list('0123'))
        self.assertEqual(self.known().rows, {})
        for number in range(9): self.show(str(number), [-9, -2])
        self.assertEqual([found[0] for found in self.look(*places)], ['a'] * 9)

    def test_it_stops_when_it_is_told_and_goes_on_from_there(self):
        for number in range(9): self.show(str(number), [-9, -2])
        places, more = [(str(n), 1, 1) for n in range(9)], iter((True, True, False))
        self.assertEqual([found[0] for found in self.look(*places, go_on=lambda took: next(more))], ['a'] * 3 + [None] * 6)
        self.asked.clear()
        self.assertEqual([found[0] for found in self.look(*places)], ['a'] * 9)
        self.assertEqual(self.asked, list('345678'))


class LookTests(LookAheadTests):
    """POV was started for it, by the keeper of its service."""

    def setUp(self):
        super().setUp()
        self.idle, self.film, self.waited, self.said, self.clock = 60, False, [], [], 0.0

        def wait(seconds):
            self.assertGreater(seconds, 0)              # (0 is for ever)
            self.waited.append(seconds)
            self.clock += seconds
            return False
        self.monitor = types.SimpleNamespace(waitForAbort=wait)
        self.xbmc = types.SimpleNamespace(Monitor=lambda: self.monitor, Player=lambda: None, LOGINFO=1,
                                          getGlobalIdleTime=lambda: self.idle, log=lambda text, level: self.said.append(text))
        saved = types.SimpleNamespace(_play_starting=lambda win: False, _film_plays=lambda player, win: self.film)
        self.places = [dict(id=str(n), season=1, episode=1) for n in range(9)]
        for number in range(9): self.show(str(number), [-9, -2])
        original = sys.modules['indexers.metadata'].tvshow_meta

        def slow(*args):
            self.clock += 1.5
            return original(*args)
        for context in (patch.dict(sys.modules, {
                'xbmcgui': types.SimpleNamespace(Window=lambda number: number), 'pov_list_snapshot': saved,
                'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: self.folder),
                'caches': types.SimpleNamespace(watched_cache=types.SimpleNamespace(get_next_episodes=lambda number: self.places)),
                'indexers.metadata': types.SimpleNamespace(tvshow_meta=slow, season_episodes_meta=sys.modules['indexers.metadata'].season_episodes_meta)}),
                patch.object(after.time, 'monotonic', lambda: self.clock)):
            context.start()
            self.addCleanup(context.stop)
        sys.modules['modules'].settings = types.SimpleNamespace(watched_indicators=lambda: 2, metadata_user_info=dict, date_offset=lambda: 0)

    def test_all_of_them_and_it_rests_as_it_works(self):
        after.look(self.xbmc)
        self.assertEqual([self.known().of(row['id'], 1, 1)[0] for row in self.places], ['a'] * 9)
        self.assertEqual(self.waited, [.01] + [1.0] * 9)
        self.assertIn('looked at 9 of 9 shows in 22.5 s, 0 left, news', self.said[0])
        self.asked.clear(); self.said.clear()
        after.look(self.xbmc)
        self.assertEqual(self.asked, [])
        self.assertTrue(self.said[0].endswith('0 left'))

    def test_nobody_waits_for_it(self):
        for stop in ('idle', 'film', 'abort', 'time'):
            with self.subTest(stop):
                self.asked.clear()
                if os.path.exists(self.known().path): os.remove(self.known().path)
                self.idle, self.film, begun = 60, False, self.clock
                wait = self.monitor.waitForAbort

                def then(seconds):
                    if len(self.asked) == 2:
                        if stop == 'idle': self.idle = 0
                        if stop == 'film': self.film = True
                        if stop == 'time': self.clock += 60
                    return wait(seconds) or stop == 'abort' and len(self.asked) == 2
                with patch.object(self.monitor, 'waitForAbort', then):
                    after.look(self.xbmc)
                self.assertEqual(self.asked, ['0', '1'])
                self.assertEqual(len(self.known().rows), 2)         # (what it knows by then is kept)

    def test_not_a_step_while_somebody_is_there(self):
        self.idle = 1
        after.look(self.xbmc)
        self.assertEqual(self.asked, [])


if __name__ == '__main__': unittest.main()
