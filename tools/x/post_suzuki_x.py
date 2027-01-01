#!/usr/bin/env python3
"""鈴木宏紀 本人名義の X に投稿する（ライブ告知専用）。
匿名ジャズ逸話アカウントの鍵（X_API_KEY 等）は絶対に使わない。本人用の SUZUKI_X_* だけを読む。
使い方: python3 post_suzuki_x.py "本文"   /  --dry-run で送信せず文字数だけ確認
"""
import base64, hashlib, hmac, json, os, re, secrets, sys, time, urllib.parse, urllib.request

URL = "https://api.x.com/2/tweets"
KEYS = ["SUZUKI_X_API_KEY", "SUZUKI_X_API_SECRET", "SUZUKI_X_ACCESS_TOKEN", "SUZUKI_X_ACCESS_TOKEN_SECRET"]
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "posted_log.jsonl")

def weighted_len(text):
    text = re.sub(r"https?://\S+", "x" * 23, text)
    n = 0
    for ch in text:
        cp = ord(ch)
        light = (cp <= 0x10FF or 0x2000 <= cp <= 0x200D or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037)
        n += 1 if light else 2
    return n

def q(s):
    return urllib.parse.quote(str(s), safe="~-._")

def creds():
    missing = [k for k in KEYS if not os.environ.get(k)]
    if missing:
        sys.exit("本人用の鍵が未設定: " + ", ".join(missing) + "（匿名アカウントの鍵では代用しない）")
    return [os.environ[k] for k in KEYS]

def auth_header(method, url):
    ck, cs, tk, ts = creds()
    p = {"oauth_consumer_key": ck, "oauth_nonce": secrets.token_hex(16),
         "oauth_signature_method": "HMAC-SHA1", "oauth_timestamp": str(int(time.time())),
         "oauth_token": tk, "oauth_version": "1.0"}
    base = "&".join([method, q(url), q("&".join(f"{q(k)}={q(v)}" for k, v in sorted(p.items())))])
    key = f"{q(cs)}&{q(ts)}".encode()
    p["oauth_signature"] = base64.b64encode(hmac.new(key, base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{q(k)}="{q(v)}"' for k, v in sorted(p.items()))

def get_json(url, params):
    # OAuth1 の署名にクエリも含める
    ck, cs, tk, ts = creds()
    p = {"oauth_consumer_key": ck, "oauth_nonce": secrets.token_hex(16),
         "oauth_signature_method": "HMAC-SHA1", "oauth_timestamp": str(int(time.time())),
         "oauth_token": tk, "oauth_version": "1.0"}
    allp = dict(p); allp.update(params)
    base = "&".join(["GET", q(url), q("&".join(f"{q(k)}={q(v)}" for k, v in sorted(allp.items())))])
    key = f"{q(cs)}&{q(ts)}".encode()
    p["oauth_signature"] = base64.b64encode(hmac.new(key, base.encode(), hashlib.sha1).digest()).decode()
    hdr = "OAuth " + ", ".join(f'{q(k)}="{q(v)}"' for k, v in sorted(p.items()))
    full = url + "?" + "&".join(f"{q(k)}={q(v)}" for k, v in params.items())
    with urllib.request.urlopen(urllib.request.Request(full, headers={"Authorization": hdr}), timeout=30) as r:
        return json.load(r)

def save_followers(n, path=None):
    """フォロワー数を1日1行で followers.csv に残す（同じ日は新しい数字に置きかえる）。取れない日は何もしない。"""
    if n is None:
        return
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "followers.csv")
    day = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))  # 日本時間の日付
    rows = [l.strip() for l in open(path)][1:] if os.path.exists(path) else []
    rows = [l for l in rows if l and not l.startswith(day + ",")] + [f"{day},{n}"]
    with open(path, "w") as f:
        f.write("\n".join(["date,followers"] + rows) + "\n")


