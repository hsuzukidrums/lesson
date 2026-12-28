#!/usr/bin/env python3
"""鈴木宏紀 本人X に動画つきで投稿する。同じフォルダの post_suzuki_x.py の鍵・署名を使う（SUZUKI_X_* だけ）。
使い方: python3 post_suzuki_x_video.py --dry-run 動画.mp4 "本文"   # 送信しない
        python3 post_suzuki_x_video.py --post    動画.mp4 "本文"   # 投稿（鈴木さんの確認後だけ）
※2026-11-24 作成。dry-run は確認済み、実際のアップロード・投稿は未テスト。X API v2 の分割アップロード。OAuth1.0a が通るかは初回に確認する。失敗しても自動で再送しない。
"""
import json, os, sys, time, urllib.error, urllib.request, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
# 同じフォルダ → producer/x-本人/ の順に post_suzuki_x.py を探す（どこに置いても動くように）
sys.path[:0] = [HERE, os.path.join(HERE, "producer", "x-本人")]
import post_suzuki_x as base
API = "https://api.x.com/2"
CHUNK = 4 * 1024 * 1024

def call(method, url, body=None, ctype=None):
    h = {"Authorization": base.auth_header(method, url)}
    if ctype: h["Content-Type"] = ctype
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            t = r.read()
            return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"X API error {e.code} {url}: {e.read().decode(errors='replace')[:400]}")

def check_video(path):
    """X の動画条件（mp4・512MB以下・140秒以下）を投稿前に確かめる。"""
    if not os.path.isfile(path): sys.exit(f"動画が見つからない: {path}")
    if not path.lower().endswith(".mp4"): sys.exit("mp4 以外は不可")
    mb = os.path.getsize(path) / 1e6
    if mb > 512: sys.exit(f"大きすぎ: {mb:.1f}MB（上限512MB）")
    info = ""
    try:
        import subprocess
        o = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height",
                                       "-of", "json", path], capture_output=True, text=True, timeout=30).stdout)
        dur = float(o["format"]["duration"])
        codecs = [st.get("codec_name") for st in o.get("streams", []) if st.get("codec_name")]
        wh = next((f"{st['width']}x{st['height']}" for st in o.get("streams", []) if st.get("width")), "?")
        if dur > 140: sys.exit(f"長すぎ: {dur:.1f}秒（上限140秒）")
        if "h264" not in codecs: sys.exit(f"映像が H.264 ではない: {codecs}")
        info = f"、{dur:.1f}秒、{wh}、{'/'.join(codecs)}"
    except (FileNotFoundError, KeyError, ValueError, json.JSONDecodeError):
        info = "（ffprobe で中身は確認できず）"
    return f"動画 {mb:.1f}MB{info}"

def upload(path, mtype="video/mp4", category="tweet_video"):
    size = os.path.getsize(path)
    d = call("POST", f"{API}/media/upload/initialize",
             json.dumps({"media_type": mtype, "total_bytes": size, "media_category": category}).encode(),
             "application/json")
    mid = d["data"]["id"]
    with open(path, "rb") as f:
        i = 0
        while True:
            c = f.read(CHUNK)
            if not c: break
            b = uuid.uuid4().hex
            body = (f'--{b}\r\nContent-Disposition: form-data; name="segment_index"\r\n\r\n{i}\r\n'
                    f'--{b}\r\nContent-Disposition: form-data; name="media"; filename="c{i}.mp4"\r\n'
                    'Content-Type: application/octet-stream\r\n\r\n').encode() + c + f"\r\n--{b}--\r\n".encode()
            call("POST", f"{API}/media/upload/{mid}/append", body, f"multipart/form-data; boundary={b}")
            i += 1
    info = call("POST", f"{API}/media/upload/{mid}/finalize").get("data", {}).get("processing_info")
    for _ in range(60):
        if not info or info.get("state") == "succeeded": return mid
        if info.get("state") == "failed": sys.exit(f"動画の処理に失敗: {info}")
        time.sleep(max(1, info.get("check_after_secs", 5)))
        # GET の署名はクエリも含める（base.get_json が対応）
        try:
            info = base.get_json(f"{API}/media/upload", {"command": "STATUS", "media_id": mid}).get("data", {}).get("processing_info")
        except urllib.error.HTTPError as e:
            sys.exit(f"X API error {e.code}（処理状況の確認）: {e.read().decode(errors='replace')[:400]}（投稿していません）")
    sys.exit("動画の処理が終わらないので中止（投稿していません）")

if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("--dry-run", "--post"): sys.exit(__doc__)
    mode, path, text = sys.argv[1:]
    try:
        n = base.weighted_len(text)
        if not text.strip(): sys.exit("本文が空")
        print(f"文字数 {n}/280、{check_video(path)}")
        if n > 280: sys.exit("長すぎ")
        base.creds()  # 鍵がそろっているかだけ確認（値は出さない）
    except BaseException:
        print("NOTSENT", file=sys.stderr, flush=True)
        raise
    if mode == "--dry-run":
        print("dry-run: 送信していません"); sys.exit(0)
    try:
        mid = upload(path)
    except BaseException:
        print("NOTSENT", file=sys.stderr, flush=True)  # まだ投稿の送信をしていない
        raise
    try:
        d = call("POST", f"{API}/tweets", json.dumps({"text": text, "media": {"media_ids": [mid]}}).encode(), "application/json")
    except SystemExit as e:
        if str(e).startswith("X API error 4"):
            print("REJECTED", file=sys.stderr, flush=True)  # 断られた（出ていない）
        raise
    print(d["data"]["id"])
    log = os.path.join(os.path.dirname(os.path.abspath(base.__file__)), "posted_video_log.jsonl")  # post_suzuki_x.py と同じ場所
    with open(log, "a") as f:
        f.write(json.dumps({"id": d["data"]["id"], "ts": int(time.time()), "file": os.path.basename(path), "text": text}, ensure_ascii=False) + "\n")
