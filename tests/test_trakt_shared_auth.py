"""Wizard 0.5.85: one Trakt authorisation kept in several places renews without disconnecting.

A viewer (Dec 2026): "the Trakt connection keeps disappearing although My Services shows it connected".
Trakt retires a refresh token once it is used, and this build keeps the same authorisation in more than one
place on purpose: the Wizard copies it into a new profile, MoranSubs shares POV's with Umbrella. Whichever copy
renews first retires the others'. When POV's renewal is refused, the patch now takes the newer pair held in
another profile or by Umbrella (same Trakt app, same account) and retries, instead of keeping a dead token.
"""
import importlib.util
import os
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'
LATER = str(int(time.time()) + 86400)   # a pair renewed elsewhere, still valid


def settings_xml(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = ''.join('<setting id="%s">%s</setting>' % kv for kv in values.items())
    path.write_text('<settings version="2">%s</settings>' % rows, encoding='utf-8')


class SharedTraktAuthorisation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.master = Path(tmp.name) / 'userdata'
        self.guest = self.master / 'profiles' / 'Guest'
        self.guest.mkdir(parents=True)
        (self.master / 'profiles.xml').write_text(
            '<profiles><profile><name>Master</name><directory pathversion="1">special://masterprofile/</directory>'
            '</profile><profile><name>Guest</name><directory pathversion="1">profiles/Guest/</directory>'
            '</profile></profiles>', encoding='utf-8')
        self.current = self.master   # POV runs in the master profile in these tests

    def run_patch(self, refresh_status=400, copied=False, **ours):
        properties, notifications, requests = {}, [], []
        settings = {'trakt.token': 'old', 'trakt.refresh': 'refresh-old', 'trakt.expires': '1000',
                    'trakt.client_id': 'pov-app', 'trakt.client_secret': 'secret', 'trakt_user': 'viewer', **ours}
        # POV's get_setting reads a copy, which its service makes anew a moment after a change (never, where it has died)
        read = dict(settings) if copied else settings
        window = types.SimpleNamespace(getProperty=lambda key: properties.get(key, ''),
                                       setProperty=properties.__setitem__,
                                       clearProperty=lambda key: properties.pop(key, None))
        gui = types.SimpleNamespace(Window=lambda _: window, Dialog=lambda: types.SimpleNamespace(
            notification=lambda *a, **k: notifications.append(a)))
        paths = {'special://masterprofile/': str(self.master), 'special://profile/': str(self.current)}
        vfs = types.SimpleNamespace(translatePath=lambda p: paths.get(p, p.replace(
            'special://masterprofile/', str(self.master) + os.sep)))
        xbmc = types.SimpleNamespace(log=lambda *a, **k: None, LOGINFO=1)
        stubs = {'xbmcgui': gui, 'xbmcvfs': vfs, 'xbmc': xbmc}
        with patch.dict('sys.modules', stubs):
            spec = importlib.util.spec_from_file_location('shared_trakt_reauth', PATCHES / 'pov_trakt_reauth.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

        def request(method, url, **kwargs):
            requests.append(url)
            if url.endswith('oauth/token'):
                if (kwargs.get('json') or {}).get('refresh_token') == 'refresh-live':
                    return types.SimpleNamespace(ok=True, status_code=200, json=lambda: {
                        'access_token': 'live2', 'refresh_token': 'refresh-live2', 'expires_in': 86400,
                        'created_at': int(time.time())})
                return types.SimpleNamespace(ok=False, status_code=refresh_status,
                                             json=lambda: {'error': 'invalid_grant'})
            good = read['trakt.token'] in ('live', 'live2')
            return types.SimpleNamespace(ok=good, status_code=200 if good else 401)

        target = types.SimpleNamespace(session=types.SimpleNamespace(request=request), timeout=1,
                                       kodi_utils=types.SimpleNamespace(sleep=lambda _: None,
                                                                        make_settings_dict=lambda: read.update(settings)),
                                       get_setting=lambda key, default='': read.get(key, default),
                                       set_setting=settings.__setitem__)

        def original(path, **kwargs):
            return {'ok': True} if target.session.request('get', path).ok else None
        target.call_trakt = original
        module.run(target)
        with patch.dict('sys.modules', stubs):
            result = target.call_trakt('/sync/watchlist')
        return result, settings, notifications, requests

    def guest_pov(self, **over):
        values = {'trakt.token': 'live', 'trakt.refresh': 'refresh-live', 'trakt.expires': LATER,
                  'trakt.client_id': 'pov-app', 'trakt_user': 'viewer'}
        values.update(over)
        settings_xml(self.guest / 'addon_data/plugin.video.pov/settings.xml', values)

    def test_a_pair_another_profile_renewed_is_taken_and_the_call_retried(self):
        self.guest_pov()
        result, settings, notifications, requests = self.run_patch()
        self.assertEqual(result, {'ok': True})
        self.assertEqual((settings['trakt.token'], settings['trakt.refresh'], settings['trakt.expires']),
                         ('live', 'refresh-live', LATER))
        self.assertEqual(notifications, [])
        self.assertEqual(len(requests), 3)   # the 401, the refused renewal, the retry

    def test_the_call_tried_again_goes_out_with_the_new_token_at_once(self):
        result, settings, notifications, requests = self.run_patch(copied=True, **{'trakt.refresh': 'refresh-live'})
        self.assertEqual((result, settings['trakt.token'], len(requests)), ({'ok': True}, 'live2', 3))
        self.guest_pov()                        # a pair taken from another profile
        result, settings, notifications, requests = self.run_patch(copied=True)
        self.assertEqual((result, settings['trakt.token'], len(requests)), ({'ok': True}, 'live', 3))
        self.assertEqual(notifications, [])

    def test_the_master_profile_is_read_from_a_secondary_one(self):
        self.current = self.guest
        settings_xml(self.master / 'addon_data/plugin.video.pov/settings.xml',
                     {'trakt.token': 'live', 'trakt.refresh': 'refresh-live', 'trakt.expires': LATER,
                      'trakt.client_id': 'pov-app', 'trakt_user': 'viewer'})
        result, settings, notifications, _ = self.run_patch()
        self.assertEqual(result, {'ok': True})
        self.assertEqual(settings['trakt.token'], 'live')

    def test_umbrella_holding_the_newer_pair_of_povs_app_is_taken(self):
        settings_xml(self.master / 'addon_data/plugin.video.umbrella/settings.xml',
                     {'trakt.user.token': 'live', 'trakt.refreshtoken': 'refresh-live',
                      'trakt.token.expires': LATER + '.5', 'trakt.authed.clientid': 'pov-app',
                      'trakt.user.name': 'viewer'})
        result, settings, notifications, _ = self.run_patch()
        self.assertEqual(result, {'ok': True})
        self.assertEqual((settings['trakt.token'], settings['trakt.expires']), ('live', LATER))
        self.assertEqual(notifications, [])

    def test_another_account_another_app_or_an_older_pair_is_never_taken(self):
        for over in ({'trakt_user': 'someone-else'}, {'trakt.client_id': 'other-app'},
                     {'trakt.expires': '500'}, {'trakt.refresh': 'refresh-old'}):
            with self.subTest(over=over):
                self.guest_pov(**over)
                result, settings, notifications, _ = self.run_patch()
                self.assertIsNone(result)
                self.assertEqual((settings['trakt.token'], settings['trakt.refresh']), ('old', 'refresh-old'))
                self.assertEqual(len(notifications), 1)   # "the connection expired, reconnect"

    def test_umbrellas_own_app_token_is_never_taken(self):
        settings_xml(self.master / 'addon_data/plugin.video.umbrella/settings.xml',
                     {'trakt.user.token': 'live', 'trakt.refreshtoken': 'refresh-live',
                      'trakt.token.expires': LATER, 'trakt.authed.clientid': 'umbrella-app',
                      'trakt.user.name': 'viewer'})
        result, settings, _, _ = self.run_patch()
        self.assertIsNone(result)
        self.assertEqual(settings['trakt.token'], 'old')

    def test_an_adopted_pair_already_past_its_expiry_is_renewed_at_once(self):
        self.guest_pov(**{'trakt.expires': '90000'})   # newer than ours (1000), long expired
        result, settings, notifications, requests = self.run_patch()
        self.assertEqual(result, {'ok': True})
        self.assertEqual((settings['trakt.token'], settings['trakt.refresh']), ('live2', 'refresh-live2'))
        self.assertEqual(notifications, [])
        self.assertEqual(len(requests), 4)   # the 401, the refused renewal, the adopted pair's renewal, the retry

    def test_another_profiles_umbrella_holding_the_newest_pair_is_taken(self):
        settings_xml(self.guest / 'addon_data/plugin.video.umbrella/settings.xml',
                     {'trakt.user.token': 'live', 'trakt.refreshtoken': 'refresh-live',
                      'trakt.token.expires': LATER, 'trakt.authed.clientid': 'pov-app',
                      'trakt.user.name': 'viewer'})
        result, settings, _, _ = self.run_patch()
        self.assertEqual(result, {'ok': True})
        self.assertEqual(settings['trakt.token'], 'live')

    def test_a_copy_with_our_access_token_and_a_newer_refresh_token_is_taken(self):
        self.guest_pov(**{'trakt.token': 'old'})
        _, settings, _, _ = self.run_patch()
        self.assertEqual((settings['trakt.refresh'], settings['trakt.expires']), ('refresh-live', LATER))

    def test_a_failed_connection_is_not_a_reason_to_take_another_pair(self):
        self.guest_pov()
        result, settings, _, _ = self.run_patch(refresh_status=503)
        self.assertIsNone(result)
        self.assertEqual(settings['trakt.token'], 'old')


if __name__ == '__main__':
    unittest.main()
