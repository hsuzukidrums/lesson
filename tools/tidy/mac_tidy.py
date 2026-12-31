#!/usr/bin/env python3
"""Mac の整理係（AIを使わない。Mac の中で毎日自動で動く。Claudeとの接続が切れていても動く）。
鈴木さんのルール（2026/12/15）: いらないものは常に消して Mac の容量を保つ。消せない・迷うものはデスクトップの「ゴミ箱へ」フォルダに入れる。
全スレッド共通のルール: 大元の録画・録音、切り抜き終わったライブ録画は絶対に消さない（ゴミ箱へも入れない）。

見る場所: ~/Desktop/クロード と ~/Downloads（この2つの外は触らない）
1) 消す（Claudeが作った作業の残り。中身を見なくても不要とわかるもの）
   - ダウンロードの途中で止まったファイル（.crdownload .part .download）で1日以上前
   - __pycache__、.pyc、*.bak*、*.tmp、名前に _tmp / tmp_ を含むもの で7日以上前
   - 名前に「確認用」「見本」「preview」「sample」「試し」を含む書き出しで14日以上前
   - ダウンロード直下の確認用の静止画（i7t_ や _hd _strip _thumb _f860 などの型の画像）で2日以上前
   - 中身が空のフォルダ
2) 「ゴミ箱へ」に移す（迷うもの。鈴木さんが見て消す）
   - ダウンロードフォルダの直下で、60日以上変更されていないもの（ファイルもフォルダの中身も）。画像・.fcpxml は7日以上
3) 絶対に触らない
   - 録音・録画の大元らしいもの（.wav .aif .aiff .braw .mts .m2ts .r3d、カメラの名前 IMG_ MVI_ DSC C0 GH0 GX0 DJI_ ZOOM など）
   - 名前に「素材」「元」「録画」「録音」「ライブ」「live」「raw」「original」を含むフォルダの中
   - 他のスレッドが作業中のもの（48時間以内に変更されたもの）
使い方: python3 mac_tidy.py [--dry-run] [--home /Users/xxx]
結果: ~/Desktop/クロード/整理ログ/YYYY-MM.md に追記
"""
import datetime as dt, os, re, shutil, subprocess, sys, time

DAY = 86400
PROTECT_EXT = {".wav", ".aif", ".aiff", ".braw", ".mts", ".m2ts", ".r3d", ".band", ".logicx", ".fcpbundle", ".dspreset"}
PROTECT_NAME = re.compile(r"^(IMG_|MVI_|DSC|C0\d|GH0|GX0|GOPR|DJI_|ZOOM|ZM\d|TASCAM|Rec_|REC)", re.I)
PROTECT_DIR = re.compile(r"(素材|元|録画|録音|ライブ|live|raw|original|BUFFALO|YouTube元動画)", re.I)
PARTIAL = re.compile(r"\.(crdownload|part|download)$", re.I)
JUNK = re.compile(r"(\.pyc$|\.bak\d*$|\.bak_|\.tmp$|(^|[_.-])tmp([_.-]|$)|^tmp_)", re.I)
REVIEW = re.compile(r"(確認用|見本|preview|sample|試し)", re.I)
# 確認用の静止画（動画から抜いたコマ・比べ画像・サムネの試し）。名前の型で見つける（2026/12/20 鈴木さんの依頼）
WORKSTILL = re.compile(r"(^(i\d+t_|frame[_-]?\d|still|contact|strip|orig_|cmp_|compare|shot_)|"
                       r"[_-](hd|strip|orig_thumb|f\d{1,4}|frame\d*|still|contact|compare|check)\.(png|jpe?g)$)", re.I)
