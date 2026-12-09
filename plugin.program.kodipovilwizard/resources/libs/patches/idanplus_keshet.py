"""Keshet 12's episodes in Idan Plus (Wizard 0.5.82; two optional hooks in resources/lib/keshet.py, patches_config.py).

A viewer, 9 Dec 2026: "the content in Idan Plus does not come up at all". In the QA Kodi Idan Plus 4.0.6 listed
everything, its live channels played, and so did Kan's and Reshet's episodes -- but 5 of 6 Keshet 12 episodes (old and
new, "חדשות הבוקר", "מאסטר שף", "ארץ נהדרת") stopped at once: Kodi "could not open file" / "Error creating demuxer".
Idan Plus asks Mako for an episode's stream on its AWS CDN first, and AWS's stream playlist is no HLS playlist any more
(inputstream.adaptive: "Cannot detect the manifest type"); the same episodes from Akamai played, 4 of 4. Idan Plus has
no newer version.

- order(): the CDNs Play() tries -- Akamai first, AWS second (its own "switch CDN" still means the other one first);
- checked(): the stream playlist Kodi will open, fetched the way Kodi fetches it (the User-Agent the ticket was asked
  with, no cookies): kept when it answers with an HLS playlist, else None -- Play() then tries the other CDN, as it
  does when a CDN gives no stream at all. An answer that does not come (a timeout, no network) keeps the link: Kodi
  would meet the same, and nothing is taken away. Links are never logged.
"""
import urllib.error
import urllib.request

CDNS = ('AKAMAI', 'AWS')


def order(switch=False):
    """The CDNs keshet.Play() tries, first to last."""
    return list(reversed(CDNS)) if switch else list(CDNS)


def checked(link, user_agent, timeout=10, opener=None):
    """`link` when its playlist is HLS (or when it cannot be asked), else None (see the module's doc)."""
    if not link:
        return link
    url = str(link).split('|', 1)[0]
    try:
        req = urllib.request.Request(url, headers={'User-Agent': user_agent or 'Mozilla/5.0'})
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as resp:
            head = resp.read(256)
    except urllib.error.HTTPError as exc:
        _log('the stream playlist answered HTTP %s: the other CDN' % exc.code)
        return None
    except Exception as exc:
        _log('the stream playlist was not checked (%s): kept' % type(exc).__name__)
        return link
    if head.lstrip(b'\xef\xbb\xbf').lstrip().startswith(b'#EXTM3U'):
        return link
    _log('the stream playlist is no HLS playlist: the other CDN')
    return None


def _log(text):
    try:
        import xbmc
        xbmc.log('[POV IL Keshet] %s' % text, xbmc.LOGINFO)
    except Exception:
        pass
