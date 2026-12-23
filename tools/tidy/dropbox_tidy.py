#!/usr/bin/env python3
"""Dropbox の整理係（AIを使わない。GitHub Actions が毎日動かす）。
Dropbox を無料枠のまま使い続けるためのルール（鈴木さん 2026/12/15）に沿って、投稿用の写しの置き場だけを片付ける。

鈴木さんのルール（2026/12/21）: Dropbox でなくてよいファイルは置かない。いつも空きがあるようにする。
消してよい場所: /sns_queue/ と /post-queue/ と /確認用/ の中だけ（投稿・確認のために作った写しの置き場。大元の録画・ライブ素材は置かない）。
消すもの:
  - 確認用* フォルダ（鈴木さんに見せるための写し）の中のファイル。1本ずつ見る。
      名前やフォルダに日付（1224 など）があるもの: その日を3日過ぎたら
      日付がないもの: 置いてから14日たったら
      使用が7割を超えたときは早める（1日・7日）。古いものから、6割を下回るまで
  - それ以外のファイルは消さない。30日以上使われていないものは記録に一覧で出すだけ（大元の録画などに触れないため）
消さないもの:
  - 予約・アップ係（post-queue/items）でまだ使う予定のファイル
  - OK待ち（「10_確認_…」のフォルダ）。OK済み で日付がないもの。「ストック」のフォルダ。「_残す.txt」を置いたフォルダ（一覧に出すだけ）
  - 上の2つの置き場の外のものすべて（共有フォルダ・大元の素材など）
消したものは Dropbox の「削除済みファイル」に30日残る（容量には数えない）。
使い方: python3 tools/tidy/dropbox_tidy.py [--dry-run]
"""
import datetime as dt, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
import media  # noqa: E402

ROOTS = ["/sns_queue", "/post-queue", "/確認用"]
AFTER_DATE, UNDATED = 3, 14      # 確認用: 日付を過ぎてからの日数 / 日付がないものは置いてからの日数
AFTER_DATE_FULL, UNDATED_FULL = 1, 7   # 使用が HIGH を超えたとき
HIGH, LOW = 0.70, 0.60           # これを超えたら早めに片付け、LOW を下回るまで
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


def planned_media():
    """まだ使う予定のファイル：FB・Threadsの予定表（Dropbox）と、ストーリーの予定（story_plan.json）が使うもの。"""
    s = set()
    try:
        plan = media.read_json("/post-bot/fb_plan.json") or []
        for e in plan:
            yt = e.get("yt")
            if not yt:
                continue
            for ext in ("mp4", "mov"):
                s.add(f"/sns_queue/fb/{yt}.{ext}".lower())
            s.add(f"/sns_queue/threads_{yt}.jpg".lower())
            if e.get("src"):
                s.add(e["src"].lower())
    except Exception as x:  # noqa: BLE001  読めないときは安全側：画像も消さない
        print("予定表を読めなかったので、静止画も今日は消さない:", type(x).__name__)
        s.add("*")
    try:
        with open(os.path.join(ROOT, "tools", "post", "story_plan.json"), encoding="utf-8") as f:
            for v in json.load(f).values():
                if v.get("media"):
                    s.add(v["media"].lower())
    except (OSError, ValueError):
        pass
    return s


def age_days(entry, now):
    t = entry.get("server_modified") or entry.get("client_modified")
    return (now - dt.datetime.fromisoformat(t.replace("Z", "+00:00"))).days if t else 0


def check_part(path):
    """確認用* フォルダの中のファイルなら、そのフォルダより下の部分（['10_確認_1220-1226', '名前.mp4']）。違えば None。"""
    parts = path.strip("/").split("/")
    for i, x in enumerate(parts[:-1]):
        if x.startswith("確認用"):
            return parts[i + 1:]
    return None


