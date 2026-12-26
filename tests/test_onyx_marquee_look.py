"""Onyx 1.0.47 / Wizard 0.5.59: the first slice of the "marquee" look the owner chose (Dec 2026, from four mock-ups of
the home: "2 ... but far more invested, luxurious, perfect") and the build's plain list screens in the home's own look.

- The films' and the series' first row is a Top 10: the list's first ten titles, each beside its place in a giant hollow
  numeral -- a picture (gen_rank.py), gold on the title in focus. The Wizard's povil_rtl keeps the first povil_top titles
  of a flagged home row and drops the add-on's next-page item. QA Kodi: ten titles on both screens, "1" first on the
  right, whole (it was cut at the row's right end until the numeral ended inside its item's room).
- View 50 (gen_lists.py): POV's menus, the Wizard's menu, Kodi's favourites -- the home's backdrop, each line's picture
  in a small tile, the gold frame on the line in focus, one card of the focused line on the left; nothing overlaps.
- The Wizard's menu in the build's two colours (it was pure blue and yellow), without "Kodi POV IL -" before every line
  and without rows of "=====".
"""
import importlib.util
import re
import sys
import types
import unittest
from onyx_looks import of_the_look_before
from onyx_windows import classic
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
XML = SKIN / 'xml'
WIZARD = ROOT / 'plugin.program.kodipovilwizard'