def save_private(log, rows, now, write=None):
    """本人にしか見えない数字（反応数、プロフィールのクリックなど）は、公開の記録に書かず Dropbox の非公開の場所へ。
    前に公開の記録へ書いた分も、Dropboxに保存できたときだけ記録から外す。保存できなくても、公開の数字の記録は止めない。"""
    lines = open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
    clean = []
    for l in lines:
        try:
            r = json.loads(l)
        except ValueError:
            clean.append(l)
            continue
        if "nonpublic" in r:
            v = r.pop("nonpublic")
            if v:
                rows = rows + [{"checked": r["checked"], "id": r["id"], "nonpublic": v}]
            l = json.dumps(r, ensure_ascii=False)
        clean.append(l)
    if not rows:
        return
    try:
        if write is None:
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "post"))
            import media
            write = media.write_json
        write(f"/sns-analysis/x_private/{now}.json", rows)
    except Exception as e:  # noqa: BLE001  理由の中身は公開の記録に出さない
        print(f"非公開の数字は保存できなかった（{type(e).__name__}）", file=sys.stderr)
        return
    if clean != lines:
        with open(log + ".tmp", "w", encoding="utf-8") as f:
            f.write("\n".join(clean) + "\n")
        os.replace(log + ".tmp", log)


def metrics(n=20):
    """自分の最近の投稿の時刻と反応（表示・いいね・RT・返信・ブクマ）を metrics_log.jsonl に追記して表示する。"""
    u = get_json("https://api.x.com/2/users/me", {"user.fields": "public_metrics"})["data"]
    me = u["id"]
    save_followers((u.get("public_metrics") or {}).get("followers_count"))
    d = get_json(f"https://api.x.com/2/users/{me}/tweets",
                 {"max_results": str(max(5, min(n, 100))), "tweet.fields": "created_at,public_metrics,non_public_metrics"})
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "metrics_log.jsonl")
    now, private = int(time.time()), []
    with open(out, "a") as f:
        for t in d.get("data", []):
            row = {"checked": now, "id": t["id"], "created_at": t["created_at"],
                   "public": t.get("public_metrics"), "text_head": t["text"][:30]}
            if t.get("non_public_metrics"):
                private.append({"checked": now, "id": t["id"], "nonpublic": t["non_public_metrics"]})
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(json.dumps(row, ensure_ascii=False))
    save_private(out, private, now)

def post(text, reply_to=None, media_ids=None):
    n = weighted_len(text)
    if n > 280:
        sys.exit(f"長すぎ: {n}/280")
    body = {"text": text}
    if reply_to:
        body["reply"] = {"in_reply_to_tweet_id": str(reply_to)}
    if media_ids:
        body["media"] = {"media_ids": [str(m) for m in media_ids]}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": auth_header("POST", URL), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tid = json.load(r)["data"]["id"]
    except urllib.error.HTTPError as e:
        sys.exit(f"X API error {e.code}: {e.read().decode(errors='replace')}")
    with open(LOG, "a") as f:
        row = {"id": tid, "ts": int(time.time()), "text": text}
        if reply_to:
            row["reply_to"] = str(reply_to)
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return tid

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == "--check":
        # 鍵の有無と形だけ見る（値は出さない）。GET /2/users/me で本人のアカウントか確かめる。
        for k in KEYS:
            v = os.environ.get(k, "")
            print(f"{k}: {'あり' if v else 'なし'} 長さ{len(v)} 空白{'あり' if v != v.strip() or ' ' in v else 'なし'}")
        me = "https://api.x.com/2/users/me"
        req = urllib.request.Request(me, headers={"Authorization": auth_header("GET", me)})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print("アカウント:", json.load(r)["data"]["username"])
        except urllib.error.HTTPError as e:
            print(f"X API {e.code}: {e.read().decode(errors='replace')[:300]}")
        sys.exit(0)
    if args[0] == "--delete":
        # 自分の投稿を1件消す（本人の指示があった時だけ使う）
        url = f"https://api.x.com/2/tweets/{args[1]}"
        req = urllib.request.Request(url, method="DELETE", headers={"Authorization": auth_header("DELETE", url)})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print(r.read().decode())
        except urllib.error.HTTPError as e:
            print(f"X API {e.code}: {e.read().decode(errors='replace')[:300]}")
        sys.exit(0)
    if args[0] == "--metrics":
        try:
            metrics(int(args[1]) if len(args) > 1 else 20)
        except urllib.error.HTTPError as e:
            print(f"X API {e.code}: {e.read().decode(errors='replace')[:300]}")
        sys.exit(0)
    if args[0] == "--dry-run":
        t = args[1]; print(f"{weighted_len(t)}/280"); sys.exit(0)
    if args[0] == "--reply":
        # 自分の投稿への返信（2026-12-09〜 外部リンクは本文に入れず返信に置く）: --reply <投稿ID> "リンクの行"
        print(post(args[2], reply_to=args[1])); sys.exit(0)
    print(post(args[0]))
