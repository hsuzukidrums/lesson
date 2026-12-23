#!/usr/bin/env python3
"""メール・カレンダーを「読むだけ」の鍵を受け取り、Dropbox /post-bot/gmail_token.json に保存する（共有リンクなし）。
許可したあとのアドレス（localhost:8765/?code=...）は GitHub の鍵の欄 GMAIL_AUTH_URL に入れてもらう（チャットに貼らない）。
鍵やコードの値は表示しない。クライアントはYouTubeの数字の鍵と同じ（YT_CLIENT_ID / YT_CLIENT_SECRET）。
"""
import json, os, pathlib, sys, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "post"))
import media  # noqa: E402

STORE = "/post-bot/gmail_token.json"
CLIENT = "689857160159-639dmqb6todd3b18d90li9jor8sfihld.apps.googleusercontent.com"
NEED = {"https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/calendar.readonly"}


def main():
    url = os.environ.get("GMAIL_AUTH_URL", "").strip()
    code = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("code", [""])[0]
    if not code:
        sys.exit("GMAIL_AUTH_URL がないか、localhost:8765/?code=... の形ではありません")
    cid = os.environ["YT_CLIENT_ID"].strip()
    if cid != CLIENT:
        sys.exit("YT_CLIENT_ID が許可リンクのクライアントと違います")
    data = urllib.parse.urlencode({"code": code, "client_id": cid, "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
                                   "redirect_uri": "http://localhost:8765", "grant_type": "authorization_code"}).encode()
    try:
        with urllib.request.urlopen("https://oauth2.googleapis.com/token", data, timeout=40) as r:
            tok = json.load(r)
    except urllib.error.HTTPError as e:
        why = json.load(e).get("error", "")
        sys.exit(f"鍵に交換できません（{why}）。許可リンクからやり直して、10分以内に実行してください")
    if not tok.get("refresh_token") or set(tok.get("scope", "").split()) != NEED:
        sys.exit("権限が「メールとカレンダーを読むだけ」の2つと一致しないので保存しません。許可リンクからやり直してください")
    media.write_json(STORE, {"refresh_token": tok["refresh_token"]})
    print("鍵を保存しました")


if __name__ == "__main__":
    main()
