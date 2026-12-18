#!/usr/bin/env python3
"""Meta（インスタ・Facebookページ）の鍵を、期限のない「ページの鍵」に作り替えて Dropbox に保存する（最初の1回と、鍵を作り直したときだけ）。
鍵の値は表示しない。GitHub Actions の「Meta鍵の作り替え」から動かす。
必要: META_APP_SECRET（アプリ hsuzuki post bot のシークレット）、META_USER_TOKEN（グラフAPIエクスプローラで作った短い鍵）、Dropbox の鍵。
保存先: Dropbox /post-bot/meta.json（予約・アップ係が読む）"""
import datetime as dt, json, os, sys, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media  # noqa: E402

GRAPH = "https://graph.facebook.com/v23.0"
APP_ID = os.environ.get("META_APP_ID") or "2383433755826144"
PAGE_ID = os.environ.get("FB_PAGE_ID") or "100347286253225"
STORE = "/post-bot/meta.json"


def get(path, **q):
    url = f"{GRAPH}/{path}?" + urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        for v in q.values():
            body = body.replace(str(v), "***") if len(str(v)) > 20 else body
        sys.exit(f"Meta API {e.code} {path}: {body[:400]}")


def main():
    secret, short = os.environ["META_APP_SECRET"], os.environ["META_USER_TOKEN"]
    long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=APP_ID,
                    client_secret=secret, fb_exchange_token=short)["access_token"]
    pages = get("me/accounts", fields="id,name,access_token,instagram_business_account", access_token=long_user)["data"]
    print("見えるページ:", ", ".join(f"{p['name']}({p['id']})" for p in pages) or "なし")
    page = next((p for p in pages if p["id"] == PAGE_ID), None)
    if not page:
        sys.exit(f"ページ {PAGE_ID} が見つかりません。鍵を作るときにこのページを選んでください")
    ig = (page.get("instagram_business_account") or {}).get("id")
    info = get("debug_token", input_token=page["access_token"], access_token=f"{APP_ID}|{secret}")["data"]
    exp = info.get("expires_at", 0)
    print(f"ページ: {page['name']} / インスタ: {ig or '見つからない'} / 期限: {'なし' if not exp else dt.datetime.fromtimestamp(exp)}")
    print("権限:", ", ".join(info.get("scopes", [])))
    need = {"pages_manage_posts", "instagram_content_publish", "instagram_manage_insights"}
    if not need <= set(info.get("scopes", [])):
        print("⚠ 足りない権限:", ", ".join(sorted(need - set(info.get("scopes", [])))))
    media.write_json(STORE, {"page_token": page["access_token"], "page_id": page["id"], "ig_user_id": ig,
                             "saved_at": dt.datetime.now(dt.timezone.utc).isoformat(), "expires_at": exp})
    print("Dropbox に保存しました:", STORE)


if __name__ == "__main__":
    main()
