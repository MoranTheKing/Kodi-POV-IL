# File: plugin.program.kodipovilwizard/resources/libs/patches/pov_source_quality_v2.py

import re

import xbmc


def _dotted(name):
    """A release name as POV's own patterns read it: small letters, dots, a dot at both ends."""
    return '.%s.' % re.sub(r'[^a-z0-9]+', '.', (name or '').lower()).strip('.')


def before_filter(results):
    """The quality a source is judged by, put right BEFORE the viewer's limit is applied (run() below only repairs what is shown).

    POV cuts the episode's name out of a release's name before it reads the quality. Of a Hebrew name only its blanks
    and numbers are left there ("בין הזמנים" -> ".", "פרק 2" -> ".2"), so every dot went, or the first digits of
    2160p, and the source was called SD: 4K came through a limit of 1080p. POV keeps results for days, so this also
    cures what was stored before the cutting itself was put right (pov_source_name_cut).
    """
    try:
        from modules.source_utils import get_file_info, get_release_quality
        for item in results:
            if item.get('quality') != 'SD' or item.get('scrape_provider') != 'external':
                continue
            name = _dotted(item.get('name') or item.get('URLName'))
            if get_release_quality(name) not in ('4K', '1080p', '720p'):
                continue
            item['quality'], item['extraInfo'] = get_file_info(name_info=name)
    except Exception as e:
        xbmc.log('POV_WIZARD_PATCH [pov_source_quality_v2]: before the filter - %s' % e, xbmc.LOGWARNING)


def run(local_vars):
    """
    Mutates self.results in place before the enumeration loop begins.
    Upgrades incorrect 'SD' flags based on the actual release string.
    """
    try:
        self_obj = local_vars.get('self')
        if not self_obj or not hasattr(self_obj, 'results'):
            return

        from modules.source_utils import get_release_quality

        rank = {'4K': 0, '1080P': 1, '720P': 2, 'SD': 3}
        new_results = []

        for it in self_obj.results:
            if it.get('_pin_top'):
                new_results.append(it)
                continue

            qual = (it.get('quality') or 'SD').upper()
            if qual == 'SD':
                nm = it.get('URLName') or it.get('name') or ''
                real_q = get_release_quality(nm) if nm else ''

                # Upgrade logic
                if real_q.upper() in ('4K', '1080P', '720P'):
                    it['quality'] = real_q.upper()

            new_results.append(it)

        self_obj.results[:] = new_results
        # Sort keeping pinned items top, then quality, then size reversed -- a file that holds two episodes
        # (pov_double_episode, Wizard 0.5.76: S01E01E02) after the single episodes, or last when it starts at an
        # earlier episode than the one asked for. Every other source keeps the order it had.
        try:
            import pov_double_episode
            double = pov_double_episode.sort_key
        except Exception:
            double = lambda _item, quality: (0, quality, 0)
        self_obj.results.sort(key=lambda i: (
            0, (0, 0, 0), 0.0) if i.get('_pin_top') else (
            1, double(i, rank.get((i.get('quality') or 'SD').upper(), 3)), -float(i.get('size') or 0)
        ))

    except Exception as e:
        xbmc.log(f"POV_WIZARD_PATCH [pov_source_quality_v2]: Failed - {str(e)}", xbmc.LOGWARNING)