BUSY_HOURS = 48
# 音声・動画（大元やYouTubeの元動画の可能性がある）。ダウンロードでは一切触らない。消すのは「クロード」の中の確認用だけ
MEDIA_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mxf", ".m4a", ".mp3", ".aac", ".flac", ".ogg", ".opus"}
# 道具（Pythonの環境・git・モデル置き場）。中の空フォルダも消さない、まるごと消さない
TOOL_DIR = {"venv", ".venv", "env", "site-packages", "node_modules", "hf", "huggingface", "pythons", "bin", "lib", "include"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".tif", ".tiff"}
CACHE_DIR = re.compile(r"cache", re.I)
TOOL_MARK = {".git", "pyvenv.cfg", "requirements.txt", "package.json", "setup.py", "pyproject.toml"}


def from_web(p):
    """ブラウザ等でネットから落としたファイルか（落とし元の印がある）。印があれば消さない。"""
    marks = ("kMDItemWhereFroms", "com.apple.quarantine")
    try:
        if hasattr(os, "listxattr"):
            return any(m in x for x in os.listxattr(p, follow_symlinks=False) for m in marks)
    except OSError:
        return True  # 読めなければ安全側（消さない）
    try:
        import subprocess
        out = subprocess.run(["xattr", p], capture_output=True, text=True, timeout=10).stdout
        return any(m in out for m in marks)
    except Exception:  # noqa: BLE001
        return True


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


def is_media(name):
    return os.path.splitext(name)[1].lower() in MEDIA_EXT


def toolish(path):
    """道具・作業場のフォルダか（git・Python環境・プログラムを含む）。"""
    if not os.path.isdir(path):
        return False
    for d, ds, fs in os.walk(path):
        names = set(ds) | set(fs)
        if names & TOOL_MARK or names & TOOL_DIR or any(f.endswith((".py", ".sh")) for f in fs):
            return True
    return False


def tool_root(path):
    """このフォルダの直下に git・Python環境・プログラム置き場の目印があるか。"""
    try:
        names = set(os.listdir(path))
    except OSError:
        return True
    return bool(names & TOOL_MARK or names & TOOL_DIR)


def in_tool_tree(path, base):
    """base から path までの途中に、隠しフォルダ・道具フォルダ・git/venv の目印があるか。"""
    rel = os.path.relpath(path, base).split(os.sep)
    cur = base
    for part in rel:
        if part.startswith(".") or part in TOOL_DIR or CACHE_DIR.search(part):
            return True
        cur = os.path.join(cur, part)
        try:
            if set(os.listdir(cur)) & TOOL_MARK:
                return True
        except OSError:
            return True
    return False


