"""Windows of the build that did not open (found on 29 Dec 2026, going through all of them in the Kodi 22 app).

"10 העדכונים האחרונים": Kodi 22 makes its Python classes in another way. Words of our own (title=…) are left out only for a
class that has an __init__ to hear them; any other gets "takes at most 4 arguments (5 given)", and nothing opens.
"מידע על המערכת": the word behind the megabytes was cut off by the length of the English one, and "Busy" was waited for in English."""
import ast
import re
import types
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = {'Window', 'WindowDialog', 'WindowXML', 'WindowXMLDialog', 'Monitor', 'Player'}
KODIS_OWN = {'existingWindowId', 'xmlFilename', 'scriptPath', 'defaultSkin', 'defaultRes', 'isMedia'}


def refused(source):
    """[(line, class)]: made with words that neither Kodi nor the class knows"""
    tree = ast.parse(source)
    classes = {c.name: c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)}

    def deaf(name, deep=0):
        c = classes.get(name)
        if c is None:
            return name in WINDOWS
        if deep > 9 or any(isinstance(f, ast.FunctionDef) and f.name in ('__init__', '__new__') for f in c.body):
            return False
        bases = [b.attr if isinstance(b, ast.Attribute) else getattr(b, 'id', '') for b in c.bases]
        return any(b in WINDOWS if b == name else deaf(b, deep + 1) for b in bases)

    return [(c.lineno, c.func.id) for c in ast.walk(tree)
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in classes and deaf(c.func.id)
            and any(w.arg not in KODIS_OWN for w in c.keywords)]


class KodiMakesThem(unittest.TestCase):
    def test_the_check_sees_what_kodi_22_refuses(self):
        window = 'class A(xbmcgui.WindowXMLDialog):\n    %s\nA("a.xml", path, %s)\n'
        self.assertEqual(refused(window % ('def onInit(self): pass', '"Default", title=1')), [(3, 'A')])
        self.assertEqual(refused(window % ('def onInit(self): pass', 'defaultSkin="Default"')), [])
        self.assertEqual(refused(window % ('def __init__(self, *a, **k): pass', '"Default", title=1')), [])
        self.assertEqual(refused('class A(WindowXML): pass\nclass B(A): pass\nB("a.xml", path, title=1)'), [(3, 'B')])
        self.assertEqual(refused('class A:\n    pass\nA(title=1)'), [])

    def test_no_window_of_ours_is_refused(self):
        found = []
        for addon in sorted(ROOT.iterdir()):
            if (addon / 'addon.xml').is_file():
                for path in sorted(addon.rglob('*.py')):
                    source = path.read_text('utf-8-sig', 'replace')
                    if re.search('Window|Monitor|Player', source):
                        found += ['%s:%d %s' % ((path.relative_to(ROOT).as_posix(),) + x) for x in refused(source)]
        self.assertEqual(found, [])


class WhereTheTextBegins(unittest.TestCase):
    """One window for the build's news, in Hebrew, and for files and errors, in English."""

    def side(self, text):
        source = (ROOT / 'plugin.program.kodipovilwizard/resources/libs/gui/window.py').read_text('utf-8-sig')
        function = next(f for f in ast.parse(source).body if isinstance(f, ast.FunctionDef) and f.name == 'show_text_box')
        told = {}

        class Window:
            def __init__(self, xml, path, skin):
                told['xml'] = xml

            def setProperty(self, key, value):
                told[key] = value

            def doModal(self):
                self.onInit()
        scope = {'xbmcgui': types.SimpleNamespace(WindowXMLDialog=Window), 're': re, 'BACK_ACTIONS': (), 'CONFIG': types.SimpleNamespace(COLOR1='a', COLOR2='b', ADDON_PATH='/x')}
        exec(compile(ast.Module([function], []), 'window.py', 'exec'), scope)
        scope['show_text_box']('כותרת', text)
        self.assertEqual((told['xml'], told['message.msg'], told['message.title']), ('text_box.xml', text, 'כותרת'))
        return told['message.side']

    def test_hebrew_from_the_right_and_english_from_the_left(self):
        self.assertEqual(self.side('[COLOR FFD9B77E]עדכון #806[/COLOR][CR]האפליקציה החדשה כאן, ל־Windows'), 'right')
        self.assertEqual(self.side('<advancedsettings>[CR]    <imageres>720</imageres> <!-- כאן -->'), 'left')
        self.assertEqual(self.side('[COLOR yellow][B]3 קבצים:[/B][/COLOR]'), 'right', "Kodi's own marks are no English")
        self.assertEqual(self.side(''), 'left')

    def test_the_window_has_a_text_and_a_scroll_bar_for_each_side(self):
        root = ET.parse(ROOT / 'plugin.program.kodipovilwizard/resources/skins/Default/1080i/text_box.xml').getroot()
        by = {c.get('id'): c for c in root.iter('control') if c.get('id')}
        for text, bar, align, seen in (('102', '103', None, '!String.IsEqual(Window.Property(message.side),right)'), ('105', '106', 'right', 'String.IsEqual(Window.Property(message.side),right)')):
            self.assertEqual((by[text].get('type'), by[text].findtext('align'), by[text].findtext('pagecontrol'), by[bar].get('type')), ('textbox', align, bar, 'scrollbar'))
            self.assertEqual([by[c].findtext('visible') for c in (text, bar)], [seen] * 2)
            self.assertIn((seen, bar), [(o.get('condition'), o.text) for o in by['104'].findall('onright')])
        self.assertEqual(by['201'].findtext('label'), 'סגירה')


