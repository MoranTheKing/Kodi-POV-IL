"""Kodi 21 can fall over a question nobody has asked it before (safe_labels.py, beside this file, says why). The Wizard, MoranSubs
and Onyx ask in the safe way. The other add-ons a viewer has do not, and most of them are not ours to change. But the list of
questions is one for the whole of Kodi: what stands in it once is never new again, whoever asks. So the Wizard's service names
everything they are known to ask as soon as it starts, under Kodi's own lock.

What they ask: python tools/asked_labels.py <a folder of add-ons> shows what is missing here (tests/test_known_labels.py does
the same for the add-ons and the patches of this repository).
"""
import xbmc

# POV, Umbrella, Otaku, Idan Plus, FENtastic's helper, TMDb Helper, DarkSubs, the smaller ones, and the Wizard's own additions to them
ASKED = """
Container.Content  Container.Content()  Container.CurrentItem  Container.FolderName  Container.FolderPath  Container.ListItem.FileNameAndPath
Container.ListItem.FolderPath  Container.ListItem.Icon  Container.ListItem.Label  Container.ListItem.Title  Container.NumAllItems
Container.NumItems  Container.PluginCategory  Container.PluginName  Container.TotalWatched  Container.Viewmode
ListItem.AddonName  ListItem.Artist  ListItem.ChannelName  ListItem.ChannelNumberLabel  ListItem.DBID  ListItem.DBType  ListItem.EndTime
ListItem.Episode
ListItem.FileNameAndPath  ListItem.FolderPath  ListItem.IMDBNumber  ListItem.Icon  ListItem.Label  ListItem.OriginalTitle  ListItem.Path
ListItem.Mpaa  ListItem.PlayCount  ListItem.Tagline
ListItem.Plot  ListItem.Property(Addon.ID)  ListItem.Property(pov.extras_params)  ListItem.Property(tmdb_type)  ListItem.Season
ListItem.TVShowTitle  ListItem.Title  ListItem.UniqueId(imdb)  ListItem.UniqueId(tmdb)  ListItem.Year
Player.Art(artist.clearlogo)  Player.Art(artist.fanart)  Player.Art(artist.poster)  Player.Art(banner)  Player.Art(clearart)
Player.Art(clearlogo)  Player.Art(fanart)  Player.Art(icon)  Player.Art(landscape)  Player.Art(poster)  Player.Art(thumb)
Player.Art(tvshow.clearlogo)  Player.Art(tvshow.fanart)  Player.Art(tvshow.poster)  Player.Chapters  Player.FilenameAndPath  Player.Icon
Player.Volume
System.AddonUpdateCount  System.AddonVersion(skin.povil.onyx)  System.BuildVersion  System.CurrentControlID  System.OSVersionInfo
System.CurrentWindow  System.ProfileName  System.Time  Skin.String(focuscolor.name)  Skin.String(gradientcolor.name)
Window(10000).Property(povil.prebuild)  Window(10000).Property(povil.hears)  Window.Property(fentastic.trailer)  Window.Property(xmlfile)
VideoPlayer.Artist  VideoPlayer.ChannelGroup  VideoPlayer.ChannelName  VideoPlayer.ChannelNumberLabel  VideoPlayer.Country
VideoPlayer.DBID  VideoPlayer.Director  VideoPlayer.Episode  VideoPlayer.Genre  VideoPlayer.IMDBNumber  VideoPlayer.OriginalTitle
VideoPlayer.PlayCount  VideoPlayer.Plot  VideoPlayer.PlotOutline  VideoPlayer.Premiered  VideoPlayer.Rating  VideoPlayer.Season
VideoPlayer.Studio  VideoPlayer.TVShowTitle  VideoPlayer.TagLine  VideoPlayer.Title  VideoPlayer.Top250  VideoPlayer.Trailer
VideoPlayer.TvShowDBID  VideoPlayer.UniqueID(imdb)  VideoPlayer.UniqueID(tmdb)  VideoPlayer.VideoResolution  VideoPlayer.Votes
VideoPlayer.Writer  VideoPlayer.Year  VideoPlayer.mpaa
""".split()

# YouTube asks about the list it filled last, by the number that list has in the skin (the views of Onyx, FENtastic and Estuary)
VIEWS = tuple(range(50, 60)) + (500, 501, 502, 504, 510, 630, 631)
OF_THE_LIST = ('CurrentItem', 'FolderName', 'FolderPath')
OF_THE_ROW = ('Artist', 'FileNameAndPath', 'PlayCount', 'Title') + tuple(
    'Property(%s)' % name for name in ('bookmark_id', 'channel_id', 'playlist_id', 'playlist_item_id', 'subscription_id', 'video_id'))
YOUTUBE = (['Window(home).Property(plugin.video.youtube-container_id)']
           + ['Container(%d).%s' % (view, name) for view in VIEWS for name in OF_THE_LIST]
           + ['Container(%d).ListItem(0).%s' % (view, name) for view in VIEWS for name in OF_THE_ROW]
           + ['ListItem.%s' % name for name in OF_THE_ROW]
           + ['Player.position(%d).FilenameAndPath' % place for place in range(50)])

# FENtastic's rows, and its settings: only while it is the skin (a setting that is asked for is written into the file of the skin that is on)
ROWS = (11100, 11200, 11900, 12200, 12300, 12400, 12500, 12600, 12900, 13200, 13300, 13400, 13500, 13600, 13900, 14100, 15100, 15200,
        16200, 16300, 16400, 16500, 16600, 16900, 17200, 19011, 19012, 19013, 19014, 19015, 22011, 22012, 22013, 22014, 22015, 22016,
        23011, 23012, 27011, 27012, 27013, 27014, 27015, 27016, 27017, 27018, 27019, 27100, 27300, 42000, 43000)
FENTASTIC = (['Skin.String(category_widget_delay)', 'Skin.HasSetting(category_widget_display_delay)', 'Skin.String(mdblist_api_key)']
             + ['Container(%d).Position' % row for row in ROWS])


def everything(skin=''):
    return list(dict.fromkeys(ASKED + YOUTUBE + (FENTASTIC if skin == 'skin.fentastic' else [])))


def name_all():
    """Never in the way of the start: what cannot be named is asked the old way."""
    try:
        questions = everything(xbmc.getSkinDir())
        for i in range(0, len(questions), 100):
            xbmc.getCondVisibility(' | '.join('String.IsEmpty(%s)' % question for question in questions[i:i + 100]))
    except Exception:
        pass
