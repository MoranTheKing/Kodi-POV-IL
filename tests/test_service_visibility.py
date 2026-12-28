"""Connected provider tiles must not depend on optional display names."""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'plugin.program.kodipovilwizard/resources/libs/patches/pov_visibility_mgr.py'


class ServiceVisibilityTests(unittest.TestCase):
    def load(self, settings, here=lambda ident:True):
        """The settings stand in files, as Kodi keeps them. No add-on can be opened: Kodi opens none that is switched off,
        and each is while a new version of it comes."""
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        for ident,values in settings.items(): self.save(ident,values)
        def off(ident): raise RuntimeError('Unknown addon id')
        modules={'xbmc':types.SimpleNamespace(LOGINFO=1,LOGWARNING=2,log=lambda *args:None,
                     getCondVisibility=lambda cond:here(cond[len('System.HasAddon('):-1])),
                 'xbmcaddon':types.SimpleNamespace(Addon=off), 'xbmcgui':types.SimpleNamespace(),
                 'xbmcvfs':types.SimpleNamespace(translatePath=lambda path:str(self.folder/path.split('special://',1)[1]))}
        with mock.patch.dict(sys.modules,modules):
            spec=importlib.util.spec_from_file_location('qa_service_visibility',SOURCE)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module

    def save(self, ident, values):
        path=self.folder/'profile/addon_data'/ident/'settings.xml'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(values if isinstance(values,str) else '<settings version="2">%s<setting id="other" default="true" /></settings>' % ''.join(
            '<setting id="%s">%s</setting>' % (key,escape(value)) for key,value in values.items()),'utf8')

    def with_a_home(self, module):
        """The home window of a running Kodi: what one add-on has found out, the next one reads there."""
        self.props={}
        window=types.SimpleNamespace(getProperty=lambda key:self.props.get(key,''),setProperty=self.props.__setitem__)
        module._home=lambda:window
        module._trigger_favourites_refresh=lambda:self.refreshed.append(True)
        self.refreshed=[]

    def test_native_pov_token_without_username_is_connected(self):
        module=self.load({'plugin.video.pov':{'trakt.token':'QA_OPAQUE'}})
        self.assertTrue(module._read_states()['trakt'])

    def test_account_manager_and_native_credentials_are_both_recognized(self):
        for settings in ({'script.module.acctmgr':{'trakt.token':'QA_OPAQUE'}},
                         {'plugin.video.pov':{'trakt_user':'tester'}}):
            self.assertTrue(self.load(settings)._read_states()['trakt'])
        self.assertFalse(self.load({})._read_states()['trakt'])

    def test_a_source_that_is_not_installed_is_not_asked_for(self):
        # Wizard 0.5.52: Account Manager is optional. Asking Kodi for a missing add-on writes an
        # EXCEPTION line into the viewer's log at every rebuild (QA clean install, 25 Nov 2026).
        # Its settings may be left behind: an account in them is not connected any more.
        saved={'script.module.acctmgr':{'mdblist.token':'QA_OPAQUE'},'plugin.video.pov':{'trakt.token':'QA_OPAQUE'}}
        module=self.load(saved,here=lambda ident:ident!='script.module.acctmgr')
        states=module._read_states()
        self.assertTrue(states['trakt']);self.assertIs(states['mdblist'],False)
        # Switched off, or a new version just coming into its place: it is here.
        (self.folder/'home/addons/script.module.acctmgr').mkdir(parents=True)
        self.assertTrue(module._read_states()['mdblist'])

    def test_a_switched_off_pov_keeps_its_accounts(self):
        # A viewer, 28 Dec 2026: with an update the lists of TMDb were gone from the favourites, and empty. POV is switched
        # off and on again after a change of ours in it; whoever asked just then heard "no account", till Kodi was started again.
        module=self.load({'plugin.video.pov':{'tmdb.account_id':'QA_OPAQUE'}},here=lambda ident:False)
        self.assertTrue(module.is_service_active('tmdb'));self.assertIs(module.connection('tmdb'),True)
        self.assertIs(module.connection('trakt'),False);self.assertIs(module.connection('!trakt'),True)

    def test_the_debrid_accounts_as_pov_keeps_them(self):
        module=self.load({'plugin.video.pov':{'tb.token':'QA','rd.token':'QA','pm.token':'QA'}})
        states=module._read_states()
        self.assertEqual([name for name in states if states[name]],['real_debrid','premiumize','torbox'])

    def test_what_cannot_be_read_right_now_changes_nothing(self):
        module=self.load({'plugin.video.pov':{'tmdb.account_id':'QA'}});self.with_a_home(module)
        self.assertIs(module.connection('tmdb'),True)
        for profile,known in (('same',True),('new',None)):
            with self.subTest(profile=profile):
                if profile=='new': module._profile_key=lambda:'another'
                self.save('plugin.video.pov','')            # Kodi is just writing it
                module._mem.clear()
                self.assertIs(module.connection('tmdb'),known);self.assertIs(module.connection('!tmdb'),known if known is None else False)
                self.assertEqual(self.props['povil.svc.tmdb'],'1')          # nor on the screen
                rows=[{'mode':'build_movie_list','action':'tmdb_my_movies'}]
                self.assertEqual(module.filter_navigator_list(rows),rows);self.assertTrue(module.is_item_visible(rows[0]))
                self.save('plugin.video.pov',{'trakt.token':'QA'});module._mem.clear()      # and is asked again at once
                self.assertIs(module.connection('tmdb'),False);self.assertIs(module.connection('trakt'),True)
                self.assertEqual(module.filter_navigator_list(rows),[]);self.assertFalse(module.is_item_visible(rows[0]))
                self.save('plugin.video.pov',{'tmdb.account_id':'QA_AGAIN'});module._mem.clear();module.connection('tmdb')
        self.assertEqual(len(self.refreshed),4)
        module._mem.clear();module._profile_key=lambda:'third'          # held by somebody else for a moment, and otherwise the same
        with mock.patch.object(module.os.path,'isfile',side_effect=PermissionError): self.assertIsNone(module.connection('tmdb'))
        module._mem.clear();self.assertIs(module.connection('tmdb'),True)

    def test_only_the_viewers_own_rows_of_tmdb_need_an_account(self):
        module=self.load({})
        for action in ('tmdb_my_movies','tmdb_favorites','tmdb_watchlist','tmdb_recommendations'):
            self.assertEqual(module.service_of({'action':action}),'tmdb',action)
        for action in ('tmdb_movies_popular','tmdb_tv_networks','tmdb_movies_recommendations'):
            self.assertIsNone(module.service_of({'action':action}),action)

    def test_refresh_does_not_reenter_a_current_favourites_writer(self):
        module=self.load({})
        module._home=lambda:types.SimpleNamespace(getProperty=lambda key:'writer')
        module.xbmc.getSkinDir=lambda: self.fail('Nested refresh reached filesystem')
        module._trigger_favourites_refresh()

    def test_profile_switch_bypasses_both_cache_tiers_even_with_same_fingerprint(self):
        for fingerprint in ('identical-mtime-and-size', ''):
            with self.subTest(fingerprint=fingerprint):
                module=self.load({})
                props={}
                window=types.SimpleNamespace(getProperty=lambda key:props.get(key,''),
                                             setProperty=lambda key,value:props.__setitem__(key,value))
                module._home=lambda:window
                module._profile_key=lambda:'master'
                module._fingerprint=lambda:fingerprint
                states=mock.Mock(side_effect=[{'mdblist':False}, {'mdblist':True}, {'mdblist':False}])
                module._read_states=states
                module._trigger_favourites_refresh=lambda:self.fail('Cross-profile refresh')
                self.assertFalse(module.is_service_active('mdblist'))
                self.assertFalse(module.is_service_active('mdblist'))
                self.assertEqual(states.call_count,1)
                module._profile_key=lambda:'guest'
                self.assertTrue(module.is_service_active('mdblist'))
                self.assertEqual(json.loads(props[module._WIN_PROP])['profile'],'guest')
                module._mem.clear()  # another plugin interpreter reads the global Home property
                module._profile_key=lambda:'master'
                self.assertFalse(module.is_service_active('mdblist'))
                self.assertEqual(states.call_count,3)

    def test_connected_mdblist_uses_merged_personal_routes_in_both_tabs(self):
        module=self.load({'plugin.video.pov':{'mdblist.token':'QA_OPAQUE'}})
        module._profile_key=lambda:'master'
        module._home=lambda:None
        module._fingerprint=lambda:''
        for name, route in module._MDBLIST_ROWS.items():
            items=[dict(mode=route['mode'],action='mdblist_watchlist',name=route['name'])]
            result=module.filter_navigator_list(items,name)
            self.assertEqual(result[0]['action'],route['action'])


if __name__=='__main__':unittest.main()