class SystemInformation(unittest.TestCase):
    def lines(self, window='system_info', **labels):
        source = (ROOT / 'plugin.program.kodipovilwizard/resources/libs/gui/menu.py').read_text('utf-8-sig')
        functions = [f for f in ast.parse(source).body if isinstance(f, ast.FunctionDef) and f.name in ('system_info', 'view_ip', '_asked')]
        lines, megabyte, first = [], 1024 * 1024, set()

        def label(name):                                    # Kodi looks for its addresses only when somebody asks, and is "busy" until then
            if name.startswith('Network.') and name not in first:
                first.add(name)
                return 'עסוק'
            return labels.get(name, 'x')
        tools = types.SimpleNamespace(get_info_label=label, platform=lambda: 'windows', read_from_file=lambda path: '',
                                      convert_size=lambda size: '%d of a megabyte' % (size // megabyte))
        libs = types.ModuleType('resources.libs.common')
        libs.tools = tools
        scope = {'CONFIG': types.SimpleNamespace(COLOR1='a', COLOR2='b', ICONMAINT='', THEME2='', THEME3='', ADDONS='/nowhere/'), 'xbmc': types.SimpleNamespace(sleep=lambda ms: None, getLocalizedString=lambda number: {503: 'עסוק'}[number]),
                 'directory': types.SimpleNamespace(add_file=lambda text, **k: lines.append(re.sub(r'\[/?(COLOR|B)[^\]]*\]', '', text))),
                 'get_external_ip_info': lambda: dict.fromkeys(('ip', 'city', 'state', 'country', 'isp'), 'y')}
        with unittest.mock.patch.dict('sys.modules', {'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': libs}):
            exec(compile(ast.Module(functions, []), 'menu.py', 'exec'), scope)
            scope[window]()
        return dict(line.split(':', 1) for line in lines if ': ' in line)

    def test_it_opens_in_hebrew_and_says_what_is_free(self):
        got = self.lines(**{'System.FreeSpace': '421 MB פנוי', 'System.UsedSpace': '532 MB בשימוש', 'System.TotalSpace': '953 MB סך הכל',
                            'System.Memory(free)': '17MB', 'System.Memory(used)': '15MB', 'System.Memory(total)': '32MB'})
        self.assertEqual({k: got[k].strip() for k in ('Free Storage', 'Used Storage', 'Total Storage', 'Free Memory', 'Used Memory', 'Total Memory')},
                         {'Free Storage': '421 of a megabyte', 'Used Storage': '532 of a megabyte', 'Total Storage': '953 of a megabyte',
                          'Free Memory': '17 of a megabyte', 'Used Memory': '15 of a megabyte', 'Total Memory': '32 of a megabyte'})

    def test_the_addresses_are_waited_for_in_hebrew_too(self):
        labels = {'Network.IPAddress': '10.0.0.7', 'Network.MacAddress': '02:00:00:00:00:01'}
        for window, mac in (('system_info', 'Mac'), ('view_ip', 'MAC')):
            got = self.lines(window, **labels)
            self.assertEqual((got['Internal IP'].strip(), got[mac].strip()), ('10.0.0.7', '02:00:00:00:00:01'), window)

    def test_a_drive_that_kodi_cannot_ask_keeps_kodis_word(self):
        self.assertEqual(self.lines(**{'System.FreeSpace': 'Unavailable'})['Free Storage'].strip(), 'Unavailable')


if __name__ == '__main__':
    unittest.main()
