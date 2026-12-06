# MoranSubs' own Telegram app (my.telegram.org -> API development tools), the one MoranSubs connects to
# Telegram as. Every Telegram program needs one; MoranSubs used DarkSubs' (service.subtitles.All_Subs), and
# the build left DarkSubs on purpose -- without it "התחבר לטלגרם" could not work (a viewer, 6 Dec 2026).
# The app is the owner's: encoded here (tools/encode_telegram_app.py writes _APP), never readable in the code.
# It lets no one into an account -- each viewer logs in to their own with a code Telegram sends them.
import base64

_APP = b'fldEUlpiRldJH2cDXAcBFgIMdVtGWFZiRFFCGTAHDwABQwBfel5KVl4='
_KEY = b'MoranSubs-Telegram'


def _decode(blob):
    raw = base64.b64decode(blob)
    text = bytes(b ^ _KEY[i % len(_KEY)] for i, b in enumerate(raw)).decode('ascii')
    app_id, app_hash = text.split(':', 1)
    return int(app_id), app_hash


try:
    API_ID, API_HASH = _decode(_APP)
except Exception:
    API_ID, API_HASH = 0, ''
