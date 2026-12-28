"""First-install repository lookup should only fetch what is needed."""

import ast
import types
import unittest
from pathlib import Path


SOURCE = (Path(__file__).resolve().parents[1]
          / 'plugin.program.kodipovilwizard/resources/libs/headless_installer.py')


def method(name, scope):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    klass = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name == 'HeadlessInstaller')
    function = next(node for node in klass.body if isinstance(node, ast.FunctionDef)
                    and node.name == name)
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), 'exec'), scope)
    return scope[name]


class HeadlessRepoTests(unittest.TestCase):
    def test_requested_addon_and_dependencies_stop_unrelated_repo_scan(self):
        fetched = []
        scope = {
            '_log': lambda *_a, **_kw: None,
            '_parse_addons_xml': lambda body: {
                'plugin.video.idanplus': {'version': '1.0', 'requires': ['dep.one']},
                'dep.one': {'version': '1.0', 'requires': []},
            } if body == 'canonical' else {},
            '_version_tuple': lambda version: tuple(int(x) for x in version.split('.')),
            'VIRTUAL_PREFIXES': ('xbmc.', 'kodi.'),
            'BINARY_PREFIXES': ('inputstream.',),
        }
        targets_indexed = method('_targets_indexed', scope)
        load_index = method('load_index', scope)
        resolver = types.SimpleNamespace(
            index={}, _loaded=False, step=None, unwanted=False,
            _installed=lambda _aid: False,
            _targets_indexed=lambda wanted: targets_indexed(resolver, wanted),
            _iter_installed_repos=lambda: iter((
                ('repository.unrelated', [('unused', 'https://unused/')]),
                ('repository.Fishenzon', [('canonical', 'https://canonical/')]),
            )),
            _fetch_text=lambda url: fetched.append(url) or url,
        )
        load_index(resolver, ['plugin.video.idanplus'])
        self.assertEqual(fetched, ['canonical'])
        self.assertIn('dep.one', resolver.index)

    def test_every_folder_meant_for_this_kodi_is_read(self):
        import re
        scope = {'re': re}
        tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
        wanted = ('_version_tuple', '_dirs_of', '_parse_repo_extension')
        body = [n for n in tree.body if getattr(n, 'name', '') in wanted or
                isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') in ('_INFO_RE', '_DATADIR_RE')]
        exec(compile(ast.Module(body, []), str(SOURCE), 'exec'), scope)
        text = (SOURCE.parents[3] / 'repository.jurialmunkey/addon.xml').read_text('utf-8')
        folders = lambda kodi: [info.split('/')[-3] for info, _ in scope['_parse_repo_extension'](scope['_dirs_of'](text, kodi))]
        self.assertEqual(folders('21.90.902'), ['repo', 'piers'])
        self.assertEqual(folders('22.0.0'), ['repo', 'piers'])
        self.assertEqual(folders('21.3.0'), ['repo', 'omega'])

        books = {'repo': {'script.skinvariables': {'version': '2.3', 'requires': ['script.module.six']}},
                 'official': {'script.module.six': {'version': '1.16', 'requires': []}},
                 'piers': {'skin.arctic.fuse.3': {'version': '3.8.8', 'requires': ['script.skinvariables']}}, 'other': {}}
        scope.update({'_log': lambda *_a, **_kw: None, '_parse_addons_xml': books.get, 'VIRTUAL_PREFIXES': ('xbmc.',),
                      'BINARY_PREFIXES': ('inputstream.',)})
        targets_indexed, load_index = method('_targets_indexed', scope), method('load_index', scope)
        # (Kodi 21 got nothing but the first folder before: Arctic Fuse 3 stands in the second. Its own repository and
        # Kodi's are read first: together they hold all twelve, and the others need not be asked.)
        for kodi, reads in (('21.90.902', ['repo', 'piers', 'official']), ('21.3.0', ['repo', 'piers', 'official']),
                            ('', ['repo', 'official', 'other'])):
            fetched = []
            resolver = types.SimpleNamespace(
                index={}, _loaded=False, step=None, unwanted=False, kodi=kodi, _installed=lambda _aid: False,
                _targets_indexed=lambda wanted: targets_indexed(resolver, wanted),
                _iter_installed_repos=lambda: iter((('repository.a', [('other', 'o/')]),
                                                    ('repository.jurialmunkey', [('repo', 'r/'), ('piers', 'p/')]),
                                                    ('repository.xbmc.org', [('official', 'k/')]))),
                _fetch_text=lambda url: fetched.append(url) or url)
            load_index(resolver, ['skin.arctic.fuse.3'])
            self.assertEqual(fetched, reads)

    def test_missing_dependency_keeps_scanning(self):
        scope = {
            '_log': lambda *_a, **_kw: None,
            '_parse_addons_xml': lambda body: (
                {'plugin.video.idanplus': {'version': '1.0', 'requires': ['dep.one']}}
                if body == 'canonical' else
                {'dep.one': {'version': '1.0', 'requires': []}}),
            '_version_tuple': lambda version: tuple(int(x) for x in version.split('.')),
            'VIRTUAL_PREFIXES': ('xbmc.', 'kodi.'),
            'BINARY_PREFIXES': ('inputstream.',),
        }
        targets_indexed = method('_targets_indexed', scope)
        load_index = method('load_index', scope)
        fetched = []
        resolver = types.SimpleNamespace(
            index={}, _loaded=False, step=None, unwanted=False, _installed=lambda _aid: False,
            _targets_indexed=lambda wanted: targets_indexed(resolver, wanted),
            _iter_installed_repos=lambda: iter((
                ('repository.unrelated', [('dependency', 'https://dependency/')]),
                ('repository.Fishenzon', [('canonical', 'https://canonical/')]),
            )),
            _fetch_text=lambda url: fetched.append(url) or url,
        )
        load_index(resolver, ['plugin.video.idanplus'])
        self.assertEqual(fetched, ['canonical', 'dependency'])


if __name__ == '__main__':
    unittest.main()
