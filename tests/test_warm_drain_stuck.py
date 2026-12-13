"""The Hebrew-availability warm queue: a job whose file cannot be deleted runs once, not forever.

Found on 13 Dec 2026 while reviewing the pool's requests (not seen on a device). The drainer claims a
job by deleting its file before it runs it; where the delete failed it ran every queued job again on
the next 0.2-second poll, a pool /lookup each. Now a job runs once per write of its file (path -> the
mtime it ran at), and a rewritten job runs again.
"""
import ast
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai/service.py'


def _drainer_fn():
    tree = ast.parse(SOURCE.read_text('utf8'))
    node = next(r for r in tree.body if isinstance(r, ast.FunctionDef) and r.name == '_start_he_warm_drainer')
    return ast.Module(body=[node], type_ignores=[])


class _Monitor:
    def __init__(self, polls, between=None):
        self.left = polls
        self.between = between
        self.n = 0

    def abortRequested(self):
        return self.left <= 0

    def waitForAbort(self, timeout):
        self.n += 1
        if self.between:
            self.between(self.n)
        self.left -= 1
        return self.left <= 0


class WarmDrainStuckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.ran = []
        self.logged = []
        hsm = types.SimpleNamespace(
            _warm_queue_dir=lambda: self.dir,
            run_warm=lambda info: self.ran.append(info.get('mk')),
            _dbg=lambda msg: self.logged.append(msg))
        lib = types.ModuleType('resources.lib')
        lib.he_sub_match = hsm
        res = types.ModuleType('resources')
        res.lib = lib
        self.mods = patch.dict(sys.modules, {'resources': res, 'resources.lib': lib,
                                             'resources.lib.he_sub_match': hsm})
        self.mods.start()

    def tearDown(self):
        self.mods.stop()
        self.tmp.cleanup()

    def _job(self, name, mk, mtime=None):
        p = os.path.join(self.dir, name + '.json')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('{"mk": "%s"}' % mk)
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def _run(self, polls, deletes_fail, between=None):
        ns = {'__name__': 'svc_fixture', 'os': os, 'time': __import__('time'), 'json': __import__('json'),
              'threading': types.SimpleNamespace(Thread=lambda target, daemon=True: types.SimpleNamespace(start=target)),
              '_background_settle_seconds': lambda: 10 ** 6, '_background_ui_busy': lambda: True}
        exec(compile(_drainer_fn(), str(SOURCE), 'exec'), ns)
        real_remove = os.remove

        def remove(path):
            if deletes_fail and path.endswith('.json'):
                raise PermissionError(13, 'Access is denied', path)
            return real_remove(path)
        with patch('os.remove', remove):
            ns['_start_he_warm_drainer'](_Monitor(polls, between))

    def test_undeletable_jobs_run_once_each(self):
        self._job('100_movie_0_0_he', 'a', 1_000_000)
        self._job('200_tv_1_2_he', 'b', 1_000_000)
        self._job('300_tv_1_3_he', 'c', 1_000_000)
        self._run(polls=25, deletes_fail=True)
        self.assertEqual(sorted(self.ran), ['a', 'b', 'c'])          # 25 polls, still once each
        self.assertEqual(len([m for m in self.logged if 'cannot delete' in m]), 1)

    def test_rewritten_job_runs_again(self):
        p = self._job('100_movie_0_0_he', 'a', 1_000_000)

        def rewrite(n):
            if n == 5:
                os.utime(p, (1_000_500, 1_000_500))                # the queue wrote the job anew
        self._run(polls=12, deletes_fail=True, between=rewrite)
        self.assertEqual(self.ran, ['a', 'a'])

    def test_normal_queue_is_unchanged(self):
        self._job('100_movie_0_0_he', 'a')
        self._job('200_tv_1_2_he', 'b')
        self._run(polls=6, deletes_fail=False)
        self.assertEqual(sorted(self.ran), ['a', 'b'])
        self.assertEqual(os.listdir(self.dir), [])
        self.assertEqual([m for m in self.logged if 'cannot delete' in m], [])

    def test_the_fix_is_in_the_drainer(self):
        src = SOURCE.read_text('utf8')
        body = src[src.index('def _start_he_warm_drainer('):src.index('def _start_subsync_drainer(')]
        self.assertIn('stuck.get(path) == mtime', body)
        self.assertIn('stuck[path] = mtime', body)


if __name__ == '__main__':
    unittest.main()
