#!/usr/bin/env python3
"""Threadsの公式のしくみが使えるかを、投稿せずに確かめる。
  ① 鍵でアカウント名を読む ② 画像1枚の下書き（container）を作り、出来上がりを待つ。公開（threads_publish）は呼ばない。
下書きは公開しなければどこにも出ず、Threads側で自動的に消える。"""
import sys

import media
import p_meta


def main():
    tok = p_meta.threads_token()
    me = p_meta._call("GET", f"{p_meta.THREADS}/me", {"fields": "username", "access_token": tok})
    print(f"鍵OK：@{me.get('username')}")
    try:
        files = media._rpc("files/list_folder", {"path": "/sns_queue"})["entries"]
        still = next(f["name"] for f in files if f["name"].startswith("threads_") and f["name"].endswith(".jpg"))
    except StopIteration:
        print("静止画がDropboxにまだ無いので、下書きづくりは試していない")
        return
    cid = p_meta._call("POST", f"{p_meta.THREADS}/me/threads", {"access_token": tok, "media_type": "IMAGE", "text": "test",
                       "image_url": media.temp_link(f"/sns_queue/{still}")})["id"]
    p_meta._wait(f"{p_meta.THREADS}/{cid}", tok, "status", "FINISHED", {"ERROR", "EXPIRED"}, minutes=5)
    print("下書きOK（公開はしていない）")
    try:
        d = p_meta._call("GET", f"{p_meta.THREADS}/me/threads_insights", {"metric": "followers_count", "access_token": tok})
        print(f"フォロワー数も読める：{d['data'][0]['total_value']['value']}")
    except Exception as e:  # noqa: BLE001  数字の許可がなくても投稿はできる
        print(f"フォロワー数は読めない（{str(e)[:120]}）")


if __name__ == "__main__":
    sys.exit(main())