class TopTen(unittest.TestCase):
    def setUp(self):
        self.includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        self.home = (XML / 'Home.xml').read_text(encoding='utf-8')

    def test_the_films_and_the_series_start_with_ten_ranked_titles(self):
        paths = dict(re.findall(r'<variable name="(POVIL_Path_\d+)">(.*?)</variable>', self.includes, re.S))
        # (Onyx 1.0.50: a row of its own, the week's most watched -- no other row of the screen shows that list)
        for rid, action in (('5011', 'trakt_movies_most_watched'), ('5021', 'trakt_tv_most_watched')):
            body = paths['POVIL_Path_' + rid]
            self.assertIn('action=%s&amp;povil_top=10&amp;' % action, body, rid)
            self.assertIn('povil_rtl=1', body, 'the Wizard cuts a flagged home row only')

    def test_a_slot_screen_draws_the_ranked_row_with_its_numerals(self):
        home = classic('Home.xml').read_text(encoding='utf-8')
        for rid in ('5011', '5021'):
            self.assertRegex(home, r'<include content="POVIL_Item_ranked"><param name="id" value="%s"/>' % rid)
        layout = re.search(r'<include name="POVIL_Item_ranked">(.*?</definition>)\s*</include>', self.includes, re.S).group(1)
        # (at rest and focused, each with a room for one digit and one for two -- Onyx 1.0.55)
        self.assertEqual(layout.count('$VAR[POVIL_RankImage]'), 4, 'at rest and focused')
        # When the Wizard supplies a place, its original order always wins.
        self.assertEqual(layout.count('!String.IsEmpty(ListItem.Property(povil_rank)) + '
                                      'Integer.IsGreaterOrEqual(ListItem.Property(povil_rank),'), 4)
        self.assertEqual(layout.count('Integer.IsLessOrEqual(ListItem.Property(povil_rank),30)'), 2)

    def test_standalone_rank_uses_each_tile_position_and_keeps_wizard_priority(self):
        tree = ET.fromstring(self.includes)
        image = tree.find("variable[@name='POVIL_RankImage']")
        explicit, native = image.findall('value')
        self.assertEqual(explicit.get('condition'), '!String.IsEmpty(ListItem.Property(povil_rank))')
        self.assertEqual(explicit.text, 'povil/rank/$INFO[ListItem.Property(povil_rank)].png')
        self.assertIsNone(native.get('condition'))
        self.assertEqual(native.text, 'povil/rank/$INFO[ListItem.CurrentItem].png')
        layout = tree.find("include[@name='POVIL_Item_ranked']")
        for tag in ('focusedlayout', 'itemlayout'):
            ranks = layout.findall(".//%s//control[@description='rank']" % tag)
            self.assertEqual(len(ranks), 2)
            for control, (lo, hi) in zip(ranks, ((1, 9), (10, 30))):
                visible = control.findtext('visible')
                self.assertIn('!ListItem.IsParentFolder', visible)
                self.assertIn('new_page=', visible)
                self.assertIn('Page&url=', visible)
                self.assertIn(' | [String.IsEmpty(ListItem.Property(povil_rank)) + '
                              'Integer.IsGreaterOrEqual(ListItem.CurrentItem,%d) + '
                              'Integer.IsLessOrEqual(ListItem.CurrentItem,%d)' % (lo, hi), visible)

    def test_only_the_two_weekly_rows_get_the_ten_item_limit(self):
        root = ET.parse(classic('Home.xml')).getroot()
        ranked = {row.get('id'): row.find('content').get('limit')
                  for row in root.iter('control') if row.find("include[@content='POVIL_Item_ranked']") is not None}
        self.assertEqual(ranked, {'5011': '10', '5021': '10', '5091': None})
        for content in list(root.iter('content')) + list(ET.fromstring(self.home).iter('content')):
            if 'POVIL_Path_' in (content.text or '') and content.get('limit') == '10':
                self.assertIn(content.text, ('$VAR[POVIL_Path_5011]', '$VAR[POVIL_Path_5021]'))
                self.assertEqual(content.get('browse'), 'never', 'Kodi would add its own eleventh tile')

    def test_standalone_hero_shows_the_same_rank_and_skips_navigation(self):
        hero = ET.fromstring(self.includes).find("variable[@name='POVIL_HeroEpisode']")
        for cid, last in ((5011, 10), (5021, 10), (5091, 30)):
            position = 'Container(%d).CurrentItem' % cid
            values = [v for v in hero if '$INFO[%s]' % position in (v.text or '')]
            self.assertEqual(len(values), 1)
            condition = values[0].get('condition')
            self.assertIn(' + String.IsEmpty(Container(%d).ListItem.Property(povil_rank))' % cid, condition)
            self.assertIn('Integer.IsLessOrEqual(%s,%d)' % (position, last), condition)
            self.assertIn('new_page=', condition)
            self.assertIn('Page&url=', condition)
            self.assertIn('!Container(%d).ListItem.IsParentFolder' % cid, condition)

    def test_the_numeral_ends_inside_its_items_own_room(self):
        """A list cuts what it draws at its edge: the first place's numeral stood past the row's right end (QA Kodi)."""
        layout = re.search(r'<include name="POVIL_Item_ranked">(.*?</definition>)\s*</include>', self.includes, re.S).group(1)
        step = int(re.search(r'<itemlayout width="(\d+)"', layout).group(1))
        pad = int(re.search(r'<control type="group">\s*<left>(\d+)</left>', layout).group(1))
        rooms = re.findall(r'description="rank">\s*<left>(\d+)</left><top>-?\d+</top><width>(\d+)</width>', layout)
        self.assertEqual(len(rooms), 4)
        for left, width in rooms:
            self.assertLessEqual(pad + int(left) + int(width), step)

    def test_the_numerals_are_pictures_white_on_clear(self):
        for n in range(1, 31):
            self.assertTrue((SKIN / ('media/povil/rank/%d.png' % n)).is_file(), n)
        source = (ROOT / 'tools/skin_onyx/gen_rank.py').read_text(encoding='utf-8')
        self.assertIn('LAST = 30', source)


