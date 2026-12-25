"""The repo-channel MoranSubs is packaged from the build's tree (Oct 2026).

tools/build_standalone_moransubs.py ships the subtitle modules only. These
check that nothing it ships reaches a module it leaves out except inside a
`try` (so a build-only path fails quietly instead of breaking the add-on), and
that default.py loses exactly the build-only actions.
"""
import ast
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_standalone_moransubs',
                                              ROOT / 'tools' / 'build_standalone_moransubs.py')
bsm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsm)
SRC = bsm.SRC
BUILDISH = re.compile(r'(pov_|af3_|umbrella_|mdblist_|estuary_|fentastic_|idanplus_|'
                      r'subs_chooser|search_provider|he_sub_match|wizard|tonight|brand_|favourites_)')


def shipped():
    return sorted(p.relative_to(SRC) for p in SRC.rglob('*') if p.is_file()
                  and '__pycache__' not in p.parts and bsm.include(p.relative_to(SRC)))


CATCHES_IMPORT_ERROR = {'Exception', 'BaseException', 'ImportError', 'ModuleNotFoundError'}


def catches_import_error(handler):
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return handler.type is None or any(
        isinstance(k, ast.Name) and k.id in CATCHES_IMPORT_ERROR for k in kinds)


def guarded(node, parents):
    """The import runs inside the body of a try, in the same function, that
    catches ImportError. A try around a def doesn't count: the import runs
    when the function is called, not when it is defined."""
    child = node
    while child in parents:
        parent = parents[child]
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return False
        if (isinstance(parent, ast.Try) and child in parent.body
                and any(catches_import_error(h) for h in parent.handlers)):
            return True
        child = parent
    return False


def import_targets(node, pkg):
    if isinstance(node, ast.ImportFrom):
        if node.level:
            base = pkg.split('.')
            mod = '.'.join(base[:len(base) - node.level + 1] + ([node.module] if node.module else []))
        else:
            mod = node.module or ''
        if not mod.startswith('resources.lib'):
            return []
        out = []
        for alias in node.names:
            cand = mod + '.' + alias.name
            exists = (SRC / (cand.replace('.', '/') + '.py')).exists() or (SRC / cand.replace('.', '/')).is_dir()
            out.append(cand if exists else mod)
        return out
    if isinstance(node, ast.Import):
        return [a.name for a in node.names if a.name.startswith('resources.lib')]
    return []


