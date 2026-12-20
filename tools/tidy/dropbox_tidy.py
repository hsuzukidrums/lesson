#!/usr/bin/env python3
"""Dropbox の整理係（AIを使わない。GitHub Actions が毎日動かす）。
Dropbox を無料枠のまま使い続けるためのルール（鈴木さん 2026/12/15）に沿って、投稿用の写しの置き場だけを片付ける。

消してよい場所: /sns_queue/ と /post-queue/ の中だけ（投稿のために作った写しの置き場。大元の録画・ライブ素材は置かない）。
消すもの:
  - 確認用_* フォルダ（鈴木さんに見せるための写し）で、7日以上たったもの
  - それ以外のファイルは消さない。30日以上使われていないものは記録に一覧で出すだけ（大元の録画などに触れないため）
消さないもの:
  - 予約・アップ係（post-queue/items）でまだ使う予定のファイル
  - 上の2つの置き場の外のものすべて（共有フォルダ・大元の素材など）
消したものは Dropbox の「削除済みファイル」に30日残る（容量には数えない）。
使い方: python3 tools/tidy/dropbox_tidy.py [--dry-run]
"""
import datetime as dt, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
import media  # noqa: E402

ROOTS = ["/sns_queue", "/post-queue"]
CHECK_DAYS = 7      # 確認用_* フォルダ
FILE_DAYS = 30      # それ以外
STILL_DAYS = 14     # 静止画（確認用・写し）。予約に使う予定のものは消さない
LOG = os.path.join(ROOT, "tidy-log", "dropbox.md")


def list_all(path):
    try:
        r = media._rpc("files/list_folder", {"path": path, "recursive": True, "limit": 2000})
    except media.urllib.error.HTTPError as e:
        if e.code == 409:  # フォルダがない
            return []
        raise
    out = []
    out += r["entries"]
    while r.get("has_more"):
        r = media._rpc("files/list_folder/continue", {"cursor": r["cursor"]})
        out += r["entries"]
    return out


def pending_media():
    s = set()
    for p in glob.glob(os.path.join(ROOT, "post-queue", "items", "*.json")):
        with open(p, encoding="utf-8") as f:
            m = json.load(f).get("media")
        if m:
            s.add(m.lower())
    return s


def age_days(entry, now):
    t = entry.get("server_modified") or entry.get("client_modified")
    return (now - dt.datetime.fromisoformat(t.replace("Z", "+00:00"))).days if t else 0


def main():
    dry = "--dry-run" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    keep = pending_media()
    targets, freed, old_files = [], 0, []
    for root in ROOTS:
        entries = list_all(root)
        # 確認用_* フォルダ：フォルダごと（中の一番新しいファイルが7日以上前なら）
        folders = [e for e in entries if e[".tag"] == "folder" and os.path.basename(e["path_lower"]).startswith("確認用")]
        done_dirs = []
        for f in folders:
            inside = [e for e in entries if e[".tag"] == "file" and e["path_lower"].startswith(f["path_lower"] + "/")]
            if any(e["path_lower"] in keep for e in inside):
                continue
            newest = min((age_days(e, now) for e in inside), default=99)
            if newest >= CHECK_DAYS:
                targets.append((f["path_display"], sum(e.get("size", 0) for e in inside), "確認用の写し"))
                done_dirs.append(f["path_lower"] + "/")
        for e in entries:
            if e[".tag"] != "file" or any(e["path_lower"].startswith(d) for d in done_dirs):
                continue
            if e["path_lower"] in keep:
                continue
            if e["path_lower"].endswith((".jpg", ".jpeg", ".png")) and age_days(e, now) >= STILL_DAYS:
                targets.append((e["path_display"], e.get("size", 0), "使い終わった静止画の写し"))
                continue
            if age_days(e, now) >= FILE_DAYS:
                # 消さない：大元の録画や、まだ使うかもしれない物の可能性がある。一覧に出して人が決める
                old_files.append((e["path_display"], e.get("size", 0), age_days(e, now)))

    lines = []
    for path, size, why in targets:
        if not path.lower().startswith(tuple(r.lower() + "/" for r in ROOTS)):
            continue  # 念のため：置き場の外は絶対に消さない
        if not dry:
            media._rpc("files/delete_v2", {"path": path})
        freed += size
        lines.append(f"- {'(試し)' if dry else '消去'} {path}（{size/1e6:.1f}MB、{why}）")

    space = None
    try:
        req = media.urllib.request.Request("https://api.dropboxapi.com/2/users/get_space_usage", b"null",
                                           {"Authorization": "Bearer " + media._token(), "Content-Type": "application/json"})
        with media.urllib.request.urlopen(req, timeout=60) as r:
            space = json.load(r)
    except Exception as e:
        print("容量を読めませんでした:", e)
    used = space.get("used", 0) if space else 0
    alloc = (space or {}).get("allocation", {}).get("allocated", 0)
    pct = f"{used / alloc * 100:.0f}%" if alloc else "?"
    head = (f"## {dt.datetime.now(dt.timezone(dt.timedelta(hours=9))):%Y-%m-%d %H:%M} "
            f"空けた {freed/1e6:.1f}MB / 使用 {used/1e9:.2f}GB / {alloc/1e9:.1f}GB（{pct}）")
    if alloc and used / alloc > 0.8:
        head += " ⚠ 8割を超えています"
    if old_files:
        lines.append(f"- 30日以上使われていないファイル {len(old_files)}件（消していません。いらなければ鈴木さんの確認後に消す）")
        lines += [f"  - {p}（{sz/1e6:.1f}MB、{d}日）" for p, sz, d in old_files[:30]]
    print(head)
    print("\n".join(lines) or "消すものはありませんでした")
    if not dry:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(head + "\n" + ("\n".join(lines) + "\n" if lines else "") + "\n")


if __name__ == "__main__":
    main()
