"""確認待ちの一覧と OK ボタン(12/17 鈴木さん「はい、お願いします」)。

- 一覧: 書き出し先の「確認待ち」フォルダ(自動点検に合格したもの)。
- 投稿の下書き: 同じフォルダの「<名前>_投稿.json」(各SNSの担当が置く。[{platform, kind, at, caption/text, ...}, ...])。
- OK を押すと:
  1. 仕上がり(音が元のままの動画)を Dropbox の sns_queue に写す(Mac の Dropbox フォルダに置くだけ。同期は Dropbox がする)
  2. 下書きの1件ずつに ok(鈴木さんのOKの記録)と media を付けて、予約・アップ係(GitHub の post-queue/items)に置く
  3. 「<名前>_OK.json」に記録を残す(2回押しても二重に置かない)
- GitHub の書き込み鍵は Mac のキーチェーン(名前「動画編集_github」)から読む。ファイルには書かない(アプリの決まり D5)。
- YouTube など予約・アップ係が出せないSNSの下書きは、OKの記録だけを残し、担当がそれを見て出す。
"""
import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

REPO = "hsuzukidrums/lesson"
BRANCH = "main"
KEYCHAIN = "動画編集_github"
QUEUE_PLATFORMS = {"instagram", "facebook", "threads", "x"}


def sns_dir():
    return os.environ.get("VE_SNS_QUEUE") or os.path.expanduser("~/Library/CloudStorage/Dropbox/sns_queue")


def _token():
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-w"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _gh(method, path, body=None, token=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "video-editor-app"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


def _stem(name):
    return os.path.splitext(name)[0]


def pending(out_root):
    d = os.path.join(out_root, "確認待ち")
    if not os.path.isdir(d):
        return []
    res = []
    for n in sorted(os.listdir(d)):
        if not n.lower().endswith((".mp4", ".mov")):
            continue
        st = _stem(n)
        info = {}
        try:
            info = json.load(open(os.path.join(d, st + "_点検.json")))
        except (OSError, ValueError):
            pass
        drafts = []
        try:
            drafts = json.load(open(os.path.join(d, st + "_投稿.json")))
        except (OSError, ValueError):
            pass
        ok = None
        try:
            ok = json.load(open(os.path.join(d, st + "_OK.json")))
        except (OSError, ValueError):
            pass
        res.append({"name": st, "video": os.path.join(d, n), "out": info.get("out"), "kind": info.get("kind"),
                    "duration": info.get("duration"), "drafts": drafts, "ok": ok,
                    "warn": [i for i in info.get("items", []) if not i.get("ok")]})
    return res


def approve(out_root, name, log=print):
    d = os.path.join(out_root, "確認待ち")
    rec_path = os.path.join(d, name + "_OK.json")
    if os.path.exists(rec_path):
        return json.load(open(rec_path)) | {"again": True}
    item = next((p for p in pending(out_root) if p["name"] == name), None)
    if not item:
        raise ValueError("確認待ちに見つかりません")
    when = time.strftime("%Y-%m-%d %H:%M")
    okmsg = f"鈴木さんOK {when} 動画編集アプリのOKボタン（{name}）"
    rec = {"name": name, "ok": okmsg, "placed": [], "skipped": [], "errors": []}
    queue = [x for x in item["drafts"] if x.get("platform") in QUEUE_PLATFORMS]
    media = None
    if queue:
        src = item["out"] or item["video"]
        if not os.path.exists(src):
            raise ValueError("仕上がりの動画が見つかりません")
        sd = sns_dir()
        if not os.path.isdir(sd):
            raise ValueError("Dropbox の sns_queue フォルダが見つかりません")
        base = re.sub(r"[^\w\-.]", "_", name)[:60] + os.path.splitext(src)[1]
        dst = os.path.join(sd, base)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
        media = "/sns_queue/" + base
        tok = _token()
        if not tok:
            raise ValueError("GitHub の書き込み鍵がまだありません（キーチェーンの「動画編集_github」）")
        for x in queue:
            x = dict(x)
            x.setdefault("media", media)
            x["ok"] = okmsg
            m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})", x.get("at", ""))
            if not m:
                rec["errors"].append(f"{x['platform']}: 予約の日時(at)が読めません")
                continue
            at = f"{m.group(1)}_{m.group(2)}{m.group(3)}"
            fn = f"{at}_{x['platform']}_{x.get('kind', '')}_{re.sub(r'[^0-9A-Za-z_]', '', name)[:24] or 'app'}.json"
            code, _ = _gh("GET", f"contents/post-queue/items/{fn}?ref={BRANCH}", token=tok)
            if code == 200:
                rec["skipped"].append(fn)
                continue
            body = {"message": f"動画編集アプリ: OK済みの予約 {fn}", "branch": BRANCH,
                    "content": base64.b64encode(json.dumps(x, ensure_ascii=False, indent=1).encode()).decode()}
            code, _ = _gh("PUT", f"contents/post-queue/items/{fn}", body, token=tok)
            (rec["placed"] if code in (200, 201) else rec["errors"]).append(fn if code in (200, 201) else f"{fn}: {code}")
            log(f"  予約 {fn} → {code}")
    rec["others"] = [x for x in item["drafts"] if x.get("platform") not in QUEUE_PLATFORMS]
    rec["media"] = media
    if not rec["errors"]:
        json.dump(rec, open(rec_path, "w"), ensure_ascii=False, indent=1)
    return rec
