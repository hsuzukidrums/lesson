#!/usr/bin/env python3
"""Mac の整理係（AIを使わない。Mac の中で毎日自動で動く。Claudeとの接続が切れていても動く）。
鈴木さんのルール（2026/12/15）: いらないものは常に消して Mac の容量を保つ。消せない・迷うものはデスクトップの「ゴミ箱へ」フォルダに入れる。
全スレッド共通のルール: 大元の録画・録音、切り抜き終わったライブ録画は絶対に消さない（ゴミ箱へも入れない）。

見る場所: ~/Desktop/クロード と ~/Downloads（この2つの外は触らない）
1) 消す（Claudeが作った作業の残り。中身を見なくても不要とわかるもの）
   - ダウンロードの途中で止まったファイル（.crdownload .part .download）で1日以上前
   - __pycache__、.pyc、*.bak*、*.tmp、名前に _tmp / tmp_ を含むもの で7日以上前
   - 名前に「確認用」「見本」「preview」「sample」「試し」を含む書き出しで14日以上前
   - 中身が空のフォルダ
2) 「ゴミ箱へ」に移す（迷うもの。鈴木さんが見て消す）
   - ダウンロードフォルダの直下で、60日以上変更されていないもの（ファイルもフォルダの中身も）
3) 絶対に触らない
   - 録音・録画の大元らしいもの（.wav .aif .aiff .braw .mts .m2ts .r3d、カメラの名前 IMG_ MVI_ DSC C0 GH0 GX0 DJI_ ZOOM など）
   - 名前に「素材」「元」「録画」「録音」「ライブ」「live」「raw」「original」を含むフォルダの中
   - 他のスレッドが作業中のもの（48時間以内に変更されたもの）
使い方: python3 mac_tidy.py [--dry-run] [--home /Users/xxx]
結果: ~/Desktop/クロード/整理ログ/YYYY-MM.md に追記
"""
import datetime as dt, os, re, shutil, sys, time

DAY = 86400
PROTECT_EXT = {".wav", ".aif", ".aiff", ".braw", ".mts", ".m2ts", ".r3d", ".band", ".logicx", ".fcpbundle", ".dspreset"}
PROTECT_NAME = re.compile(r"^(IMG_|MVI_|DSC|C0\d|GH0|GX0|GOPR|DJI_|ZOOM|ZM\d|TASCAM|Rec_|REC)", re.I)
PROTECT_DIR = re.compile(r"(素材|元|録画|録音|ライブ|live|raw|original|BUFFALO|YouTube元動画)", re.I)
PARTIAL = re.compile(r"\.(crdownload|part|download)$", re.I)
JUNK = re.compile(r"(\.pyc$|\.bak\d*$|\.bak_|\.tmp$|(^|[_.-])tmp([_.-]|$)|^tmp_)", re.I)
REVIEW = re.compile(r"(確認用|見本|preview|sample|試し)", re.I)
BUSY_HOURS = 48


def human(n):
    return f"{n/1e9:.2f}GB" if n >= 1e9 else f"{n/1e6:.1f}MB"


def size_of(p):
    if os.path.isfile(p) or os.path.islink(p):
        return os.lstat(p).st_size
    t = 0
    for d, _, fs in os.walk(p):
        for f in fs:
            try:
                t += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return t


def newest_mtime(p):
    """フォルダなら中で一番新しい変更時刻（作業中かどうかを見る）。"""
    m = os.lstat(p).st_mtime
    if os.path.isdir(p) and not os.path.islink(p):
        for d, ds, fs in os.walk(p):
            for x in ds + fs:
                try:
                    m = max(m, os.lstat(os.path.join(d, x)).st_mtime)
                except OSError:
                    pass
    return m


def protected(path, base):
    rel = os.path.relpath(path, base)
    parts = rel.split(os.sep)
    if any(PROTECT_DIR.search(x) for x in parts[:-1]):
        return True
    name = parts[-1]
    if os.path.splitext(name)[1].lower() in PROTECT_EXT or PROTECT_NAME.search(name):
        return True
    # フォルダ自体の名前が素材系なら、そのフォルダは触らない
    return bool(PROTECT_DIR.search(name)) and os.path.isdir(path)


def contains_protected(path, base):
    if not os.path.isdir(path):
        return protected(path, base)
    for d, ds, fs in os.walk(path):
        for x in ds + fs:
            if protected(os.path.join(d, x), base):
                return True
    return False


