"""本人Xの自動投稿が出たかを、Dropbox にも残す（gitの記録の保存に失敗しても、予備の時刻に二度出さない）。
post-queue の台帳とは別のファイル（同時に書いて消し合わないように）。読めないとき・鍵がないときは、今までどおり git の記録だけで判断する。"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "post"))
STORE = "/post-bot/x_archive_posted.json"


def seen(key):
    """出し済みなら記録（{"id":…}）。なければ None。"""
    if not os.environ.get("DROPBOX_REFRESH_TOKEN"):
        return None
    try:
        import media
        return media.read_ledger(STORE).get(key)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 出し済みの記録（Dropbox）を読めない（{type(e).__name__}）。gitの記録だけで判断する")
        return None


def record(key, tid):
    if not os.environ.get("DROPBOX_REFRESH_TOKEN"):
        return
    try:
        import media
        led = media.read_ledger(STORE)
        cut = (dt.date.today() - dt.timedelta(days=60)).isoformat()
        led = {k: v for k, v in led.items() if v.get("at", "9") >= cut}
        led[key] = {"id": tid, "at": dt.date.today().isoformat()}
        media.write_json(STORE, led)
    except Exception as e:  # noqa: BLE001  投稿は出ているので落とさない
        print(f"⚠ 出し済みの記録（Dropbox）を書けない（{type(e).__name__}）")
