"""Guard the Home board, the watchlist and projections of aired episodes."""
import ast
import datetime
from pathlib import Path
import runpy
import unittest
from types import SimpleNamespace
from xml.etree import ElementTree as ET

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
SCRIPTS = SKIN / 'scripts'
DIALOG = SKIN / 'resources/skins/Default/1080i/OnyxBoard43.xml'


class HomeBoard(unittest.TestCase):
    def test_home_entries_obey_child_mode(self):
        home = ET.parse(SKIN / 'xml/Home.xml')
        for i in (8880, 8882, 8883, 8884, 8885):
            controls = home.findall(".//control[@id='%d']" % i)
            self.assertEqual(len(controls), 1)
            self.assertIn('POVILChild', controls[0].findtext('visible'))
            self.assertIn('POVIL.ChildProfile', controls[0].findtext('visible'))
            self.assertIn('board43,', controls[0].findtext('onclick'))

    def test_local_fallback_does_not_wait_for_remote_images(self):
        textures = list(ET.parse(DIALOG).iter('texture'))
        for prop, wait in [('poster', True), ('icon', False)]:
            items = [x for x in textures if (x.text or '').startswith('$INFO[Window.Property(' + prop)]
            self.assertGreaterEqual(len(items), 6)
            self.assertTrue(all((x.get('background') == 'true') == wait for x in items))

    def test_saved_order_filter_and_stale_keys(self):
        tree = ast.parse((SCRIPTS / 'board43.py').read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'group')
        ns = dict(datetime=datetime, key=lambda d: d['id'])
        exec(compile(ast.Module(body=[method], type_ignores=[]), 'board', 'exec'), ns)
        index = {'a': dict(id='a', kind='movie', he=False),
                 'b': dict(id='b', kind='tvshow', he=False, partial=True)}
        ctx = SimpleNamespace(cards=list(index.values()), index=index, mode=3, zone=2, saved=['b', 'stale', 'a'])
        for view, want in enumerate((['b', 'a'], ['a'], ['b'], ['b'])):
            ctx.saved_filter = view
            ns['group'](ctx)
            self.assertEqual([d['id'] for d in ctx.items], want)
        ctx.saved = []
        ns['group'](ctx)
        self.assertEqual((ctx.items, ctx.zone), ([], 1))

    def test_split_is_read_only_and_includes_every_episode_once(self):
        groups = runpy.run_path(str(SCRIPTS / 'evenings44.py'))['groups']
        series = dict(kind='tvshow', num=42, complete=True, s=3, duration=2700, count=8)
        cache = {'_episodes': {42: {(3, i) for i in range(3, 9)}}}
        self.assertEqual(groups(series, cache, 3), [(1, 3, 135, 1), (4, 6, 135, 3), (7, 8, 90, 2)])
        for n in range(2, 6):
            plan = groups(series, cache, n)
            self.assertEqual([j for a, b, _, _ in plan for j in range(a, b+1)], list(range(1, 9)))
        self.assertFalse(groups(dict(series, complete=False), cache, 3))
        self.assertEqual(len(cache['_episodes'][42]), 6)

    def test_no_demo_data_in_the_runtime(self):
        source = (SCRIPTS / 'board43.py').read_text(encoding='utf-8')
        for name in ('synthetic.json', 'qa_clip', 'signal43'):
            self.assertNotIn(name, source)
