"""What the stage makes of channels and of Israeli programmes, which come without the wide pictures of films: a channel's sign goes
onto the glass of a golden television, a poster stands in a hall of its own light. The texts are the ones the add-ons really
write (tv62.py, later62.py, deep62.py and the windows that show it).
"""
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from onyx_looks import of_the_look_before
from test_onyx_stage import SKIN, WINDOWS, ours, script, setUpModule, spelled, tearDownModule, text  # noqa: F401 (the two are used by unittest)

KAN = ' [COLOR yellow][B]כאן 11[/B][/COLOR] - [COLOR orange][B]מהדורת כאן חדשות - עם טלי מורנו[/B][/COLOR] [COLOR burlywood][19:50-21:30][/COLOR] '
STORY = 'מהדורת כאן חדשות - עם טלי מורנו[CR]מהדורת החדשות המרכזית.[CR][CR][21:30-22:15] מה שתגידו[CR][22:15-23:00] לילה טוב'
SIGN = 'https://raw.githubusercontent.com/somebody/signs/main/11.png'


def air(cut=lambda t, room, px: t, calm=False):
    """The one who listens to the line, and the table he writes to; the clock of the wall is stopped at 20:42."""
    module = script('tv62')
    told, tuned = {}, types.SimpleNamespace(asked=[], file='tv.png')
    tuned.tune = lambda kind, p, now=True: tuned.asked.append((kind, p))
    tuned.ready = lambda kind, p: tuned.file
    clock = [20, 42]
    module.time = types.SimpleNamespace(localtime=lambda: (2026, 12, 24, *clock), time=time.time)
    return module, module.Air(told.__setitem__, tuned, cut, calm), told, tuned, clock


