"""FBに出した動画が、ログインしていない人にも見えるかを1日1回だけ読む（投稿も変更もしない）。
2026-12の「開発モードで、出した動画が本人にしか見えない」を早く知るため。"""
import datetime as dt
import glob
import json
import os
import urllib.request

PAGE = "https://www.facebook.com/100347286253225"
PROFILE = "https://www.facebook.com/profile.php?id=100347286253225"  # アプリで出していないもの（読めるかの目安）
UA = "facebookexternalhit/1.1"


def readable(url):
    """ログインなしで中身が読めれば True。読めなければ False。通信できなければ例外。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return 'property="og:title"' in r.read().decode("utf-8", "replace")


def recent(done_dir, t, parse_at):
    """出して1時間〜3日のFB動画 (ファイル名, 番号)。"""
    out = []
    for p in sorted(glob.glob(os.path.join(done_dir, "*_facebook_*.json"))):
        try:
            d = json.load(open(p, encoding="utf-8"))
            r = d.get("result") or {}
            if d.get("kind") != "video" or r.get("status") != "posted" or not str(r.get("id", "")).isdigit():
                continue
            if dt.timedelta(hours=1) <= t - parse_at(r["posted_at"]) <= dt.timedelta(days=3):
                out.append((os.path.basename(p), str(r["id"])))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def check(done_dir, t, parse_at, read=readable):
    """(確かめられたか, 見えないファイル名の一覧)。
    ページ自体が読めないときは、FB側が機械を止めているだけかもしれないので「確かめられない」にする。"""
    vids = recent(done_dir, t, parse_at)
    if not vids:
        return True, []
    try:
        if not read(PROFILE):
            return False, []
        return True, [n for n, i in vids if not read(f"{PAGE}/videos/{i}/")]
    except Exception as e:  # noqa: BLE001
        print(f"FBがログインなしで見えるかを確かめられない（{type(e).__name__}）")
        return False, []
