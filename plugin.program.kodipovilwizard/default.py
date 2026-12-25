################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#                                                                              #
#  This Program is free software; you can redistribute it and/or modify        #
#  it under the terms of the GNU General Public License as published by        #
#  the Free Software Foundation; either version 2, or (at your option)         #
#  any later version.                                                          #
#                                                                              #
#  This Program is distributed in the hope that it will be useful,             #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of              #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the                #
#  GNU General Public License for more details.                                #
#                                                                              #
#  You should have received a copy of the GNU General Public License           #
#  along with XBMC; see the file COPYING.  If not, write to                    #
#  the Free Software Foundation, 675 Mass Ave, Cambridge, MA 02139, USA.       #
#  http://www.gnu.org/copyleft/gpl.html                                        #
################################################################################


if __name__ == '__main__':
    import sys
    from resources.libs.common import safe_labels       # before anything is read: Kodi 21 can fall over a new question

    _handle = int(sys.argv[1])
    _params = sys.argv[2][1:]

    # The Onyx home's favourites and live TV rows and its hero's details: straight to their modules, not the menus
    from urllib.parse import parse_qsl
    _query = dict(parse_qsl(_params))
    if _query.get('mode') == 'favourites_row':
        from resources.libs import favourites_row
        favourites_row.row(_handle)
    elif _query.get('mode') == 'favourite_series':
        from resources.libs import favourites_row
        favourites_row.add_series(_query)
    elif _query.get('mode') == 'favourite_run':
        from resources.libs import favourites_row
        favourites_row.run(_handle, _query)
    elif _query.get('mode') == 'pvr_row':
        from resources.libs import pvr_row
        pvr_row.row(_handle)
    elif _query.get('mode') == 'pvr_play':
        from resources.libs import pvr_row
        pvr_row.play(_handle, _query)
    elif _query.get('mode') == 'hero_details':
        from resources.libs import hero_details
        hero_details.run()
    elif _query.get('mode') == 'hero_warm':
        from resources.libs import hero_details
        hero_details.warm()
    elif _query.get('mode') == 'tonight':
        # "מה רואים הערב?": three titles drawn from POV's lists (the Onyx home's chip)
        from resources.libs import tonight
        tonight.main(_query)
    elif _query.get('mode') == 'year_review':
        # "השנה שלך בבילד": the viewer's year in numbers (the Onyx home's chip on the continue-watching screen)
        from resources.libs import year_review
        year_review.run()
    elif _query.get('mode') == 'phone_remote':
        # "הטלפון כשלט ומקלדת": a small page on the home network, the phone types into Kodi's keyboard and is a remote
        from resources.libs import phone_remote
        phone_remote.run(_query)
    else:
        from resources.libs.common import router
        dispatcher = router.Router()
        dispatcher.dispatch(_handle, _params)