class EveryRowUnderTheTopTen(unittest.TestCase):
    """Onyx 1.0.50. The owner, hours after 1.0.47: "I do not see the rows that were under it -- new films, popular
    films, the same on the series -- as if they vanished". 1.0.47 had put the Top 10 in the place of each screen's
    first row. Now it is a row of its own, pinned first, and each screen's rows are what they were before 1.0.47.
    QA Kodi: films -- "10 הנצפים ביותר השבוע", then "פופולריים עכשיו" (21), "טרנדיים השבוע"; series the same way."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / 'tools/skin_onyx'))
        try:
            import gen_home as GH
        finally:
            sys.path.pop(0)
        self.H = GH

    def test_the_screens_rows_are_the_ones_they_had(self):
        rows = {t['id']: t['rows'] for t in self.H.TABS}
        self.assertEqual([(r[0], r[2]) for r in rows['movies'][:3]],
                         [('פופולריים עכשיו', 'poster'), ('טרנדיים השבוע', 'landscape'), ('ממשיכים לצפות', 'landscape')])
        self.assertEqual([(r[0], r[2]) for r in rows['tv'][:3]],
                         [('טרנדיות עכשיו', 'poster'), ('פופולריות', 'landscape'), ('הפרק הבא', 'landscape')])
        self.assertNotIn('povil_top', rows['movies'][0][1] + rows['tv'][0][1])

    def test_the_top_ten_is_a_row_of_its_own_pinned_first(self):
        H = self.H
        self.assertEqual(sorted(H.PINNED), ['movies', 'tv'])
        for ti, tab in enumerate(H.TABS):
            if tab['id'] not in H.PINNED:
                self.assertEqual((H.order_rows(tab), H.order_slot(tab, 2)), (len(tab['rows']), 2))
                continue
            row = tab['rows'][H.PINNED[tab['id']]]
            self.assertEqual(row[2:], ('ranked', False))
            self.assertIn('most_watched&povil_top=10', row[1])
            self.assertEqual(H.candidates(ti, 0), [(H.PINNED[tab['id']], 'true')])
            self.assertEqual([i for i, _w in H.candidates(ti, 1)], list(range(H.order_rows(tab))))
            self.assertEqual(H.order_slot(tab, 0), 1)
            # the build's order: the screen's rows as they were, one slot down
            self.assertEqual(H.shows_raw(ti, 1, 0), '[!Skin.HasSetting(POVILOrdered_%s) | String.IsEqual(Skin.String(POVILSlot_%s_0),0)]'
                             % (tab['id'], tab['id']))

    def test_the_order_window_and_the_wizards_list_are_of_the_rows_under_it(self):
        import json
        order = (XML / 'Custom_POVILOrder.xml').read_text(encoding='utf-8')
        self.assertNotIn('הנצפים ביותר השבוע', order)
        self.assertNotIn('הנצפות ביותר השבוע', order)
        data = json.loads((SKIN / 'extras/povil_rows.json').read_text(encoding='utf-8'))
        films = next(t for t in data['tabs'] if t['id'] == 'movies')
        self.assertEqual([r['title'] for r in films['rows'][:3]], ['פופולריים עכשיו', 'טרנדיים השבוע', 'ממשיכים לצפות'])
        self.assertEqual(len(films['rows']), 6)
        # a place's name in the skin's own window is read from the slot that draws it
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        first = re.search(r'<variable name="POVIL_OrderSlot_5012">(.*?)</variable>', includes, re.S).group(1)
        self.assertIn('>מקום 1: פופולריים עכשיו</value>', first)
        self.assertNotIn('<variable name="POVIL_OrderSlot_5011">', includes)


class InnerScreens(unittest.TestCase):
    """Onyx 1.0.51 / Wizard 0.5.61: Kodi's TV channels window (gen_pvr.py) and the add-on browser in the home's look."""

    def test_the_tv_channels_window_keeps_what_kodi_asks_of_it(self):
        window = ET.parse(str(XML / 'MyPVRChannels.xml')).getroot()
        self.assertEqual(window.findtext('defaultcontrol'), '50')
        lists = [c for c in window.iter('control') if c.get('id') == '50']
        self.assertEqual(len(lists), 1)
        self.assertEqual(lists[0].findtext('onleft'), '9000', 'the side blade: groups, hidden channels')
        self.assertIn('PVRSideBlade', [i.text for i in window.iter('include')])
        self.assertEqual(len([c for c in window.iter('control') if c.get('id') == '29']), 1, 'the group\'s name')
        text = (XML / 'MyPVRChannels.xml').read_text(encoding='utf-8')
        self.assertNotIn('System.Time', text, 'the skin draws the clock over every window')
        for info in ('ListItem.ChannelNumberLabel', 'Container(50).ListItem.NextTitle', 'Container(50).ListItem.Progress',
                     '<control type="videowindow">'):
            self.assertIn(info, text)
        self.assertTrue((XML / 'MyPVRChannels.xml').is_file())

    def test_the_add_on_browser_uses_the_list_view_and_the_home_s_buttons(self):
        text = (XML / 'AddonBrowser.xml').read_text(encoding='utf-8')
        self.assertEqual(text.count('<include condition="true">View_50_POVIL_Addons</include>'), 1)
        self.assertNotIn('SettingsButton', text)
        self.assertNotIn('<include>Header</include>', text)
        self.assertEqual(text.count('povil/pill48.png</texturefocus>'), 6)
        self.assertEqual(len(re.findall(r'<control type="fixedlist" id="50"', text)), 0)
        sys.path.insert(0, str(ROOT / 'tools/skin_onyx'))
        try:
            import gen_lists as L
            import gen_home as GH
        finally:
            sys.path.pop(0)
        view = (XML / 'View_POVIL_List.xml').read_text(encoding='utf-8')
        card = re.search(r'<include name="View_50_POVIL_Addons">.*?description="card">\s*<left>(\d+)</left>', view, re.S)
        left = int(card.group(1))
        self.assertGreaterEqual(left - 28, L.SIDE_MENU, 'the card stands right of the side menu')
        self.assertLess(left + L.ADDONS_CARD + 28, 1920 - GH.MARGIN - L.LIST_W, 'and left of the list')

    def test_the_wizard_is_named_in_gold(self):
        self.assertIn('name="[COLOR FFD9B77E]Kodi POV IL Wizard[/COLOR]"', (WIZARD / 'addon.xml').read_text(encoding='utf-8'))


class BoldAndDark(unittest.TestCase):
    """Onyx 1.0.48, the second slice: bold names over the rows, the title's place under its name while a ranked row
    has the focus, the tile in focus a little further forward, and the picture darker where the words and rows stand.
    QA Kodi: "TOP 10 · מקום 2 בסרטים היום" in gold under the logo on the films' screen; the kids' screen unchanged in
    its words, darker behind them."""

    def setUp(self):
        self.includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        self.home = (XML / 'Home.xml').read_text(encoding='utf-8')

    def test_the_names_over_the_rows_are_bold(self):
        fonts = (XML / 'Font.xml').read_text(encoding='utf-8')
        default = fonts.split('<fontset id="Arial"')[0]
        self.assertRegex(default, r'<name>povil_row_title</name>\s*<filename>OnyxUI-Bold.ttf</filename>\s*<size>31</size>')
        self.assertRegex(default, r'<name>povil_hero</name>\s*<filename>OnyxUI-Bold.ttf</filename>')
        self.assertRegex(default, r'<name>povil_tab</name>\s*<filename>OnyxUI-SemiBold.ttf</filename>')
        self.assertIn('<name>povil_row_title</name>', fonts.split('<fontset id="Arial"')[1], 'the Arial set has it too')
        titles = re.findall(r'<font>(povil_row\w*)</font><align>right</align><aligny>center</aligny>\s*'
                            r'<textcolor>\$VAR\[POVIL_RowTitleColor_\d+\]', classic('Home.xml').read_text(encoding='utf-8'))
        self.assertGreater(len(titles), 30)
        self.assertEqual(set(titles), {'povil_row_title'})

    def test_the_place_of_a_ranked_title_under_its_name(self):
        body = re.search(r'<variable name="POVIL_HeroEpisode">(.*?)</variable>', self.includes, re.S).group(1)
        values = re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body.replace('"/>', '"></value>'))
        films = [(c, v) for c, v in values if v == 'מקום $INFO[Container(5011).ListItem.Property(povil_rank)] בבילד השבוע']
        series = [(c, v) for c, v in values if v == 'מקום $INFO[Container(5021).ListItem.Property(povil_rank)] בבילד השבוע']
        self.assertEqual((len(films), len(series)), (1, 1))
        for cond, _v in films + series:
            self.assertIn('!String.IsEmpty(Container(50', cond, 'only a title that has a place')
        # before the row's own "nothing" value: Kodi takes the first value whose condition holds
        first_plain = next(i for i, (c, v) in enumerate(values) if v == '' and 'Control.HasFocus(5011)' in c)
        self.assertLess(values.index(films[0]), first_plain)
        # a service's ranked row says the place without "TOP 10" (it lists twenty)
        self.assertTrue(any(v == 'מקום $INFO[Container(5091).ListItem.Property(povil_rank)] היום' for _c, v in values))

    def test_the_tile_in_focus_comes_further_forward_inside_its_room(self):
        sys.path.insert(0, str(ROOT / 'tools/skin_onyx'))
        try:
            import gen_home as GH
        finally:
            sys.path.pop(0)
        self.assertEqual(GH.FOCUS_ZOOM, {'poster': 108, 'landscape': 106, 'square': 106})
        layout = re.search(r'<include name="POVIL_Item_poster">(.*?</definition>)\s*</include>', self.includes, re.S).group(1)
        self.assertIn('effect="zoom" start="100" end="104"', layout)
        for kind, zoom in GH.FOCUS_ZOOM.items():
            g = GH.GEOM[kind]
            # the gold frame (the tile's own edge) stays inside the list's padding at full zoom
            self.assertLessEqual(g['w'] * (zoom - 100) / 200.0, GH.PAD, kind)

    def test_the_picture_is_darker_where_the_words_and_the_rows_stand(self):
        shades = re.findall(r'<control type="image" description="(hero shade[^"]*|rows shade[^"]*)">\s*<left>[-\d]+</left>'
                            r'<top>[-\d]+</top><width>\d+</width><height>\d+</height>\s*<texture([^>]*)>', self.home)
        names = [name for name, _attr in shades]
        self.assertEqual(names, ['hero shade'])
        shade = ET.fromstring(self.home).find(".//control[@description='hero shade']")
        self.assertEqual(shade.findtext('texture'), 'povil/finish/stage.png')
        self.assertTrue((SKIN / 'media' / shade.findtext('texture')).is_file())


class HeroButtons(unittest.TestCase):
    """Onyx 1.0.49, the third part: "play" and "more information" under the title, at the head of the chips' row on
    the films', the series' and the kids' screens. They act on the first row's title -- the one the hero shows while
    the focus is above the rows. QA Kodi: Down from the tab lands on "ניגון", Left goes to "מידע נוסף" and on to
    Netflix, Up from the row comes back to "ניגון"; "מידע נוסף" opened the information screen of the row's title."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / 'tools/skin_onyx'))
        try:
            import gen_home as GH
        finally:
            sys.path.pop(0)
        self.H = GH
        self.home = ET.parse(str(XML / 'Home.xml')).getroot()
        self.by_id = {c.get('id'): c for c in self.home.iter('control') if c.get('id')}

    def test_two_buttons_at_the_rows_right_end_on_three_screens(self):
        H = self.H
        self.assertEqual(sorted(H.HERO_BUTTONS), ['kids', 'movies', 'tv'])
        chips = self.by_id['9100']
        order = [c.get('id') for c in chips.findall('control') if c.get('id')]
        for ti, tab in enumerate(H.TABS):
            if tab['id'] not in H.HERO_BUTTONS:
                continue
            play, info = str(H.hero_button(ti, 0)), str(H.hero_button(ti, 1))
            row = str(H.row_id(ti, 0))
            self.assertEqual(self.by_id[play].findtext('label'), H.HERO_BUTTONS[tab['id']])
            self.assertEqual(self.by_id[info].findtext('label'), 'מידע נוסף')
            self.assertEqual([o.text for o in self.by_id[play].findall('onclick')], ['SetFocus(%s)' % row, 'Action(Select)'])
            self.assertEqual([o.text for o in self.by_id[info].findall('onclick')], ['SetFocus(%s)' % row, 'Action(Info)'])
            # never on an empty or loading row: the list would not take the focus, and the press that follows
            # would press the button itself, again and again (review of 1.0.49)
            for button in (play, info):
                for click in self.by_id[button].findall('onclick'):
                    cond = click.get('condition') or ''
                    self.assertTrue(cond.startswith('Integer.IsGreater(Container(%s).NumItems,0) + '
                                                    '!Container(%s).IsUpdating + ![' % (row, row)), button)
            for button in (play, info):                   # (Onyx 5.0.1: they stand between their row and the next one -- test_onyx5_arrows.py)
                self.assertEqual((self.by_id[button].findtext('onup'), self.by_id[button].findtext('ondown')), ('SetFocus($VAR[F5above])', 'SetFocus($VAR[F5below])'))
            # XML order is left to right: the information button, then play -- the last of the screen's controls
            self.assertEqual(order.index(play), order.index(info) + 1)
            mine = [o for o in order if (self.by_id[o].findtext('visible') or '').startswith(H.tab_cond(tab))]
            self.assertEqual(mine[-1], play, tab['id'])

    def test_the_rows_and_the_tabs_land_on_play(self):
        text = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        for ti, tab in enumerate(self.H.TABS):
            if tab['id'] in self.H.HERO_BUTTONS:
                body = re.search(r'<variable name="POVIL_FirstChip_%s">(.*?)</variable>' % tab['id'], text, re.S).group(1)
                self.assertEqual(re.findall(r'<value(?: condition="[^"]*")?>(\d+)</value>', body)[0],
                                 str(self.H.hero_button(ti, 0)))
                self.assertTrue(body.lstrip().startswith('<value>'), 'always: the button is always there')

    def test_what_to_watch_tonight_beside_them_while_the_wizard_is_enabled(self):
        """Onyx 1.0.50 / Wizard 0.5.60: the third button, left of "מידע נוסף" (XML order is left to right)."""
        H = self.H
        self.assertEqual(H.TONIGHT, {'movies': 'movie', 'tv': 'tv'})
        order = [c.get('id') for c in self.by_id['9100'].findall('control') if c.get('id')]
        for ti, tab in enumerate(H.TABS):
            cid = str(H.tonight_button(ti))
            if tab['id'] not in H.TONIGHT:
                self.assertNotIn(cid, self.by_id)
                continue
            button = self.by_id[cid]
            self.assertEqual(button.findtext('label'), 'מה רואים הערב?')
            self.assertEqual(button.findtext('onclick'),
                             'RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=tonight&kind=%s)' % H.TONIGHT[tab['id']])
            self.assertTrue(button.findtext('visible').endswith(' + System.AddonIsEnabled(plugin.program.kodipovilwizard)'))
            self.assertEqual(order.index(cid) + 1, order.index(str(H.hero_button(ti, 1))))
            self.assertEqual(button.findtext('ondown'), 'SetFocus($VAR[F5below])')

    def test_the_ids_are_the_buttons_alone(self):
        ids = [c.get('id') for c in self.home.iter('control') if c.get('id')]
        for ti, tab in enumerate(self.H.TABS):
            for n in (0, 1):
                self.assertEqual(ids.count(str(self.H.hero_button(ti, n))), 1 if tab['id'] in self.H.HERO_BUTTONS else 0)


