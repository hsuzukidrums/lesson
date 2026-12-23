#!/usr/bin/env python3
"""YouTubeのアップと予約（試作。Macで動かす）。鈴木さんの動画と題名のOKが付いた1件を、1回だけ上げる。
仕事の置き場（JSON1件）：{"file": 動画, "title": 題名, "desc_file": 説明, "publish_at": "2027-01-04T12:00:00+09:00",
                        "ok_video": OKの記録, "ok_title": OKの記録}
二重に上げない仕組み：上げる前に台帳に印を付ける。送ったかもしれない失敗は、自動では二度と上げない。
使い方: python3 tools/youtube/ytqueue.py 仕事フォルダ 台帳.json 道具(yt_api.py)"""
import datetime as dt, hashlib, json, os, re, subprocess, sys


def digest(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)  # 壊れていたら止まる（台帳を空とみなして上げ直さない）


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def problem(job, now):
    """出せない理由。なければ None。"""
    for k in ("file", "title", "desc_file", "publish_at", "ok_video", "ok_title"):
        if not job.get(k):
            return f"{k} がない"
    if not os.path.isfile(job["file"]) or not os.path.isfile(job["desc_file"]):
        return "動画か説明のファイルがない"
    try:
        at = dt.datetime.fromisoformat(job["publish_at"])
        if at.tzinfo is None:
            return "publish_at に時差がない"
    except ValueError:
        return "publish_at が読めない"
    if at - now < dt.timedelta(minutes=30):
        return "予約の時刻まで30分ない（過ぎた日時で上げるとすぐ公開になる）"
    return None


def real_upload(tool, job):
    """(結果, 中身)。結果は ok / not_sent / unknown。"""
    try:
        r = subprocess.run([sys.executable, "-I", tool, "upload", job["file"], "--title", job["title"], "--desc-file", job["desc_file"],
                            "--publish-at", job["publish_at"]], capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return "unknown", "時間切れ"
    m = re.search(r"^uploaded: (\S+)", r.stdout, re.M)
    if r.returncode == 0 and m:
        return "ok", m.group(1)
    err = (r.stderr or r.stdout).strip()[-200:]
    # 送る前の失敗だと分かるものだけ not_sent
    if re.search(r"題名の点検|token refresh failed|init failed|No such file", err):
        return "not_sent", err
    return "unknown", err


def run(folder, ledger_path, upload, now=None):
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    out = []
    ledger = load(ledger_path, {})
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        try:
            job = load(os.path.join(folder, name), {})
        except (OSError, ValueError):
            out.append((name, "壊れている"))
            continue
        why = problem(job, now)
        sha = digest(job["file"]) if not why else None
        rec = ledger.get(name)
        if rec and rec.get("state") != "not_sent":
            out.append((name, {"posted": "済み", "uploading": "途中で止まった。Studioで確かめる", "unknown": "出たかもしれない。Studioで確かめる"}.get(rec["state"], rec["state"])))
            continue
        if why:
            out.append((name, why))
            continue
        twin = next((n for n, r in ledger.items() if n != name and r.get("state") != "not_sent"
                     and (r.get("sha1") == sha or (r.get("title"), r.get("publish_at")) == (job["title"], job["publish_at"]))), None)
        if twin:
            out.append((name, f"同じ動画か、同じ題名と日時が {twin} にある。上げない"))
            continue
        ledger[name] = {"state": "uploading", "sha1": sha, "title": job["title"], "publish_at": job["publish_at"], "at": now.isoformat(timespec="minutes")}
        save(ledger_path, ledger)  # 書けなければ例外で止まり、上げない
        state, info = upload(job)
        ledger[name].update({"ok": {"state": "posted", "id": info}, "not_sent": {"state": "not_sent", "error": info}}.get(state, {"state": "unknown", "error": info}))
        save(ledger_path, ledger)
        out.append((name, f"上げた {info}" if state == "ok" else f"{state}: {info}"))
        break  # 1回に1本
    return out


if __name__ == "__main__":
    folder, ledger_path, tool = sys.argv[1:4]
    for n, m in run(folder, ledger_path, lambda j: real_upload(tool, j)):
        print(n, m)
