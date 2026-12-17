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
import hashlib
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
# 出す先が受け付ける動画の形(予約・アップ係の決まり tools/post/rules.py: X は .mp4 だけ)
# インスタ・Threads は音が AAC でないと通らないおそれが高い(予約・アップ係 12/17)。PCM の .mov は置かない
ACCEPT = {"x": (".mp4",), "instagram": (".mp4",), "facebook": (".mp4", ".mov"), "threads": (".mp4",)}
# SNS 用の写しを「映像はそのまま・音だけ AAC 48kHz 320kbps の .mp4」にする。鈴木さんの OK が出るまでオフ(音の決まりに関わるため)
SNS_AAC_COPY = True   # 12/17 鈴木さん OK「ok」(インスタ・Threads・X 用の写しだけ)
AAC_PLATFORMS = {"instagram", "threads", "x"}
LATE_MIN = 5    # 予約の時刻まで5分を切った下書きは置かない(12/17 予約・アップ係が「動画がまだなら待つ」に直したので30分→5分)


def drafts_hash(drafts):
    """画面に出した下書きの指紋。OK の時にサーバーの今の下書きと比べる(見ていない文に OK を付けない)"""
    return hashlib.sha256(json.dumps(drafts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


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
                    "duration": info.get("duration"), "drafts": drafts, "hash": drafts_hash(drafts), "ok": ok,
                    "warn": [i for i in info.get("items", []) if not i.get("ok")]})
    return res


def approve(out_root, name, seen_hash, log=print):
    """鈴木さんが画面で OK を押したときだけ呼ぶ。Claude のスレッドは画面からも /api/approve からも絶対に押さない(アプリの決まり D3)。"""
    d = os.path.join(out_root, "確認待ち")
    rec_path = os.path.join(d, name + "_OK.json")
    if os.path.exists(rec_path):
        return json.load(open(rec_path)) | {"again": True}
    item = next((p for p in pending(out_root) if p["name"] == name), None)
    if not item:
        raise ValueError("確認待ちに見つかりません")
    if not seen_hash or seen_hash != item["hash"]:
        raise ValueError("下書きが変わりました。一覧を読み直して、文をもう一度確かめてください")
    when = time.strftime("%Y-%m-%d %H:%M")
    okmsg = f"鈴木さんOK {when} 動画編集アプリのOKボタン（{name}）"
    rec = {"name": name, "ok": okmsg, "placed": [], "skipped": [], "errors": []}
    queue = [x for x in item["drafts"] if x.get("platform") in QUEUE_PLATFORMS]
    rec["late"] = []
    now = time.time()
    keep = []
    for x in queue:
        try:
            t = time.mktime(time.strptime(re.sub(r"[T ]", " ", x.get("at", ""))[:16], "%Y-%m-%d %H:%M"))
        except ValueError:
            t = None
        if t is not None and t - now < LATE_MIN * 60:
            rec["late"].append(f"{x.get('at')} {x['platform']}: 予約の時刻まで{LATE_MIN}分を切っているので置きませんでした")
        else:
            keep.append(x)
    queue = keep
    media = None
    if queue:
        src = item["out"]
        # 投稿には仕上がり(音が元のまま)だけを使う。確認用 mp4 を代わりにしない(決まり C4/D1)
        if not src or not os.path.exists(src) or src.endswith("_確認用.mp4"):
            raise ValueError("仕上がりの動画(投稿用)が見つかりません。確認用の動画は投稿に使えないので止めました")
        sd = sns_dir()
        if not os.path.isdir(sd):
            raise ValueError("Dropbox の sns_queue フォルダが見つかりません")
        # インスタ・Threads・X には、音だけ AAC にした .mp4 の写しを使う(12/17 鈴木さん OK)。Facebook は仕上がりのまま
        files = {}
        def put(path):
            if path in files:
                return files[path]
            base = re.sub(r"[^\w\-.]", "_", os.path.splitext(os.path.basename(path))[0])[:60] + os.path.splitext(path)[1]
            dst = os.path.join(sd, base)
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(path):
                tmp = dst + ".part"
                shutil.copy2(path, tmp)            # 一時の名前で書いてから名前を変える(半端なファイルを「もうある」と見なさない)
                os.replace(tmp, dst)
            files[path] = "/sns_queue/" + base
            return files[path]
        ok_q = []
        for x in queue:
            use = src
            if x["platform"] in AAC_PLATFORMS and SNS_AAC_COPY and src.lower().endswith(".mov"):
                use = _aac_copy(src, log)
            ext = os.path.splitext(use)[1].lower()
            if ext not in ACCEPT.get(x["platform"], ()):
                rec["late"].append(f"{x['platform']}: {ext} の動画は受け付けないので置きませんでした(担当に知らせてください)")
                continue
            x = dict(x)
            x["media"] = put(use)
            ok_q.append(x)
        queue = ok_q
        media = sorted(set(files.values()))
        tok = _token()
        if not tok:
            raise ValueError("GitHub の書き込み鍵がまだありません（キーチェーンの「動画編集_github」）")
        for x in queue:
            x = dict(x)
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
    if rec["late"]:
        rec["redo"] = "置かなかった下書きがあります。担当が日時や形を直して出し直します"
    rec["media"] = media
    if not rec["errors"]:
        json.dump(rec, open(rec_path, "w"), ensure_ascii=False, indent=1)
    return rec


def _aac_copy(src, log=print):
    """SNS 用の写し: 映像はコピー、音だけ AAC 48kHz 320kbps の .mp4(音量・音色は変えない)。数秒で終わるので順番待ちは通さない。"""
    from .common import FFMPEG
    dst = os.path.splitext(src)[0] + "_SNS用.mp4"
    if not os.path.exists(dst):
        tmp = dst[:-4] + ".part.mp4"
        r = subprocess.run([FFMPEG, "-y", "-v", "error", "-i", src, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
                            "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", tmp],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise ValueError("SNS用の写しを作れませんでした: " + r.stderr[-200:])
        os.replace(tmp, dst)
        log(f"  SNS用の写し {os.path.basename(dst)}")
    return dst