class TopOfTheList(unittest.TestCase):
    """povil_rtl: a flagged home row whose address says povil_top=N keeps the list's first N titles."""

    def run_list(self, query, count=20, more=True):
        calls = {'items': None}
        plugin = types.SimpleNamespace(
            SORT_METHOD_UNSORTED=0, SORT_METHOD_NONE=0, SORT_METHOD_LABEL=1, SORT_METHOD_LABEL_IGNORE_THE=2,
            SORT_METHOD_TITLE=3, SORT_METHOD_TITLE_IGNORE_THE=4, SORT_METHOD_EPISODE=5, SORT_METHOD_VIDEO_SORT_TITLE=6,
            SORT_METHOD_VIDEO_SORT_TITLE_IGNORE_THE=7, SORT_METHOD_FULLPATH=8, SORT_METHOD_PLAYLIST_ORDER=9,
            addDirectoryItem=lambda *a, **k: True, addSortMethod=lambda *a, **k: None, setContent=lambda *a, **k: None,
            addDirectoryItems=lambda handle, items, total=0: calls.__setitem__('items', list(items)) or True,
            endOfDirectory=lambda *a, **k: None)

        class Item(object):
            def __init__(self, n):
                self.n, self.props = n, {}

            def setProperty(self, key, value):
                self.props[key] = value

            def getProperty(self, key):
                return self.props.get(key, '')

            def __getattr__(self, name):
                return lambda *a, **k: ''

        xbmc = types.SimpleNamespace(getSkinDir=lambda: 'skin.povil.onyx', getInfoLabel=lambda *a: '',
                                     getCondVisibility=lambda *a: False, log=lambda *a, **k: None, LOGINFO=1, LOGDEBUG=0)
        modules = {'xbmcplugin': plugin, 'xbmc': xbmc, 'xbmcgui': types.SimpleNamespace(ListItem=Item, Window=mock.MagicMock()),
                   'xbmcvfs': mock.MagicMock(), 'xbmcaddon': mock.MagicMock()}
        argv = ['plugin://plugin.video.pov/', '7', query]
        with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'argv', argv):
            spec = importlib.util.spec_from_file_location('povil_rtl_top_under_test', WIZARD / 'resources/libs/patches/povil_rtl.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with mock.patch.object(module, 'blur_art', lambda item: None):
                module.install(pov=True)
                for n in range(1, count + 1):
                    plugin.addDirectoryItem(7, 'plugin://plugin.video.pov/?mode=x&id=%d' % n, Item(n), True)
                if more:
                    plugin.addDirectoryItem(7, 'plugin://plugin.video.pov/?mode=build_movie_list&new_page=2', Item(0), True)
                plugin.endOfDirectory(7)
        return calls['items']

    def test_the_first_ten_last_first_and_no_more_tile(self):
        items = self.run_list('?mode=build_movie_list&action=tmdb_movies_popular&povil_top=10&povil_rtl=1')
        self.assertEqual([item.n for _u, item, _f in items], list(range(10, 0, -1)), 'the first ten, reversed for the row')
        self.assertEqual([item.props['povil_rank'] for _u, item, _f in items], [str(n) for n in range(10, 0, -1)])

    def test_a_row_without_the_word_keeps_its_whole_list(self):
        items = self.run_list('?mode=build_movie_list&action=tmdb_movies_popular&povil_rtl=1')
        self.assertEqual(len(items), 21, 'twenty titles and the "more" tile')

    def test_a_short_list_is_shown_whole(self):
        items = self.run_list('?mode=build_movie_list&action=x&povil_top=10&povil_rtl=1', count=4, more=False)
        self.assertEqual([item.n for _u, item, _f in items], [4, 3, 2, 1])


class ListScreens(unittest.TestCase):
    def test_view_50_is_the_home_s_own_in_the_three_windows(self):
        view = ET.parse(str(XML / 'View_POVIL_List.xml')).getroot()
        include = next(i for i in view.findall('include') if i.get('name') == 'View_50_POVIL')
        lists = [c for c in include.iter('control') if c.get('id') == '50']
        self.assertEqual(len(lists), 1)
        self.assertEqual(lists[0].get('type'), 'list')
        self.assertEqual(lists[0].findtext('viewtype'), 'list')
        for name in ('MyVideoNav.xml', 'MyFavourites.xml', 'MyPrograms.xml'):
            text = (XML / name).read_text(encoding='utf-8')
            self.assertEqual(text.count('<include condition="true">View_50_POVIL</include>'), 1, name)
            self.assertNotIn('<include condition="true">View_50</include>', text, name)
            self.assertEqual(len(re.findall(r'<control[^>]*\bid="50"', text)), 0, '%s: one list 50, the include\'s' % name)
        self.assertIn('<include file="View_POVIL_List.xml" />', (XML / 'Includes.xml').read_text(encoding='utf-8'))

    def test_the_card_and_the_list_do_not_overlap(self):
        sys.path.insert(0, str(ROOT / 'tools/skin_onyx'))
        try:
            import gen_lists as L
            import gen_home as GH
        finally:
            sys.path.pop(0)
        self.assertLess(L.CARD_LEFT + L.CARD + 140, 1920 - GH.MARGIN - L.LIST_W, 'the card (and its words) end before the list')

    def test_the_wizard_s_menu_in_the_build_s_colours(self):
        uservar = (WIZARD / 'uservar.py').read_text(encoding='utf-8')
        self.assertIn("COLOR1 = 'FFD9B77E'", uservar)
        self.assertIn("COLOR2 = 'FFF5F2EC'", uservar)
        self.assertIn("THEME1 = u'[COLOR {color2}]{{}}[/COLOR]'.format(color2=COLOR2)", uservar)
        self.assertNotIn('[COLOR yellow]', uservar.split('COLOR_LIMEGREEN')[0])
        directory = (WIZARD / 'resources/libs/common/directory.py').read_text(encoding='utf-8')
        body = directory.split('def add_separator(')[1].split('def add_file(')[0]
        self.assertIn("if middle == '':\n            return".replace('\n', '\n'), body.replace('\r\n', '\n'))
        self.assertNotIn('char * 40', body)


of_the_look_before(globals(),
                   'BoldAndDark.test_the_place_of_a_ranked_title_under_its_name',
                   'BoldAndDark.test_the_picture_is_darker_where_the_words_and_the_rows_stand',
                   'InnerScreens.test_the_add_on_browser_uses_the_list_view_and_the_home_s_buttons',
                   'TopTen.test_the_numeral_ends_inside_its_items_own_room')


if __name__ == '__main__':
    unittest.main()
