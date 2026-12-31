"""Account Manager 1.2.2: Trakt's new sign-in address, and one plain question when the sign-in is refused.

Trakt closes the old address for signing in and renewing on 1 Feb 2027, and from 1 Jan 2027 it logs out the
users of applications whose developer did not identify himself -- Account Manager's developer retired in
November. Before this version a refused sign-in was an English toast every two minutes.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'script.module.acctmgr' / 'lib' / 'acctmgr' / 'modules'


class Answer:
    def __init__(self, status, body=None, text=None):
        self.status_code, self.body = status, body
        self.text = text if text is not None else ('' if body is None else json.dumps(body))
        self.encoding = 'utf-8'

    def json(self):
        if self.body is None:
            raise ValueError('no JSON')
        return self.body


class Bench(unittest.TestCase):
    def setUp(self):
        self.settings = {}
        self.asked, self.answers, self.told, self.built = [], {}, [], []
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        control = types.ModuleType('acctmgr.modules.control')
        control.setting = lambda k: self.settings.get(k, '')
        control.setSetting = lambda k, v: self.settings.__setitem__(k, v)
        control.addonVersion = lambda: '1.2.2'
        control.joinPath, control.iconsPath = os.path.join, lambda: ''
        control.notification = lambda title=None, message=None, icon=None, **k: self.told.append(message)
        control.sleep = lambda ms: None
        control.lang = str
        control.steps = []
        for name in ('unpatch_all_services', 'apply_default_trakt_api_keys', 'delete_synclist'):
            setattr(control, name, (lambda n: lambda: control.steps.append(n))(name))
        self.control = control
        log = MagicMock()
        var = types.ModuleType('acctmgr.modules.var')
        var.acctmgr_datapath = self.folder.name
        var.tk_sync_list = os.path.join(self.folder.name, 'trakt_sync_list.json')
        self.var = var
        requests = types.ModuleType('requests')
        requests.exceptions = types.SimpleNamespace(RequestException=OSError)
        requests.post = lambda url, json=None, headers=None, timeout=None: self._web('POST', url, json, headers)
        requests.get = lambda url, headers=None, timeout=None: self._web('GET', url, None, headers)
        base = types.ModuleType('acctmgr.modules.auth.base_auth')

        class BaseDeviceAuth:
            msg_expired = 'expired'
            token_data = _auth_error = None

            def abort_auth(self, message=None):
                self._auth_error = message

            def increase_poll_interval(self, seconds=5):
                self.slower = seconds

            def authenticate(self):
                return bool(self.get_device_code())
        base.BaseDeviceAuth = BaseDeviceAuth
        self.addons = {}

        class Addon:
            def __init__(inner, addon_id):
                inner.kept = self.addons[addon_id]

            def getSetting(inner, key):
                return inner.kept.get(key, '')

            def setSetting(inner, key, value):
                inner.kept[key] = value
        self.xbmc = MagicMock()
        self.xbmc.getCondVisibility.side_effect = self._cond
        self.quiet = True
        self.xbmcgui = MagicMock()
        self.yesno = self.xbmcgui.Dialog.return_value.yesno
        modules = types.ModuleType('acctmgr.modules')
        modules.__path__ = []
        auth = types.ModuleType('acctmgr.modules.auth')
        auth.__path__ = []
        modules.control, modules.log_utils, modules.var, modules.auth = control, log, var, auth
        top = types.ModuleType('acctmgr')
        top.__path__, top.modules = [], modules
        auth.base_auth = base
        fakes = {'xbmc': self.xbmc, 'xbmcgui': self.xbmcgui, 'requests': requests, 'acctmgr': top,
                 'xbmcaddon': types.SimpleNamespace(Addon=Addon), 'acctmgr.modules': modules,
                 'acctmgr.modules.control': control, 'acctmgr.modules.log_utils': log,
                 'acctmgr.modules.var': var, 'acctmgr.modules.auth': auth, 'acctmgr.modules.auth.base_auth': base}
        gate = patch.dict(sys.modules, fakes)
        gate.start()
        self.addCleanup(gate.stop)
        self.trakt = self._load('acctmgr.modules.auth.trakt', LIB / 'auth' / 'trakt.py')
        auth.trakt = self.trakt
        self.again = self._load('acctmgr.modules.trakt_again', LIB / 'trakt_again.py')
        modules.trakt_again = self.again

    def _load(self, name, path):
        spec = importlib.util.spec_from_file_location(name, str(path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    def _cond(self, what):
        if what.startswith('System.AddonIsEnabled'):
            return what[len('System.AddonIsEnabled('):-1] in self.addons
        return self.quiet

    def _web(self, method, url, data, headers):
        self.asked.append((method, url, data, headers))
        answer = self.answers[url.split('.tv/')[1]]
        return answer.pop(0) if isinstance(answer, list) else answer

    def signed_in(self, expires='99999999999'):
        self.settings.update({'trakt.token': 'dead', 'trakt.refresh': 'old', 'trakt.expires': expires})


class TheAddresses(Bench):
    def test_signing_in_and_renewing_go_to_the_new_host_and_the_rest_stays(self):
        self.answers = {'oauth/device/code': Answer(200, {'verification_url': 'https://x/activate', 'user_code': 'AB',
                                                          'device_code': 'd'}),
                        'oauth/device/token': Answer(400), 'oauth/revoke': Answer(200, {}),
                        'oauth/token': Answer(200, {'access_token': 'a', 'refresh_token': 'r', 'expires_in': 604800}),
                        'users/me': Answer(200, {'username': 'u'})}
        t = self.trakt.Trakt()
        self.assertEqual(t.get_device_code()['qr_data'], 'https://x/activate/AB')
        t.poll_token({'device_code': 'd'})
        self.assertIsNone(t._auth_error)
        self.assertTrue(t.refresh_token())
        self.assertEqual(t.account_info(), {'username': 'u'})
        with patch.dict(sys.modules, {'acctmgr.modules.sync': MagicMock()}):
            t.revoke()
        hosts = {u.split('.tv/')[1]: u.split('/')[2] for _m, u, _d, _h in self.asked}
        self.assertEqual(hosts.pop('users/me'), 'api.trakt.tv')
        self.assertEqual(set(hosts), {'oauth/device/code', 'oauth/device/token', 'oauth/token', 'oauth/revoke'})
        self.assertEqual(set(hosts.values()), {'auth.trakt.tv'})
        # Trakt's door turns away whoever does not say who is asking
        self.assertTrue(all(h['User-Agent'] == 'AccountManagerLite/1.2.2' for _m, _u, _d, h in self.asked))

    def test_no_other_place_in_the_addon_signs_in_at_the_old_address(self):
        for path in (ROOT / 'script.module.acctmgr').rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('api.trakt.tv/oauth', text, path.name)


class ARefusal(Bench):
    def test_what_counts_as_one(self):
        r = self.trakt.refusal
        self.assertEqual(r(400, '{"error":"invalid_grant"}'), 'login')
        self.assertEqual((r(403, ''), r(401, '{"error":"invalid_client"}')), ('app', 'app'))
        for status, text in ((403, '<!DOCTYPE html>'), (403, 'error code: 1010'), (500, 'x'), (429, ''), (401, '')):
            self.assertEqual(r(status, text), '', (status, text))

    def test_a_refused_renewal_is_not_asked_again_and_says_nothing_in_english(self):
        self.signed_in()
        self.answers = {'oauth/token': Answer(400, {'error': 'invalid_grant'})}
        t = self.trakt.Trakt()
        self.assertFalse(t.refresh_token())
        self.assertFalse(t.refresh_token())
        self.assertEqual((len(self.asked), self.told, self.trakt.refused()), (1, [], 'login'))
        self.settings['trakt.refresh'] = 'new'		# signed in again: everything is open again
        self.assertEqual(self.trakt.refused(), '')

    def test_a_passing_trouble_is_told_once(self):
        self.signed_in()
        self.answers = {'oauth/token': Answer(502, text='<html>')}
        t = self.trakt.Trakt()
        for _ in range(3):
            self.assertFalse(t.refresh_token())
        self.assertEqual((len(self.asked), len(self.told), self.trakt.refused()), (3, 1, ''))

    def test_a_refusal_without_a_reason_counts_only_when_it_comes_again(self):
        self.signed_in()
        now = [1000.0]
        bare = Answer(403, text='Forbidden')
        self.answers = {'users/me': bare, 'oauth/token': bare}
        with patch.object(self.trakt.time, 'monotonic', lambda: now[0]):
            t = self.trakt.Trakt()
            self.assertEqual((t.still_welcome(), self.trakt.refused()), ('doubt', ''))
            now[0] += 120
            self.assertFalse(t.refresh_token())
            self.assertEqual(self.trakt.refused(), '')
            self.answers['users/me'] = Answer(200, {})		# it passed: the next one is a first one again
            self.assertEqual(t.still_welcome(), 'ok')
            self.answers['users/me'], now[0] = bare, now[0] + 120
            self.assertEqual(t.still_welcome(), 'doubt')
            now[0] += 181
            self.assertEqual((t.still_welcome(), self.trakt.refused()), ('app', 'app'))

    def test_only_the_token_that_was_sent_is_marked(self):
        self.signed_in()

        def meanwhile(method, url, data, headers):
            self.settings['trakt.refresh'] = 'renewed by another'
            return Answer(400, {'error': 'invalid_grant'})
        with patch.object(self, '_web', meanwhile):
            self.assertFalse(self.trakt.Trakt().refresh_token())
        self.assertEqual(self.trakt.refused(), '')

    def test_whoever_renews_the_addons_get_the_new_token(self):
        self.signed_in()
        self.answers = {'users/me': Answer(401), 'oauth/token': Answer(200, {'access_token': 'a', 'refresh_token': 'b'})}
        self.assertEqual(self.trakt.Trakt().still_welcome(), 'ok')
        self.assertEqual((self.settings['trakt.token'], self.settings['am_trakt_sync_pending']), ('a', 'true'))

    def test_the_look_at_the_start(self):
        self.signed_in()
        for answer, renew, want in ((Answer(200, {}), None, 'ok'), (Answer(403), None, 'doubt'),
                                    (Answer(403, {'error': 'invalid_client'}), None, 'app'),
                                    (Answer(403, text='<html>'), None, ''), (Answer(503, text='x'), None, ''),
                                    (Answer(401), Answer(400, {'error': 'invalid_grant'}), 'login'),
                                    (Answer(401), Answer(200, {'access_token': 'a', 'refresh_token': 'b'}), 'ok')):
            self.trakt._refused[:], self.trakt._doubt[0] = ['', ''], None
            self.answers = {'users/me': answer, 'oauth/token': renew}
            self.assertEqual(self.trakt.Trakt().still_welcome(), want)

    def test_an_application_refused_at_the_sign_in_leads_to_pov(self):
        self.answers = {'oauth/device/code': Answer(403)}
        self.addons['plugin.video.pov'] = {}
        self.yesno.return_value = False
        self.assertFalse(self.trakt.Trakt().auth())
        self.yesno.return_value = True
        with self.assertRaises(SystemExit):
            self.trakt.Trakt().auth()
        self.xbmc.executebuiltin.assert_called_once_with('RunPlugin(plugin://plugin.video.pov/?mode=myservices)')

    def test_a_sign_in_that_did_not_start_for_another_reason_asks_nothing(self):
        self.answers = {'oauth/device/code': Answer(500, text='x')}
        self.assertFalse(self.trakt.Trakt().auth())
        self.yesno.assert_not_called()


class TheQuestion(Bench):
    def setUp(self):
        super().setUp()
        self.signed_in()
        self.addons['plugin.video.pov'] = {'trakt.token': 'dead', 'trakt.refresh': '1', 'trakt_user': 'u',
                                           'watched_indicators': '1', 'trakt_indicators_active': 'true'}
        self.addons['plugin.video.umbrella'] = {'trakt.user.token': 'its own'}

    def test_yes_gives_the_addons_back_and_opens_povs_own_sign_in(self):
        self.yesno.return_value = True
        self.assertTrue(self.again.ask('login'))
        self.assertEqual(self.control.steps, ['unpatch_all_services', 'apply_default_trakt_api_keys',
                                              'delete_synclist'])
        self.assertEqual(self.addons['plugin.video.pov'], {'trakt.token': '', 'trakt.refresh': '', 'trakt_user': '',
                                                           'trakt.expires': '', 'watched_indicators': '0',
                                                           'trakt_indicators_active': 'false'})
        # a sign-in Account Manager did not write is not ours to remove
        self.assertEqual(self.addons['plugin.video.umbrella'], {'trakt.user.token': 'its own'})
        self.assertEqual(self.settings['trakt.token'], '')
        self.xbmc.executebuiltin.assert_called_once_with('RunPlugin(plugin://plugin.video.pov/?mode=myservices)')

    def test_other_synced_addons_need_account_manager_unless_trakt_refuses_it(self):
        with open(self.var.tk_sync_list, 'w') as f:
            json.dump({'addon_list': ['POV', 'TMDb Helper']}, f)
        self.yesno.return_value = True
        self.again.ask('login')
        self.xbmc.executebuiltin.assert_called_once_with('RunScript(script.module.acctmgr, action=traktAuth)')
        self.assertEqual(self.settings['trakt.token'], 'dead')
        self.again.ask('app')
        self.assertEqual(self.settings['trakt.token'], '')

    def test_whoever_signed_in_in_pov_itself_is_left_alone(self):
        own = {'trakt.token': 'good', 'trakt.refresh': 'its own', 'trakt_user': 'u', 'watched_indicators': '1'}
        self.addons['plugin.video.pov'] = dict(own)
        self.answers = {'users/me': Answer(401), 'oauth/token': Answer(400, {'error': 'invalid_grant'})}
        self.again._watch(types.SimpleNamespace(waitForAbort=lambda s: self.fail('it waited')))
        self.again.to_pov()
        self.assertFalse(self.again.offer_pov())
        self.yesno.assert_not_called()
        self.assertEqual((self.control.steps, self.addons['plugin.video.pov']), ([], own))
        self.xbmc.executebuiltin.assert_not_called()
        # an older token of Account Manager's in POV (its sync did not end) is not POV's own
        self.addons['plugin.video.pov'] = {'trakt.token': 'older', 'trakt.refresh': '1'}
        self.assertFalse(self.again.pov_has_its_own())

    def test_a_new_sign_in_while_it_waits_ends_the_question(self):
        self.answers = {'users/me': Answer(401), 'oauth/token': Answer(400, {'error': 'invalid_grant'})}
        waits = []

        def wait(seconds):
            waits.append(seconds)
            self.settings['trakt.refresh'] = 'new'
            return len(waits) > 6
        self.again._watch(types.SimpleNamespace(waitForAbort=wait))
        self.yesno.assert_not_called()
        self.assertEqual(waits[-1], 60)

    def test_never_over_a_film_and_a_trailer_is_no_film(self):
        q = self.again.QUIET
        self.assertIn('[!Player.HasMedia | !String.IsEmpty(Window(home).Property(povil.tr.on))', q)
        self.assertEqual(q.count('['), q.count(']'))
        trailers = (ROOT / 'plugin.program.kodipovilwizard/resources/libs/trailers.py').read_text(encoding='utf-8')
        for name in ('povil.tr.on', 'povil.tr.opening'):
            self.assertIn("'%s'" % name, trailers)

    def test_not_now_is_kept_for_a_week_and_only_for_this_sign_in(self):
        self.yesno.return_value = False
        self.assertFalse(self.again.ask('login'))
        self.assertTrue(self.again.said_later('old'))
        self.assertFalse(self.again.said_later('another'))
        with patch.object(self.again.time, 'time', lambda: 8 * 86400 + __import__('time').time()):
            self.assertFalse(self.again.said_later('old'))
        with patch.object(self.again.time, 'time', lambda: __import__('datetime').datetime(2020, 1, 1).timestamp()):
            self.assertFalse(self.again.said_later('old'))		# the clock of the device went back
        self.assertNotIn('old', (Path(self.folder.name) / 'trakt_later.json').read_text())
        self.assertEqual(self.settings['trakt.token'], 'dead')

    def test_it_waits_for_a_quiet_home_and_asks_once(self):
        self.answers = {'users/me': Answer(401), 'oauth/token': Answer(400, {'error': 'invalid_grant'})}
        self.quiet, waits = False, []

        def wait(seconds):
            self.assertGreater(seconds, 0)
            waits.append(seconds)
            self.quiet = len(waits) > 5
            return False
        self.yesno.return_value = False
        self.again._watch(types.SimpleNamespace(waitForAbort=wait))
        self.yesno.assert_called_once()
        self.assertEqual(len(waits), 8)
        self.again._watch(types.SimpleNamespace(waitForAbort=wait))		# the next start: "not now" holds
        self.yesno.assert_called_once()

    def test_nobody_signed_in_means_no_question_to_trakt(self):
        self.settings['trakt.token'] = ''
        self.again._watch(types.SimpleNamespace(waitForAbort=lambda s: self.fail('it waited')))
        self.assertEqual(self.asked, [])

    def test_the_service_starts_it_after_its_own_renewal(self):
        text = (ROOT / 'script.module.acctmgr/lib/startup.py').read_text(encoding='utf-8')
        body = text[text.index('# START SERVICES'):]
        self.assertLess(body.index('TraktStartup()'), body.index('trakt_again.start(MONITOR)'))
        self.assertLess(body.index('trakt_again.start(MONITOR)'), body.index('StartupManager()'))


if __name__ == '__main__':
    unittest.main()