def contains_media(path):
    if not os.path.isdir(path):
        return is_media(path)
    return any(is_media(f) for _, _, fs in os.walk(path) for f in fs)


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
        try:
            os.listdir(base)
        except OSError as e:
            print(f"⚠ {base} を開けません（{e}）。システム設定 > プライバシーとセキュリティ > ファイルとフォルダ で「整理係」を許可してください")
            continue
        for d, ds, fs in os.walk(base, topdown=True):
            # 守るフォルダ・ログには入らない
            # 道具（git・Python環境・キャッシュ・プログラムの置き場）の中にも入らない
            ds[:] = [x for x in ds if not PROTECT_DIR.search(x) and x != "整理ログ" and not x.startswith(".")
                     and x not in TOOL_DIR and not CACHE_DIR.search(x) and not tool_root(os.path.join(d, x))]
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
                if base == downloads and contains_media(p):
                    continue  # ダウンロードの音声・動画は元動画の可能性があるので触らない
                if name != "__pycache__" and toolish(p):
                    continue  # 道具・作業場はまるごと消さない
                why = None
                if name == "__pycache__":
                    why = "Pythonの一時ファイル" if age >= 7 else None
                elif PARTIAL.search(name) and age >= 1:
                    why = "途中で止まったダウンロード"
                elif JUNK.search(name) and age >= 7:
                    why = "作業の一時ファイル・古い控え"
                elif (base == downloads and d == downloads and WORKSTILL.search(name)
                      and os.path.splitext(name)[1].lower() in IMAGE_EXT and age >= 2):
                    if from_web(p):  # ネットから落としたものかもしれない：消さずにゴミ箱へ
                        move.append((p, "確認用の静止画に似た名前だが、ネットから落とした印がある"))
                        continue
                    why = "確認用の静止画（動画から抜いたコマ・比べ画像）"
                elif REVIEW.search(name) and age >= 14 and (
                        os.path.splitext(name)[1].lower() in MEDIA_EXT | IMAGE_EXT or name in ds):
                    why = "確認用・見本の書き出し"
                if why:
                    delete.append((p, why))
                    if name in ds:
                        ds.remove(name)  # 中までは見ない
        # 空のフォルダ（下から）
        for d, ds, fs in os.walk(base, topdown=False):
            if d == base or PROTECT_DIR.search(os.path.relpath(d, base)) or os.path.islink(d) or in_tool_tree(d, base):
                continue
            try:
                if not os.listdir(d) and (now - os.lstat(d).st_mtime) / DAY >= 2:
                    delete.append((d, "空のフォルダ"))
            except OSError:
                pass
    # ダウンロード直下の古いもの → ゴミ箱へ
    try:
        top = os.listdir(downloads) if os.path.isdir(downloads) else []
    except OSError as e:
        print(f"⚠ ダウンロードフォルダを開けません（{e}）。システム設定 > プライバシーとセキュリティ > ファイルとフォルダ で「整理係」を許可してください")
        top = []
    if top:
        planned = {p for p, _ in delete} | {p for p, _ in move}
        for name in top:
            p = os.path.join(downloads, name)
            if name.startswith(".") or os.path.islink(p) or p in planned:
                continue
            try:
                age = (now - newest_mtime(p)) / DAY
            except OSError:
                continue
            ext = os.path.splitext(name)[1].lower()
            quick = os.path.isfile(p) and (ext in IMAGE_EXT or ext in (".fcpxml", ".xml")) and age >= 7  # 画像・書き出しXMLは早めに
            if (age >= 60 or quick) and not contains_protected(p, downloads) and not contains_media(p) and not toolish(p):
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
    # 記録が大きくなりすぎないように（1MBを超えたら後ろ半分だけ残す）
    lp = os.path.join(home, "Library", "Logs", "整理係.log")
    try:
        if os.path.getsize(lp) > 1_000_000:
            tail = open(lp, "rb").read()[-500_000:]
            open(lp, "wb").write(tail)
    except OSError:
        pass
    # 使わないと決めたモデルの見張り（別プログラム。失敗しても片付けは続ける）
    watch = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_usage.py")
    if os.path.exists(watch) and "--home" not in sys.argv:  # --home の試しでは本物の記録に触らない
        try:
            r = subprocess.run([sys.executable, "-I", watch] + (["--dry-run"] if dry else []), timeout=300, check=False)
            if r.returncode != 0:
                print(f"モデルの見張りが失敗しました（終了コード {r.returncode}）")
        except (OSError, subprocess.SubprocessError) as e:
            print(f"モデルの見張りができませんでした（{e}）")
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
    weekly_youtube(home, dry)


def weekly_youtube(home, dry):
    """週1回、公開中の動画に日本語の字幕と英語の自動吹き替えがあるかを見る（片付けのあと。失敗しても片付けは済んでいる）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    prog, ids = os.path.join(here, "ytcheck.py"), os.path.join(here, "ytcheck_ids.txt")
    if dry or "--home" in sys.argv or not (os.path.exists(prog) and os.path.exists(ids)):
        return
    out = os.path.join(home, "Library", "Application Support", "youtube-check")
    try:
        r = subprocess.run([sys.executable, "-I", prog, ids, out, "--weekly"], timeout=2400, check=False)
        if r.returncode != 0:
            print(f"字幕と吹き替えの確認が失敗しました（終了コード {r.returncode}）")
    except (OSError, subprocess.SubprocessError) as e:
        print(f"字幕と吹き替えの確認ができませんでした（{e}）")


if __name__ == "__main__":
    main()