class StandalonePackage(unittest.TestCase):
    def test_only_subtitle_modules(self):
        lib = [r for r in shipped() if r.parts[:2] == ('resources', 'lib') and len(r.parts) == 3]
        self.assertEqual([r.name for r in lib if BUILDISH.search(r.name)], [])
        for name in bsm.STANDALONE_LIB_FILES:
            self.assertTrue((SRC / 'resources' / 'lib' / name).is_file(), name)
        names = {r.as_posix() for r in shipped()}
        for required in ('addon.xml', 'default.py', 'service.py', 'resources/settings.xml',
                         'resources/lib/translate.py', 'resources/lib/subs_engine_bridge.py',
                         'resources/lib/gender_guard.py', 'resources/lib/srt_wire.py',
                         # imported inside a try: the guard above cannot see it missing
                         'resources/lib/gender_proofread.py',
                         # loaded by path from embedded_extract (0.3.83 shipped without it at first)
                         'resources/lib/embedded_mp4.py',
                         # the proofread's "ask again later" queue: left out from 0.3.75 to 0.3.85
                         'resources/lib/gp_later.py',
                         # the phone's pairing through the relay and the QR drawn here (0.3.112; the reviewer
                         # found both left out before the release)
                         'resources/lib/pair_relay.py', 'resources/lib/segno/__init__.py',
                         'resources/lib/segno/encoder.py', 'resources/lib/segno/LICENSE'):
            self.assertIn(required, names)

    def test_the_pictures_of_the_box_over_the_film_are_shipped(self):
        # left out until 0.3.129: the words stood on the film without a card behind them (the reviewer, 0.3.130)
        names = {r.as_posix() for r in shipped()}
        used = re.findall(r'os\.path\.join\(art, "([\w.]+)"\)', (SRC / 'resources/lib/subs_engine/general.py').read_text(encoding='utf-8'))
        self.assertEqual({'card.png', 'background.png'}, set(used))
        for picture in used:
            self.assertTrue((SRC / 'resources/art' / picture).is_file(), picture)
            self.assertIn('resources/art/' + picture, names)

    # Left out of the standalone on purpose, each with its reason.
    LEFT_OUT = {
        # the MDBList connect's write into POV's own settings (the watched provider among them): shipped, a viewer of
        # the standalone who keeps POV's watched status in Trakt would have it moved to MDBList unasked -- without it
        # the write fails and POV is untouched. How the standalone's MDBList connect should behave is decided apart
        # (the reviewer, 0.3.112).
        'resources/lib/addon_settings_safe.py',
    }

    def test_a_module_default_py_imports_is_shipped(self):
        # default.py imports its modules inside a try, so a left-out one fails nobody -- the feature just quietly
        # does less (0.3.112: the relay pairing and its QR were left out until the reviewer read the build). A
        # module of resources/lib that the standalone's default.py imports is shipped, unless it is the build's.
        names = {r.as_posix() for r in shipped()}
        tree = ast.parse(bsm.slim_default((SRC / 'default.py').read_text(encoding='utf-8')))
        missing = set()
        for node in ast.walk(tree):
            for target in import_targets(node, ''):
                name = target.split('.')[-1]
                if (SRC / 'resources' / 'lib' / (name + '.py')).is_file():
                    rel = 'resources/lib/%s.py' % name
                elif (SRC / 'resources' / 'lib' / name / '__init__.py').is_file():
                    rel = 'resources/lib/%s/__init__.py' % name
                else:
                    continue
                if rel not in names and not BUILDISH.search(name + '.py') and rel not in self.LEFT_OUT:
                    missing.add(rel)
        self.assertEqual(sorted(missing), [])

    def test_a_module_the_translation_code_imports_is_shipped(self):
        # "Reached only inside a try" is right for the build's patchers that service.py starts, and wrong for
        # the translation's own modules: translate.py imports gp_later inside a try (it must never raise),
        # the standalone left the file out, and nothing failed -- the queue just never worked. So: a module
        # of resources/lib that another shipped module of resources/lib imports is shipped too, unless its
        # name is one of the build's (BUILDISH).
        files = [r for r in shipped() if r.suffix == '.py' and r.parts[:2] == ('resources', 'lib')
                 and len(r.parts) == 3]
        mods = {'.'.join(r.with_suffix('').parts) for r in shipped() if r.suffix == '.py'}
        missing = []
        for rel in files:
            tree = ast.parse((SRC / rel).read_text(encoding='utf-8', errors='replace'))
            for node in ast.walk(tree):
                for target in import_targets(node, 'resources.lib'):
                    name = target.split('.')[-1] + '.py'
                    if (target in mods or target == 'resources.lib' or target + '.__init__' in mods
                            or BUILDISH.search(name)
                            or not (SRC / 'resources' / 'lib' / name).is_file()):
                        continue
                    missing.append('%s -> %s' % (rel.name, name))
        self.assertEqual(sorted(set(missing)), [])

    def test_modules_loaded_by_path_are_shipped(self):
        # embedded_extract loads its MP4 parser by file name, beside itself: no import scan sees that
        names = {r.as_posix() for r in shipped()}
        for rel in [r for r in shipped() if r.suffix == '.py']:
            text = (SRC / rel).read_text(encoding='utf-8', errors='replace')
            for lib in re.findall(r"'([a-z_0-9]+\.py)'\)", text):
                if (SRC / 'resources' / 'lib' / lib).is_file():
                    self.assertIn('resources/lib/' + lib, names, '%s loads %s' % (rel.as_posix(), lib))

    def test_left_out_modules_are_reached_only_inside_try(self):
        files = [r for r in shipped() if r.suffix == '.py' and r.parts[:3] != ('resources', 'patches', 'darksubs')]
        mods = {'.'.join(r.with_suffix('').parts) for r in files}
        bad = []
        for rel in files:
            text = (SRC / rel).read_text(encoding='utf-8', errors='replace')
            if rel.as_posix() == 'default.py':
                text = bsm.slim_default(text)
            tree = ast.parse(text)
            parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
            pkg = '.'.join(rel.with_suffix('').parts[:-1])
            for node in ast.walk(tree):
                for target in import_targets(node, pkg):
                    if target in mods or target in ('resources.lib',) or target + '.__init__' in mods:
                        continue
                    if not guarded(node, parents):
                        bad.append('%s:%d -> %s' % (rel.as_posix(), node.lineno, target))
        self.assertEqual(bad, [])

    def test_default_py_loses_the_build_actions_only(self):
        source = (SRC / 'default.py').read_text(encoding='utf-8')
        slim = bsm.slim_default(source)
        compile(slim, 'default.py', 'exec')
        actions = re.findall(r"action == '([a-z_]+)'", slim)
        for action in bsm.BUILD_ACTIONS:
            self.assertNotIn(action, actions)
        for action in ('search', 'manualsearch', 'download', 'translate_file',
                       'bg_translate_picker', 'connect_gemini', 'connect_telegram', 'engine_test'):
            self.assertIn(action, actions)
        # The chain opened with the two removed build actions; it now opens
        # with `if action == 'search'` (compile() above rejects a dangling elif).
        self.assertEqual(actions[0], 'search')
        self.assertIn("        if action == 'search':", slim)
        for token in ('torbox_status', 'debrid_notice_settings', 'open_pov_settings',
                      'plugin.video.pov not found', 'user/stats', 'פתח את ה-Wizard'):
            self.assertNotIn(token, slim)


if __name__ == '__main__':
    unittest.main()