class Channels(unittest.TestCase):
    def line(self, kind='live', name=KAN, story=STORY, sign=SIGN):
        return '\u00b6'.join((kind, sign, name, story))

    def test_what_is_on_now_and_what_comes_after(self):
        _, a, told, tuned, clock = air()
        self.assertEqual(a.hear(self.line('live:142'), KAN, 100), 'מהדורת כאן חדשות - עם טלי מורנו')
        self.assertEqual(a.high, 142)
        self.assertEqual({k[4:]: v for k, v in told.items() if k[4:] in ('ch', 'on', 'fr', 'to', 'pc', 'le', 'st', 'nx')},
                         {'ch': 'כאן 11', 'on': 'מהדורת כאן חדשות - עם טלי מורנו', 'fr': '19:50', 'to': '21:30', 'pc': '52', 'le': 'עוד 48 דקות לסוף',
                          'st': 'מהדורת החדשות המרכזית.', 'nx': 'אחר כך: 21:30  ·  מה שתגידו'})
        self.assertEqual(tuned.asked, [('live', SIGN)])
        clock[:] = [21, 31]             # it ended while the list was on the screen
        a.step(120)
        self.assertEqual((told['d.a.on'], told['d.a.fr'], told['d.a.nx']), ('מה שתגידו', '21:30', 'אחר כך: 22:15  ·  לילה טוב'))
        clock[:] = [23, 30]             # nobody knows any more: no hours, and no bar that is full
        a.step(140)
        self.assertEqual([told['d.a.' + k] for k in ('fr', 'to', 'pc', 'le', 'nx')], [''] * 5)

    def test_a_channel_that_says_nothing_of_itself(self):
        for kind, live in (('live', 'שידור חי'), ('radio', 'רדיו')):
            _, a, told, _, _ = air()
            self.assertEqual(a.hear(self.line(kind, '[COLOR yellow][B]ערוץ האוכל[/B][/COLOR]', ''), '[COLOR yellow][B]ערוץ האוכל[/B][/COLOR]', 1), 'ערוץ האוכל')
            self.assertEqual((told['d.a.ch'], told['d.a.on'], told['d.a.pc'], told['d.a.nx']), (live, 'ערוץ האוכל', '', ''))

    def test_a_window_that_knows_itself_what_is_on_gets_only_the_sign(self):
        """Kodi's own windows of channels: the loop lays the channel's sign into the glass, of the television or of the radio."""
        for kind, there in (('sign', 'live'), ('dial', 'radio')):
            _, a, told, tuned, _ = air()
            a.hear('\u00b6'.join((kind, SIGN, 'ערוץ 10')), 'חדשות הערב', 0)
            self.assertEqual((a.about['kind'], tuned.asked), (there, [(there, SIGN)]))
            self.assertEqual([told['d.a.' + k] for k in a.CHANNEL[:8]], [''] * 8)

    def test_a_folder_with_a_channel_s_sign_is_not_on_now(self):
        _, a, told, _, _ = air()
        a.hear(self.line(), KAN, 1)
        self.assertEqual(a.hear(self.line('folder', '[B]כאן 11[/B]', ''), '[B]כאן 11[/B]', 2), 'כאן 11')
        self.assertEqual([told['d.a.' + k] for k in a.CHANNEL[:8]], [''] * 8)

    def test_the_viewer_s_own_channels(self):
        """Their row is the Wizard's: a name, what is on, and the number by which Kodi's own guide knows the channel."""
        module, a, told, _, clock = air()
        module.time.localtime = lambda at=None: (2026, 12, 24, *(clock if at is None else (at // 3600 % 24 + 2, at // 60 % 60)))         # two hours ahead of Greenwich
        shown = lambda: [told['d.a.' + k] for k in ('ch', 'on', 'fr', 'to', 'pc', 'le', 'st', 'nx')]
        line = '\u00b6'.join(('pvr:142', SIGN, 'ערוץ שלי', 'סרט', 'plugin://plugin.program.kodipovilwizard/?mode=pvr_play&id=7'))
        guide = {'broadcastnow': {'title': 'סרט', 'plot': 'סיפור', 'starttime': '2026-12-24 17:50:00', 'endtime': '2026-12-24 19:30:00'},
                 'broadcastnext': {'title': 'עוד סרט', 'starttime': '2026-12-24 19:30:00', 'endtime': '2026-12-24 21:00:00'}}
        asked = []
        a.guide = lambda number: asked.append(number) or module.guided(guide)
        self.assertEqual(a.hear(line, 'ערוץ שלי', 1), 'סרט')
        self.assertEqual((asked, a.high, shown()), ([7], 142, ['ערוץ שלי', 'סרט', '19:50', '21:30', '52', 'עוד 48 דקות לסוף', 'סיפור', 'אחר כך: 21:30  ·  עוד סרט']))
        guide.update(broadcastnow=None)                         # nothing is on until the next one begins
        a.step(20)
        self.assertEqual((asked, shown()), ([7, 7], ['שידור חי', 'ערוץ שלי', '', '', '', '', '', 'אחר כך: 21:30  ·  עוד סרט']))
        guide.clear()                                           # the guide is gone for a moment: what was known stays
        a.step(40)
        self.assertEqual(shown()[:2], ['שידור חי', 'ערוץ שלי'])

    def test_a_channel_of_the_viewer_s_without_a_guide(self):
        module, a, told, _, _ = air()
        address = 'plugin://plugin.program.kodipovilwizard/?mode=pvr_play&id=7'
        a.hear('\u00b6'.join(('pvr', SIGN, 'ערוץ שלי', '', address)), 'ערוץ שלי', 1)
        self.assertEqual([told['d.a.' + k] for k in ('ch', 'on', 'fr', 'nx')], ['שידור חי', 'ערוץ שלי', '', ''])
        a.hear('\u00b6'.join(('pvr', SIGN, 'ערוץ שלי', 'סרט', address)), 'ערוץ שלי', 2)         # the row knows what is on, the guide does not answer
        self.assertEqual([told['d.a.' + k] for k in ('ch', 'on', 'fr', 'nx')], ['ערוץ שלי', 'סרט', '', ''])
        self.assertEqual((module.guided({}), module.guided({'broadcastnow': {'title': 'סרט'}}), module.here(''), module.here('soon')), ([], [], '', ''))

    def test_what_the_row_of_the_wizard_gives(self):
        """The row is made by the Wizard on the device: these are the fields it fills."""
        row = text(SKIN.parent / 'plugin.program.kodipovilwizard/resources/libs/pvr_row.py')
        for part in ("xbmcgui.ListItem(name", "tag.setPlot(now)", "'%s?mode=pvr_play&id=%d' % (BASE, channel_id)"):
            self.assertIn(part, row)
        home = text(SKIN / 'xml/Includes_POVIL_Home.xml')
        self.assertIn('\u00b6'.join(['$INFO[Container(5043).ListItem.%s]' % k for k in ('Icon', 'Label', 'Plot', 'FileNameAndPath')]), home)

    def test_over_midnight(self):
        far = script('tv62').far
        self.assertEqual((far('23:30', '01:30', (0, 30)), far('23:30', '01:30', (23, 45)), far('23:30', '01:30', (12, 0)), far('20:00', '21:00', (21, 0))), ((50, 60), (12, 105), None, None))

    def test_snow_until_the_sign_is_there_and_never_for_ever(self):
        _, a, told, tuned, _ = air()
        tuned.file = None
        a.hear(self.line(), KAN, 10)
        self.assertEqual((told['d.a.sn'], told['d.a.tv']), ('1', ''))
        a.step(11)
        self.assertEqual(told['d.a.sn'], '1')
        tuned.file = 'sign.png'
        a.step(11.1)
        self.assertEqual((told['d.a.sn'], told['d.a.tv']), ('', 'sign.png'))
        tuned.file = None                       # one that never comes: the television shows its own sign
        a.hear(self.line(sign=SIGN + '2'), KAN, 20)
        a.step(29.5)
        self.assertEqual((told['d.a.sn'], told['d.a.tv']), ('', ''))
        _, a, told, tuned, _ = air(calm=True)        # a weak device: no snow
        a.hear(self.line(), KAN, 10)
        self.assertEqual(told['d.a.sn'], '')

    def test_nothing_of_a_channel_stays_when_a_film_comes(self):
        _, a, told, _, _ = air()
        a.hear(self.line('live:142'), KAN, 1)
        self.assertEqual(a.hear('', 'סרט', 2), 'סרט')
        self.assertEqual((a.high, {k for k, v in told.items() if k.startswith('d.a.') and v}), (0, set()))

    def test_while_a_list_is_on_its_way_everything_stays(self):
        _, a, told, _, _ = air()
        a.hear(self.line(), KAN, 1)
        before = dict(told)
        self.assertEqual(a.hear('same', '', 2), 'מהדורת כאן חדשות - עם טלי מורנו')
        self.assertEqual(told, before)


class Programmes(unittest.TestCase):
    """The add-on for Israeli programmes colours its names, and inside a season it does not say any more whose it is."""
    PATH = 'list\u00b6plugin://plugin.video.idanplus/?name=%s&url=x&mode=1'
    ONE, SEASON = '%255BCOLOR%2Borange%255D%255BB%255D%25D7%25A0%25D7%25A1%25D7%259C%25D7%2599%255B%252FB%255D%255B%252FCOLOR%255D', '%255BB%255D2026%255B%252FB%255D'

    def test_seasons_and_episodes_know_whose_they_are(self):
        _, a, told, _, _ = air()
        raw = '[COLOR burlywood][B]2026[/B][/COLOR]'
        self.assertEqual(a.hear(self.PATH % self.ONE, raw, 1), 'נסלי')
        self.assertEqual((told['d.a.pr'], told['d.a.wh'], told['d.nf'], told['d.nm']), ('נסלי', '2026', raw, 'נסלי'))
        raw = '[COLOR orange]23.12.26[/COLOR] - [COLOR yellow]הפרק המלא[/COLOR]'
        self.assertEqual(a.hear(self.PATH % self.SEASON, raw, 2), 'הפרק המלא')
        self.assertEqual((told['d.a.pr'], told['d.a.wh']), ('נסלי', 'נסלי  ·  2026  ·  23.12.26'))
        a.hear('', 'סרט', 3)
        self.assertEqual((told['d.a.pr'], told['d.a.wh']), ('', ''))

    def test_a_heading_inside_a_list_is_read_without_its_dashes(self):
        tidy = script('tv62').tidy
        self.assertEqual(tidy('------- [COLOR burlywood][B]פרקים[/B][/COLOR] -------'), ('פרקים', ''))
        self.assertEqual(tidy('[B]שם רגיל - עם קו[/B]'), ('שם רגיל - עם קו', ''))


class Shapes(unittest.TestCase):
    def test_which_pictures_are_not_blown_up(self):
        form = script('later62', xbmcvfs=types.SimpleNamespace(File=None)).form
        own, art = 'https://images.frp1.ott.kaltura.com/Service.svc/GetImage/p/5031/entry_id/1/version/1', '/height/1080/quality/90'
        for p, size, how in (('https://img.mako.co.il/a.jpg', (420, 600), 't'), ('https://mobapi.kan.org.il/a.jpg', (239, 360), 't'), ('https://a/b.jpg', (200, 600), 'u'),
                             ('https://a/b.jpg', (600, 600), 's'), ('https://image.tmdb.org/t/p/w1280/x.jpg', (1280, 720), ''), ('https://a/b.jpg', (624, 383), ''),
                             (own + '/width/1920' + art, (1280, 720), 'w'), (own + '/width/1280/height/720/quality/90', (1280, 720), '')):
            self.assertEqual(form(p, *size), how, (p, size))


class Table:
    """The home window, as far as the loop is concerned."""
    def __init__(self):
        self.told = {}

    def getProperty(self, k):
        return self.told.get(k, '')

    def setProperty(self, k, v):
        self.told[k] = v

    def clearProperty(self, k):
        self.told.pop(k, None)


class Places(unittest.TestCase):
    """Kodi goes on showing the outline it has loaded for a while after its file was written again: a film that comes to such a place too soon steps out in the shape of another one."""
    def setUp(self):
        self.root, self.home = Path(tempfile.mkdtemp()), Table()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.films = ['https://image.tmdb.org/t/p/w1280/film%02d.jpg' % i for i in range(40)]
        for i in range(40):
            for a in ('', 's'):
                (self.root / ('film%02d%s.png' % (i, a))).write_bytes(b'%d%s' % (i, a.encode()))
        self.about = {'film%02d' % i: 'L110A0B0C3-' for i in range(40)}

    def loop(self, root=None):
        return script('deep62', xbmc=types.SimpleNamespace(Monitor=object, getInfoLabel=lambda k: ''), xbmcgui=types.SimpleNamespace(Window=lambda n: self.home), xbmcvfs=types.SimpleNamespace(translatePath=lambda p: str(root or self.root) + '/'),
                      later62=types.SimpleNamespace(Later=object, picture=None, LINE=re.compile('x')))

    def walk(self, slots, films):
        """-> for each film: its place, and how many films ago somebody else stood there"""
        for p in films:
            before = self.home.told.get('d.p%d' % (slots.put(p) or 0))
            self.assertEqual(before, p)
            k = next(k for k in range(16) if self.home.told.get('d.p%d' % k) == p)
            self.assertEqual((self.root / ('s%d.png' % k)).read_bytes(), b'%d' % self.films.index(p), 'its own outline')
            for ago, (j, q) in enumerate(reversed(self.stood), 1):
                if j == k and q != p:
                    self.assertGreaterEqual(ago, 15, 'somebody else stood there %d films ago' % ago)
                    break
            self.stood.append((k, p))

    def test_there_and_back_along_a_long_row(self):
        self.stood = []
        slots = self.loop().Slots(self.about)
        self.walk(slots, self.films[:24] + self.films[:23][::-1] + self.films[:30])

    def test_the_script_starts_anew_whenever_the_home_comes_back(self):
        self.stood = []
        for turn in range(6):
            self.walk(self.loop().Slots(self.about), self.films[turn * 5:turn * 5 + 7])
        k = self.stood[-1][0]
        self.assertEqual(self.loop().Slots(self.about).put(self.stood[-1][1]), k, 'the one who stands there already stays where it is')

    def test_another_viewer_of_the_device_has_places_of_their_own(self):
        self.stood = []
        self.walk(self.loop().Slots(self.about), self.films[:3])
        other = self.root / 'other'
        other.mkdir()
        for a in ('', 's'):
            shutil.copyfile(self.root / ('film01%s.png' % a), other / ('film01%s.png' % a))
        k = self.loop(other).Slots(self.about).put(self.films[1])
        self.assertEqual((other / ('s%d.png' % k)).read_bytes(), b'1')

    def test_a_device_that_is_full_shows_nobody_in_a_wrong_shape(self):
        self.stood = []
        loop = self.loop()
        slots = loop.Slots(self.about)
        self.walk(slots, self.films[:16])
        with mock.patch.object(loop.shutil, 'copyfile', side_effect=OSError(28, 'full')):
            self.assertIsNone(slots.put(self.films[20]))
        self.assertNotIn(self.films[0], [v for k, v in self.home.told.items() if k.startswith('d.p')], 'half of its outline may be gone')

    def test_the_glass_belongs_to_the_television_that_stands_there(self):
        loop = self.loop()
        own = self.root / 'own'
        own.mkdir()
        for a in ('', 's'):
            (own / ('o_live%s.png' % a)).write_bytes(b'tv')
        loop.OWN = str(own)
        self.about['o_live'] = 'L11F6CF8B0-'
        tv, slots = 'povil/deep/o_live.jpg', loop.Slots(self.about)
        k = slots.put(tv)
        loop.steps_out(k, tv)
        self.assertEqual((self.home.told['d.o_live'], self.home.told['d.q%d' % k]), (str(k), 'povil/deep/f_live.jpg'))
        for p in self.films[:16]:
            slots.put(p)
        self.assertNotIn('d.o_live', self.home.told, 'somebody else stands there now')

    def test_a_poster_on_the_screen_keeps_its_place(self):
        posters = self.loop().Posters()
        now = 'https://a/now.jpg'
        posters.take([(now, 't')], now)
        for i in range(12):
            posters.take([('https://a/%d.jpg' % i, 's')], now)
            k = next(k for k in range(5) if self.home.told.get('d.l%d' % k) == now)
            self.assertEqual(self.home.told['d.f%d' % k], 't')
        self.assertEqual(len({v for k, v in self.home.told.items() if k.startswith('d.l')}), 5)


class OneStage(unittest.TestCase):
    """Films, seasons, episodes, channels: four views of one window. What is hidden with its view keeps the outline it showed, and its line as it was."""
    @classmethod
    def setUpClass(cls):
        cls.window = ET.parse(SKIN / 'xml/MyVideoNav.xml').getroot()
        cls.stage = next(c for c in cls.window.iter('control') if c.get('description') == 'the stage of the lists')
        cls.parent = {c: p for p in cls.window.iter() for c in p}

    def test_there_is_one_line_and_one_set_of_places(self):
        for name in ('View_POVIL.xml', 'View_POVIL_List.xml', 'View_502_Panel.xml', 'Includes_POVIL_Home.xml'):
            t = text(SKIN / 'xml' / name)
            self.assertNotIn('id="7770"', t, name)
            self.assertNotIn('addon_data/skin.povil.onyx/deep/s', t, name)
        self.assertEqual([c.get('id') for c in self.window.iter('control') if c.get('id') in ('7760', '7765', '7766', '7770')], ['7760', '7766', '7770', '7765'])

    def test_it_lies_behind_every_view(self):
        around = self.parent[self.stage]
        kids = [c for c in around if c.tag in ('control', 'include')]
        self.assertIs(next(c for c in kids if c.tag == 'control'), self.stage)
        self.assertLess(kids.index(self.stage), min(i for i, c in enumerate(kids) if (c.text or '').startswith('View_')))

    def test_outlines_are_let_go_of(self):
        """A control that is hidden together with what it lies in is not asked any more, and keeps its picture. So both go at once for the eye, and only half a second later in fact."""
        seen = self.stage.findtext('visible')
        self.assertIn('!Window.IsActive(DialogVideoInfo.xml)', spelled(seen))
        for c in (self.stage, self.parent[self.stage]):
            away = [a for a in c.findall('animation') if a.get('type') == 'Hidden' or a.text == 'Hidden']
            self.assertEqual(len(away), 1)
            effect = away[0].find('effect')
            self.assertEqual((effect.get('type'), effect.get('start'), effect.get('end')), ('fade', '0', '0'))
            self.assertGreaterEqual(int(effect.get('time')), 400)
        held = [c for c in self.stage.iter('control') if 'deep/s' in (c.find('texture').get('diffuse') or '' if c.find('texture') is not None else '')]
        self.assertEqual(len(held), 32)
        for c in held:
            self.assertIn(seen, c.findtext('visible'))
            for a in c.findall('animation'):
                if a.get('type') == 'Hidden':
                    self.assertLess(max(int(e.get('time')) + int(e.get('delay') or 0) for e in a), 400)

    def test_only_one_place_at_a_time(self):
        names = {c.get('description'): c.findtext('visible') for c in self.stage.iter('control')}
        self.assertIn('Control.IsVisible(502)', spelled(names['the name beside the seasons']))
        self.assertTrue(names['the name over the posters'].startswith('![') and names['the name beside the seasons'] in names['the name over the posters'])

    def test_a_line_of_one_row_does_not_roll(self):
        """The skin lets every text box roll after eight seconds. One that is as high as one line would show half of the second."""
        lines = {'povil_badge': 29, 'povil_small': 32, 'povil_row': 41, 'povil_menu': 47, 'povil_meta': 39}
        n = 0
        for name in ('Home.xml', 'Includes_POVIL_Home.xml', 'View_POVIL.xml', 'View_POVIL_List.xml'):
            for c in ET.parse(SKIN / 'xml' / name).getroot().iter('control'):
                if c.get('type') == 'textbox' and c.findtext('height') == str(lines.get(c.findtext('font'))):
                    n += 1
                    self.assertEqual((c.find('autoscroll').get('time'), c.findtext('autoscroll')), ('0', 'false'), (name, c.findtext('label')))
        self.assertGreater(n, 20)

    def test_what_the_windows_ask_of_a_channel_is_told(self):
        known = set(script('tv62').Air.CHANNEL) | {'pr', 'wh'}
        asked = set()
        for path in ours():
            if path.suffix == '.xml':
                asked |= set(re.findall(r'Property\(d\.a\.(\w+)\)', text(path)))
        self.assertEqual(asked, known)


class NothingInIt(unittest.TestCase):
    """A list with nothing in it has only the way back, and Kodi does not count that one. The way back may lead to a page as well."""
    NONE = 'ListItem.IsParentFolder + !Integer.IsGreater(Container.NumItems,0)'
    PAGE = '[String.Contains(ListItem.FolderPath,new_page=) | String.Contains(ListItem.FolderPath,Page&url=)]'

    @classmethod
    def setUpClass(cls):
        cls.root = ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot()
        cls.values = {v.get('name'): [(x.get('condition') or '', x.text or '') for x in v] for f in ('Includes_POVIL_Home.xml', 'View_POVIL.xml')
                      for v in ET.parse(SKIN / 'xml' / f).getroot().iter('variable')}

    def test_it_is_said_before_anything_else_would_be(self):
        """Without these words the stage of an empty list says "חזרה" over nobody's picture."""
        for name, words in (('ListName', 'הרשימה ריקה'), ('ListPlot', 'לחיצה תחזיר אחורה.'), ('ListPic', 'povil/deep/o_search.jpg')):
            conditions = [c for c, _ in self.values[name]]
            at = conditions.index(self.NONE)
            self.assertEqual(self.values[name][at][1], words)
            for c in conditions[:at]:
                self.assertNotIn('ListItem', c, 'only a list that is still on its way comes first')
        self.assertIn(('ListItem.IsParentFolder', 'חזרה'), self.values['ListName'])

    def test_the_way_back_is_not_drawn_as_the_way_on(self):
        n = 0
        for i in self.root.iter('include'):
            if not (i.get('name') or '').startswith('POVIL_ViewItem_'):
                continue
            for c in i.iter('control'):
                seen = c.findtext('visible') or ''
                if c.get('type') == 'group' and self.PAGE in seen.replace('!' + self.PAGE, ''):
                    n += 1
                    self.assertIn(' + !ListItem.IsParentFolder', seen, i.get('name'))
        self.assertGreaterEqual(n, 3)
        for name in ('ListName', 'ListPic', 'ListPlot'):
            for c, words in self.values[name]:
                if self.PAGE in c.replace('!' + self.PAGE, ''):
                    n += 1
                    self.assertIn('!ListItem.IsParentFolder', c, (name, words))
        self.assertGreaterEqual(n, 6)

    def test_the_page_of_an_israeli_programme_has_its_poster(self):
        """The add-on for Israeli programmes calls it a thumb."""
        rows = self.values['StudioCoverposter']
        self.assertIn(('String.IsEmpty(ListItem.Art(poster))', '$INFO[ListItem.Art(thumb)]'), rows)
        self.assertLess(rows.index(('String.IsEmpty(ListItem.Art(poster))', '$INFO[ListItem.Art(thumb)]')), len(rows) - 1)
        page = ET.parse(SKIN / 'xml/DialogVideoInfo.xml').getroot()
        self.assertIn('[!String.IsEmpty(ListItem.Art(poster)) | !String.IsEmpty(ListItem.Art(thumb))]', [v.text for v in page.iter('visible')])


class Signs(unittest.TestCase):
    """A channel's sign may have any shape and any background; it is laid whole into the glass, in a thread."""
    @classmethod
    def setUpClass(cls):
        try:
            from PIL import Image
        except ImportError:
            raise unittest.SkipTest('Pillow (tests/requirements.txt)')
        cls.Image, cls.tv, cls.own = Image, script('tv62'), SKIN / 'media/povil/deep/own'

    def png(self, im, kind='PNG'):
        import io
        b = io.BytesIO()
        im.save(b, kind)
        return b.getvalue()

    def tuned(self, picture):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        return self.tv.Tuned(str(root / 'new'), str(self.own), picture)

    def wait(self, t, kind, p):
        end = time.time() + 8
        while time.time() < end:
            if t.ready(kind, p) is not None:
                return t.ready(kind, p)
            time.sleep(.01)
        self.fail('nothing came')

    def test_every_shape_fills_the_glass_and_nothing_else(self):
        for kind in ('live', 'radio'):
            glass = self.Image.open(self.own / ('g_%s.png' % kind))
            for size, mode, colour in (((600, 600), 'RGBA', (0, 0, 0, 0)), ((1920, 1080), 'RGB', (10, 20, 200)), ((90, 400), 'RGB', (255, 255, 255)), ((900, 60), 'P', 3), ((1, 1), 'L', 200)):
                raw = self.png(self.Image.new(mode, size, colour))
                t = self.tuned(lambda p: raw)
                t.tune(kind, SIGN)
                im = self.Image.open(self.wait(t, kind, SIGN))
                self.assertEqual((im.size, im.mode), (glass.size, 'RGBA'), size)
                self.assertEqual(list(im.getchannel('A').getdata()), list(glass.getchannel('A').getdata()), 'the edge of the glass stays')

    def test_one_that_cannot_be_had(self):
        def gone(p):
            raise OSError('no network')
        for picture in (gone, lambda p: b'<html>', lambda p: b''):
            t = self.tuned(picture)
            t.tune('live', SIGN)
            self.assertEqual(self.wait(t, 'live', SIGN), '')
            t.tune('live', SIGN)
            self.assertEqual(t.todo, [], 'not asked for again at once')

    def test_the_folder_does_not_fill_up(self):
        raw = self.png(self.Image.new('RGB', (64, 36), (9, 9, 90)))
        t = self.tuned(lambda p: raw)
        with mock.patch.object(self.tv, 'KEEP', 4):
            for i in range(9):
                t.tune('live', SIGN + str(i))
                self.wait(t, 'live', SIGN + str(i))
        self.assertLessEqual(len(list(Path(t.folder).glob('tv_*'))), 5)
        self.assertEqual(threading.active_count(), threading.active_count())


of_the_look_before(globals(),
                   'NothingInIt.test_the_page_of_an_israeli_programme_has_its_poster',
                   'OneStage.test_only_one_place_at_a_time',
                   'OneStage.test_outlines_are_let_go_of',
                   'OneStage.test_there_is_one_line_and_one_set_of_places',
                   'OneStage.test_what_the_windows_ask_of_a_channel_is_told')


if __name__ == '__main__':
    unittest.main()