def last_date(parts, today):
    """名前の中の月日（1224 など）のうち一番あとの日。なければ None。年は今日にいちばん近いものとする。"""
    ds = []
    for x in parts:
        full = re.findall(r"(\d{4})-(\d{2})-(\d{2})", x)
        for y, m, d in full:  # 「2026-12-22_1212」は 12/22（後ろの 1212 は時刻なので日付に使わない）
            try:
                ds.append(dt.date(int(y), int(m), int(d)))
            except ValueError:
                pass
        x = re.sub(r"\d{4}-\d{2}-\d{2}(_\d{4})?", " ", x)
        for m, d in re.findall(r"(?<![\d-])(\d{2})(\d{2})(?!\d)", x) + re.findall(r"\d{4}-(\d{2})(\d{2})(?!\d)", x) + re.findall(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", x):
            c = []
            for y in (today.year - 1, today.year, today.year + 1):
                try:
                    c.append(dt.date(y, int(m), int(d)))
                except ValueError:
                    pass
            if c:
                ds.append(min(c, key=lambda q: abs((q - today).days)))
    return max(ds) if ds else None


def judge(parts, age, today, full):
    """確認用のファイル1本を消してよいか。戻り値 (消す, 理由)"""
    after, undated = (AFTER_DATE_FULL, UNDATED_FULL) if full else (AFTER_DATE, UNDATED)
    folders = parts[:-1]
    if any("ストック" in x for x in folders):
        return False, "ストック"
    if any(re.match(r"\d+_確認", x) for x in folders):   # OK待ちは消さない（12/21 鈴木さん）
        return False, "OK待ち"
    d = last_date(parts, today)
    if d:
        return (today - d).days > after and age > after, f"{d:%m/%d} を過ぎた確認用の写し"
    if any(x.startswith("OK済み") for x in folders):
        return False, "投稿待ちかもしれない（日付なし）"
    return age >= undated, "確認用の写し"


def usage():
    try:
        req = media.urllib.request.Request("https://api.dropboxapi.com/2/users/get_space_usage", b"null",
                                           {"Authorization": "Bearer " + media._token(), "Content-Type": "application/json"})
        with media.urllib.request.urlopen(req, timeout=60) as r:
            sp = json.load(r)
        return sp.get("used", 0), sp.get("allocation", {}).get("allocated", 0)
    except Exception as e:  # noqa: BLE001
        print("容量を読めませんでした:", e)
        return 0, 0


def main():
    dry = "--dry-run" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(dt.timezone(dt.timedelta(hours=9))).date()
    keep = pending_media() | planned_media()
    if "*" in keep:
        keep = keep  # 予定表が読めなかった：下で静止画の消去をやめる
    used0, alloc = usage()
    targets, early, freed, old_files = [], [], 0, []
    for root in ROOTS:
        entries = list_all(root)
        guarded = tuple(os.path.dirname(e["path_lower"]) + "/" for e in entries
                        if e[".tag"] == "file" and os.path.basename(e["path_lower"]) == "_残す.txt")
        checks = set()
        for e in entries:
            if e[".tag"] != "file":
                continue
            parts = check_part(e["path_display"])
            if parts is None:
                continue
            checks.add(e["path_lower"])
            if e["path_lower"] in keep or e["path_lower"].startswith(guarded or ("\0",)):
                continue
            age = age_days(e, now)
            ok, why = judge(parts, age, today, False)
            if ok:
                targets.append((e["path_display"], e.get("size", 0), why))
            elif judge(parts, age, today, True)[0]:
                early.append((age, e["path_display"], e.get("size", 0), "空きを作るため早めに片付けた確認用の写し"))
            elif age >= FILE_DAYS:
                old_files.append((e["path_display"], e.get("size", 0), age))
        for e in entries:
            if e[".tag"] != "file" or e["path_lower"] in checks:
                continue
            if e["path_lower"] in keep:
                continue
            if "*" not in keep and e["path_lower"].endswith((".jpg", ".jpeg", ".png")) and age_days(e, now) >= STILL_DAYS:
                targets.append((e["path_display"], e.get("size", 0), "使い終わった静止画の写し"))
                continue
            if age_days(e, now) >= FILE_DAYS:
                # 消さない：大元の録画や、まだ使うかもしれない物の可能性がある。一覧に出して人が決める
                old_files.append((e["path_display"], e.get("size", 0), age_days(e, now)))

    # 使用が7割を超えていたら、古いものから6割を下回るまで早めに片付ける
    left = used0 - sum(t[1] for t in targets)
    if alloc and left / alloc > HIGH:
        for age, path, size, why in sorted(early, reverse=True):
            if left / alloc <= LOW:
                break
            targets.append((path, size, why))
            left -= size

    lines, failed = [], 0
    for path, size, why in targets:
        if not path.lower().startswith(tuple(r.lower() + "/" for r in ROOTS)):
            continue  # 念のため：置き場の外は絶対に消さない
        if not dry:
            try:
                media._rpc("files/delete_v2", {"path": path})
            except Exception as x:  # noqa: BLE001  1件だめでも残りは片付けて、記録は必ず書く
                failed += 1
                lines.append(f"- 消せなかった {path}（{type(x).__name__}）")
                continue
        freed += size
        lines.append(f"- {'(試し)' if dry else '消去'} {path}（{size/1e6:.1f}MB、{why}）")

    used, alloc = (used0, alloc) if dry else usage()
    pct = f"{used / alloc * 100:.0f}%" if alloc else "?"
    head = (f"## {dt.datetime.now(dt.timezone(dt.timedelta(hours=9))):%Y-%m-%d %H:%M} "
            f"空けた {freed/1e6:.1f}MB / 使用 {used/1e9:.2f}GB / {alloc/1e9:.1f}GB（{pct}）")
    if alloc and used / alloc > HIGH:
        head += " ⚠ 7割を超えています"
    if old_files:
        lines.append(f"- 30日以上使われていないファイル {len(old_files)}件（消していません。いらなければ鈴木さんの確認後に消す）")
        lines += [f"  - {p}（{sz/1e6:.1f}MB、{d}日）" for p, sz, d in old_files[:30]]
    print(head)
    print("\n".join(lines) or "消すものはありませんでした")
    if not dry:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(head + "\n" + ("\n".join(lines) + "\n" if lines else "") + "\n")
    if failed:
        sys.exit(f"⚠ {failed}件を消せませんでした")


if __name__ == "__main__":
    main()
