"""MoranSubs 0.3.125: the Trakt mirror repairs Umbrella's half-copied pair.

POV writes its renewed token, then the refresh token, then the expiry. A mirror pass that read POV in between
gave Umbrella the new token with the retired refresh token, and every later pass called it unchanged because
it compared the token alone; Umbrella kept the dead refresh token until its own renewal failed and it dropped
Trakt. The pair now counts as the same only when token, refresh token and expiry all match.
"""
import importlib.util
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai' / 'resources' / 'lib'


def load():
    spec = importlib.util.spec_from_file_location('mirror_pair', LIB / 'trakt_umbrella_mirror.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HalfCopiedPair(unittest.TestCase):
    def run_mirror(self, umbrella):
        m = load()
        pov = {'trakt.token': 'T2', 'trakt.refresh': 'R2', 'trakt.expires': '2000', 'trakt_user': 'viewer',
               'trakt.client_id': 'pov-app', 'trakt.client_secret': 'secret'}
        stores = {'plugin.video.pov': pov, 'plugin.video.umbrella': umbrella}
        m._reader = lambda addon_id: (lambda key: stores[addon_id].get(key, ''))
        m._pov_writes_off = lambda: False
        m.umbrella_watch_source = None
        writes = []

        class Safe(object):
            @staticmethod
            def apply(addon_id, pairs, guard_property=None):
                changed = [k for k, v in pairs if stores[addon_id].get(k) != v]
                for k, v in pairs:
                    stores[addon_id][k] = v
                writes.append((addon_id, dict(pairs)))
                return changed, [], []
        m.addon_settings_safe = Safe
        return m.mirror(), writes, umbrella

    def base(self, **over):
        umb = {'trakt.user.token': 'T2', 'trakt.refreshtoken': 'R2', 'trakt.token.expires': '2000',
               'trakt.authed.clientid': 'pov-app', 'trakt.user.name': 'viewer', 'mdblist.token': ''}
        umb.update(over)
        return umb

    def test_the_new_token_with_a_retired_refresh_token_is_repaired(self):
        state, writes, umb = self.run_mirror(self.base(**{'trakt.refreshtoken': 'R1', 'trakt.token.expires': '1000'}))
        self.assertEqual(state, 'mirrored')
        self.assertEqual((umb['trakt.refreshtoken'], umb['trakt.token.expires']), ('R2', '2000'))

    def test_umbrellas_newer_refresh_token_with_the_same_access_token_is_adopted(self):
        state, writes, umb = self.run_mirror(self.base(**{'trakt.refreshtoken': 'R3', 'trakt.token.expires': '3000'}))
        self.assertEqual(umb['trakt.refreshtoken'], 'R3')   # Umbrella's live refresh token is not overwritten
        self.assertFalse(any(addon == 'plugin.video.umbrella' and pairs.get('trakt.refreshtoken') == 'R2'
                             for addon, pairs in writes))

    def test_the_same_pair_writes_nothing(self):
        state, writes, _ = self.run_mirror(self.base())
        self.assertEqual(state, 'unchanged')
        self.assertEqual(writes, [])


if __name__ == '__main__':
    unittest.main()
