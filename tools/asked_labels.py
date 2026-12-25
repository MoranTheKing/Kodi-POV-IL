#!/usr/bin/env python3
"""What the add-ons in a folder ask Kodi through xbmc.getInfoLabel, and what of it the Wizard does not name at the start.

    python tools/asked_labels.py <folder of add-ons> [add-on ...]

Prints every fixed question that is missing in plugin.program.kodipovilwizard/resources/libs/common/known_labels.py, and every
place that makes its question up as it goes (those are looked at by hand; line 0 = the whole file could not be read). Add-ons
that ask in the safe way are left out.
"""
import ast
import importlib.util
import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAFE = {'plugin.program.kodipovilwizard', 'service.subtitles.kodipovilai', 'skin.povil.onyx'}
IN_TEXT = re.compile(r"""getInfoLabel\(\s*u?(['"])([^'"%{}]+)\1\s*\)""")


def known():
    """The questions the Wizard names, in the letters Kodi compares (it does not care for big and small ones)."""
    spec = importlib.util.spec_from_file_location('known_labels_read', ROOT / 'plugin.program.kodipovilwizard/resources/libs/common/known_labels.py')
    module = importlib.util.module_from_spec(spec)
    alone = 'xbmc' not in sys.modules       # outside Kodi: a name is enough for it, and nothing of it is left behind
    if alone:
        sys.modules['xbmc'] = types.ModuleType('xbmc')
    try:
        spec.loader.exec_module(module)
    finally:
        if alone:
            del sys.modules['xbmc']
    return {question.lower() for question in module.everything('skin.fentastic')}


def short_names(tree):
    """The names under which a file calls it: infoLabel = xbmc.getInfoLabel, also inside a longer assignment."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == 'xbmc':
            found.update(name.asname or name.name for name in node.names if name.name == 'getInfoLabel')
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target, value = node.targets[0] if isinstance(node, ast.Assign) else node.target, node.value
            both = zip(target.elts, value.elts) if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple) else [(target, value)]
            for name, what in both:
                if isinstance(what, ast.Attribute) and what.attr == 'getInfoLabel':
                    found.add(name.id if isinstance(name, ast.Name) else getattr(name, 'attr', ''))
        elif isinstance(node, ast.arguments):       # def label(name, _label=xbmc.getInfoLabel)
            for name, what in zip(reversed(node.args), reversed(node.defaults)):
                if isinstance(what, ast.Attribute) and what.attr == 'getInfoLabel':
                    found.add(name.arg)
    return found - {''}


def asked(addon):
    """(the fixed questions, the places that make one up) of one add-on's folder."""
    trees, fixed, made_up = {}, set(), []
    for path in sorted(Path(addon).rglob('*.py')):
        try:
            trees[path] = ast.parse(path.read_text('utf-8-sig', errors='replace'))     # (-sig: Idan Plus begins its files with a mark)
        except (SyntaxError, ValueError):
            made_up.append((path, 0))
    names = {'getInfoLabel'}.union(*[short_names(tree) for tree in trees.values()])
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and (node.args or node.keywords):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')
                if name in names:
                    question = node.args[0] if node.args else node.keywords[0].value
                    if isinstance(question, ast.Constant) and isinstance(question.value, str):
                        fixed.add(question.value)
                    else:
                        made_up.append((path, node.lineno))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):        # text that is written into another add-on
                fixed.update(question for _, question in IN_TEXT.findall(node.value))
    return fixed, made_up


if __name__ == '__main__':
    folder, only, there = Path(sys.argv[1]), sys.argv[2:], known()
    for addon in sorted(p for p in folder.iterdir() if p.is_dir() and p.name not in SAFE and (not only or p.name in only)):
        fixed, made_up = asked(addon)
        missing = sorted(question for question in fixed if question.lower() not in there)
        if missing or made_up:
            print(addon.name, '| missing:', missing, '| made up at:', ['%s:%d' % (p.relative_to(addon).as_posix(), n) for p, n in made_up])
