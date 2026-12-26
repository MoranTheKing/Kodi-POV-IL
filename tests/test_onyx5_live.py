# -*- coding: utf-8 -*-
"""The rows of the live tab stand in the viewer's own order (a viewer, 26 December 2026: "is there a way that the live TV tab shows only your own IPTV, or that it is at least
on top?"). Every order there can be, with every row hidden or shown, full or empty: what is shown first, where up and down lead, the names of the rows beside, and what loads when."""
import itertools
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from onyx_looks import holds

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
LISTS, NAMES = ('5041', '5042', '5043'), ('ערוצים', 'רדיו', 'ערוצי ה-IPTV שלי')
ORDERS = [None] + [o for n in range(4) for o in itertools.permutations(range(3), n)]
CHIP = '9148'
NOTHING = 'special://skin/extras/none.xsp'


def settings(order):
    """What is true of the skin's settings once that order was chosen (None: nothing was)."""
    if order is None:
        return set()
    return {'Skin.HasSetting(POVILOrdered_live)'} | {'String.IsEqual(Skin.String(POVILSlot_live_%d),%d)' % (place, row) for place, row in enumerate(order)}


class LiveRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = ET.parse(SKIN / 'xml/Home.xml').getroot()
        cls.controls = {}
        for c in root.iter('control'):
            cls.controls.setdefault(c.get('id'), c)
        cls.first = [next(c for c in root.iter('control') if c.get('description') == 'LvFirst_' + l) for l in LISTS]
        cls.above = [c for c in root.iter('control') if (c.get('description') or '').startswith('live: row ')]
        cls.chips = [c for c in root.iter('control') if c.get('type') == 'button' and any(k.text in LISTS for k in c.findall('ondown'))]
        cls.variables = {v.get('name'): [(x.get('condition') or '', x.text or '') for x in v] for v in ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot().iter('variable')}
        cls.timers = {t.findtext('name'): t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot().iter('timer')}

    def true(self, order, full=(), *more):
        true = settings(order) | {'String.IsEqual(Window(home).Property(povil.tab),live)'} | {'Integer.IsGreater(Container(%s).NumItems,0)' % LISTS[i] for i in full} | set(more)
        for c in self.above:
            if holds(c.findtext('visible'), true):
                true.add('Control.IsVisible(%s)' % c.get('id'))
        return true

    def cases(self):
        """(the order chosen, the rows that are shown in it, those of them with something in them, what is true then)"""
        for order in ORDERS:
            shown = (0, 1, 2) if order is None else order
            for n in range(len(shown) + 1):
                for full in itertools.combinations(shown, n):
                    yield order, shown, [i for i in shown if i in full], self.true(order, full)

    @staticmethod
    def leads(control, tag, true):
        return next((k.text for k in control.findall(tag) if not k.get('condition') or holds(k.get('condition'), true)), None)

    def test_the_first_one_with_something_in_it_is_shown_first(self):
        for order, shown, full, true in self.cases():
            now = [i for i in range(3) if holds(self.first[i].findtext('visible'), true)]
            self.assertEqual(now, full[:1] or list(shown[:1]), (order, full))

    def test_up_and_down_follow_the_order_and_pass_what_is_empty(self):
        for order, shown, full, true in self.cases():
            for i in full:
                k = full.index(i)
                c = self.controls[LISTS[i]]
                self.assertEqual(self.leads(c, 'ondown', true), LISTS[full[k + 1]] if k + 1 < len(full) else None, (order, full, i))
                self.assertEqual(self.leads(c, 'onup', true), LISTS[full[k - 1]] if k else CHIP, (order, full, i))

    def test_down_from_the_buttons_goes_to_the_first_one(self):
        self.assertEqual(len(self.chips), 7)
        for order, shown, full, true in self.cases():
            true |= {'Control.IsVisible(%s)' % c.get('id') for c in self.first if holds(c.findtext('visible'), true)}
            for c in self.chips:
                self.assertEqual(self.leads(c, 'ondown', true), LISTS[(full or shown)[0]] if shown else None, (order, full, c.get('id')))

    def test_the_names_beside_are_of_the_rows_beside(self):
        states = {l: [c for c in self.controls.values() if c.get('description') == 'LvOn_' + l][0].get('id') for l in LISTS}
        for order, shown, full, true in self.cases():
            for i in full:
                now = true | {'Control.IsVisible(%s)' % states[LISTS[i]], 'Control.IsVisible(%s)' % ('870130' if i == 1 else '870098')}
                k = full.index(i)
                below, over = full[k + 1:k + 2], full[k - 1:k] if k else []
                for name, row, what in (('LvNextTitle', below, NAMES), ('LvPrevTitle', over, NAMES), ('LvNextId', below, LISTS), ('LvPrevId', over, LISTS)):
                    said = next((t for c, t in self.variables[name] if c and re.search(r'87006[345]', c) and holds(c, now)), '')
                    self.assertEqual(said, what[row[0]] if row else '', (order, full, i, name))

    def loads(self, i, true):
        return bool(next((t for c, t in self.variables['POVIL_Path_' + LISTS[i]] if not c or holds(c, true)), ''))

    def test_the_first_row_loads_with_the_tab_the_others_when_somebody_goes_down_and_a_hidden_one_never(self):
        empty = lambda *names: {'String.IsEmpty(Window(home).Property(%s))' % n for n in names}
        always = {'true', 'System.AddonIsEnabled(plugin.program.kodipovilwizard)'} | empty('povil.retry.5041', 'povil.retry.5042')
        for order in ORDERS:
            shown = (0, 1, 2) if order is None else order
            true = self.true(order) | always
            self.assertEqual([i for i in range(3) if self.loads(i, true | empty('povil.tab.live', 'povil.deep.live'))], [], order)
            self.assertEqual([i for i in range(3) if self.loads(i, true | empty('povil.deep.live'))], sorted(shown[:1]), order)
            self.assertEqual([i for i in range(3) if self.loads(i, true)], sorted(shown), order)
            self.assertEqual([i for i in range(3) if self.loads(i, true | {'Skin.HasSetting(POVILChild)'})], [], order)
            for i in range(3):          # what it held before it was hidden goes, too
                now = next((t for c, t in self.variables['POVIL_Path_' + LISTS[i]] if not c or holds(c, true | {'Integer.IsGreater(Container(%s).NumItems,0)' % LISTS[i]})), '')
                self.assertEqual(now == NOTHING, i not in shown, order)
            for i in (0, 1):          # a row that answered nothing is asked again, but not one that nobody asked yet
                again = self.timers['povil_retry_' + LISTS[i]].findtext('start')
                here = true | {'Window.IsActive(home)'}
                self.assertEqual(holds(again, here), i in shown, order)
                self.assertEqual(holds(again, here | empty('povil.deep.live')), i in shown[:1], order)

    def test_when_the_first_row_stays_empty_the_others_come_by_themselves(self):
        """Nobody can go down to a row that is not there: without channels of one's own yet, the tab would stay empty."""
        t = self.timers['povil_live_first']
        waiting = {'Window.IsActive(home)', 'String.IsEmpty(Window(home).Property(povil.deep.live))'}
        for order in ORDERS[:1] + [o for o in ORDERS[1:] if o]:
            i = (order or (0,))[0]
            true = self.true(order) | waiting
            self.assertTrue(holds(t.findtext('start'), true), order)
            self.assertFalse(holds(t.findtext('stop'), true), 'it waits a little')
            self.assertTrue(holds(t.findtext('stop'), true | {'Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(povil_live_first),4)'}), order)
            for less in (self.true(order, [i]) | waiting, true | {'Container(%s).IsUpdating' % LISTS[i]}, true | {'Skin.HasSetting(POVILChild)'}, true - waiting):
                self.assertFalse(holds(t.findtext('start'), less), order)
                self.assertTrue(holds(t.findtext('stop'), less), order)
                self.assertFalse(holds(t.find('onstop').get('condition'), less), order)
            self.assertTrue(holds(t.find('onstop').get('condition'), true))
        self.assertEqual(t.findtext('onstop'), 'SetProperty(povil.deep.live,1,home)')

    def test_a_place_that_lost_its_row_lets_go_of_it(self):
        """In the other tabs a list shows another row when the order changes. Kodi leaves in a list what it held when its address becomes empty: a row that was hidden,
        or one of the viewer's own that was deleted, stayed at the bottom without a name until the next start (seen in the lab, 26 December 2026)."""
        said = {x.get('name'): x.text or '' for x in ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot().iter('expression')}
        lists = {}
        for name, text in said.items():
            m, place = re.fullmatch(r'POVIL_Shows_(\d+)_\d+', name), re.search(r'POVILSlot_([a-z]+)_(\d+)', text)
            if m and place:
                lists[m[1]] = place[1], int(place[2])
        many = {t: sum(tab == t for tab, _ in lists.values()) for t, _ in lists.values()}
        self.assertEqual(many, {'movies': 6, 'tv': 6, 'kids': 6, 'favourites': 8})
        self.assertIn('<smartplaylist type="movies">', (SKIN / 'extras/none.xsp').read_text(encoding='utf-8'))
        for l, (tab, place) in lists.items():
            values = [(re.sub(r'\$EXP\[(\w+)\]', lambda m: '[%s]' % said[m[1]], c), t) for c, t in self.variables['POVIL_Path_' + l]]
            shows = lambda true: next((t for c, t in values if not c or holds(c, true)), '')
            still = 'Integer.IsGreater(Container(%s).NumItems,0)' % l
            paths = {'String.IsEmpty(Skin.String(POVILRow_%s_%d_path))' % (tab, n) for n in (1, 2, 3)}
            hidden = {'true', 'Skin.HasSetting(POVILOrdered_%s)' % tab, 'String.IsEmpty(Skin.String(POVILSlot_%s_%d))' % (tab, place)} | paths
            self.assertEqual(shows(hidden | {still}), NOTHING, l)
            self.assertEqual(shows(hidden), '', 'nothing is asked once it is empty')
            if place >= many[tab] - 3:          # the viewer's own rows are the last three of the build's order
                self.assertEqual(shows({'true', still} | paths), NOTHING, l)
                self.assertNotEqual(shows({'true', still} | paths - {'String.IsEmpty(Skin.String(POVILRow_%s_%d_path))' % (tab, place - many[tab] + 4)}), NOTHING, l)

    def test_the_editor_of_the_order_knows_the_tab(self):
        data = json.loads((SKIN / 'extras/povil_rows.json').read_text(encoding='utf-8'))
        tab = data['tabs'][-1]
        self.assertEqual((tab['id'], tab['name'], [r['title'] for r in tab['rows']], [r['custom'] for r in tab['rows']]), ('live', 'שידור חי', list(NAMES), [None] * 3))


if __name__ == '__main__':
    unittest.main()