def plan(home, now):
    claude = os.path.join(home, "Desktop", "クロード")
    downloads = os.path.join(home, "Downloads")
    trashbox = os.path.join(home, "Desktop", "ゴミ箱へ")
    delete, move = [], []
    for base in (claude, downloads):
        if not os.path.isdir(base):
            continue
        for d, ds, fs in os.walk(base, topdown=True):
            # 守るフォルダ・ログには入らない
            ds[:] = [x for x in ds if not PROTECT_DIR.search(x) and x != "整理ログ" and not x.startswith(".")]
            for name in list(ds) + fs:
                p = os.path.join(d, name)
                if os.path.islink(p):
                    continue  # 古いパス用のリンクは残す
                try:
                    age = (now - newest_mtime(p)) / DAY
                except OSError:
                    continue
                if age * 24 < BUSY_HOURS or contains_protected(p, base):
                    continue
                why = None
                if name == "__pycache__":
                    why = "Pythonの一時ファイル" if age >= 7 else None
                elif PARTIAL.search(name) and age >= 1:
                    why = "途中で止まったダウンロード"
                elif JUNK.search(name) and age >= 7:
                    why = "作業の一時ファイル・古い控え"
                elif REVIEW.search(name) and age >= 14:
                    why = "確認用・見本の書き出し"
                if why:
                    delete.append((p, why))
                    if name in ds:
                        ds.remove(name)  # 中までは見ない
        # 空のフォルダ（下から）
        for d, ds, fs in os.walk(base, topdown=False):
            if d == base or PROTECT_DIR.search(os.path.relpath(d, base)) or os.path.islink(d):
                continue
            try:
                if not os.listdir(d) and (now - os.lstat(d).st_mtime) / DAY >= 2:
                    delete.append((d, "空のフォルダ"))
            except OSError:
                pass
    # ダウンロード直下の古いもの → ゴミ箱へ
    if os.path.isdir(downloads):
        planned = {p for p, _ in delete}
        for name in os.listdir(downloads):
            p = os.path.join(downloads, name)
            if name.startswith(".") or os.path.islink(p) or p in planned:
                continue
            try:
                age = (now - newest_mtime(p)) / DAY
            except OSError:
                continue
            if age >= 60 and not contains_protected(p, downloads):
                move.append((p, f"ダウンロードに{int(age)}日置きっぱなし"))
    return delete, move, trashbox


def remove(p):
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.remove(p)


def main():
    dry = "--dry-run" in sys.argv
    home = os.path.expanduser("~")
    if "--home" in sys.argv:
        home = sys.argv[sys.argv.index("--home") + 1]
    now = time.time()
    delete, move, trashbox = plan(home, now)
    lines, freed, moved, failed = [], 0, 0, []
    for p, why in delete:
        n = size_of(p)
        try:
            if not dry:
                remove(p)
            freed += n
            lines.append(f"- 消去 {p.replace(home, '~')}（{human(n)}、{why}）")
        except OSError as e:
            failed.append((p, why, e))
    for p, why in move + [(p, f"{w}（消せなかったので）") for p, w, _ in failed]:
        n = size_of(p) if os.path.exists(p) else 0
        dest = os.path.join(trashbox, os.path.basename(p))
        try:
            if not dry:
                os.makedirs(trashbox, exist_ok=True)
                if os.path.exists(dest):
                    dest += dt.datetime.now().strftime("_%Y%m%d%H%M")
                shutil.move(p, dest)
            moved += n
            lines.append(f"- ゴミ箱へ {p.replace(home, '~')}（{human(n)}、{why}）")
        except OSError as e:
            lines.append(f"- 動かせず {p.replace(home, '~')}（{e}）")
    du = shutil.disk_usage(home)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    head = (f"## {stamp}{' （試し）' if dry else ''} 消して空けた {human(freed)} / 「ゴミ箱へ」に移した {human(moved)} / "
            f"Macの空き {human(du.free)}")
    print(head)
    print("\n".join(lines) or "片付けるものはありませんでした")
    if not dry:
        logdir = os.path.join(home, "Desktop", "クロード", "整理ログ")
        os.makedirs(logdir, exist_ok=True)
        with open(os.path.join(logdir, dt.datetime.now().strftime("%Y-%m") + ".md"), "a", encoding="utf-8") as f:
            f.write(head + "\n" + ("\n".join(lines) + "\n" if lines else "") + "\n")


if __name__ == "__main__":
    main()
