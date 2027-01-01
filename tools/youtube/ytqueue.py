#!/usr/bin/env python3
"""YouTubeのアップと予約（試作。Macで動かす）。鈴木さんの動画と題名のOKが付いた1件を、1回だけ上げる。
仕事の置き場（JSON1件）：{"file": 動画, "title": 題名, "desc_file": 説明, "publish_at": "2027-01-04T12:00:00+09:00",
                        "ok_video": OKの記録, "ok_title": OKの記録, "ok_sha1": OKした動画の指紋, "ok_text": OKした題名・説明・日時の指紋}
指紋は OK を押したときに作る。動画編集アプリからは check(…, 台帳, 予約の一覧) で確かめてから add(仕事フォルダ, 動画, 下書き, OKの記録, 台帳, 予約の一覧) を呼ぶ。取り消しは remove(…)。
二重に上げない仕組み：上げる前に台帳に印を付ける。送ったかもしれない失敗は、自動では二度と上げない。
使い方: python3 tools/youtube/ytqueue.py --init 台帳.json        （最初の1回だけ）
        python3 tools/youtube/ytqueue.py 仕事フォルダ 台帳.json 道具(yt_api.py)"""
import datetime as dt, fcntl, hashlib, json, os, re, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "post"))
import rules  # noqa: E402

LEAD = dt.timedelta(hours=2)  # 送り終わる前に予約の時刻を過ぎないように
MAX_TRIES = 3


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


def text_print(job, desc=None):
    if desc is None:
        with open(job["desc_file"], encoding="utf-8") as f:
            desc = f.read()
    return hashlib.sha1("\n".join([job["title"], desc, job["publish_at"]]).encode()).hexdigest()


def when(v):
    """日時の書き方が違っても同じ時刻は同じ値にする。"""
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return str(v)


def problem(job, now, desc=None):
    """出せない理由。なければ None。"""
    if not isinstance(job, dict):
        return "壊れている"
    for k in ("file", "title", "desc_file", "publish_at", "ok_video", "ok_title", "ok_sha1", "ok_text"):
        if not job.get(k) or not isinstance(job[k], str):
            return f"{k} がない"
    if not os.path.isfile(job["file"]) or (desc is None and not os.path.isfile(job["desc_file"])):
        return "動画か説明のファイルがない"
    try:
        at = dt.datetime.fromisoformat(job["publish_at"])
        if at.tzinfo is None:
            return "publish_at に時差がない"
    except ValueError:
        return "publish_at が読めない"
    if at - now < LEAD:
        return "予約の時刻まで2時間ない（過ぎた日時で上げるとすぐ公開になる）"
    if desc is None:
        with open(job["desc_file"], encoding="utf-8") as f:
            desc = f.read()
    if not desc.strip():
        return "説明が空"
    bad = rules.check({"platform": "facebook", "kind": "video", "at": job["publish_at"][:16], "ok": "点検",
                       "media": "/sns_queue/x.mp4", "text": job["title"] + "\n\n" + desc})
    if bad:
        return "決まりに合わない：" + bad[0][:80]
    if digest(job["file"]) != job["ok_sha1"]:
        return "OKのあとに動画が変わっている"
    if text_print(job, desc) != job["ok_text"]:
        return "OKのあとに題名・説明・日時が変わっている"
    return None


def _job(folder, video, item, ok, ledger_path, plan_path):
    """下書き1件から仕事を組み立てる。置かない。出せないものは ValueError（画面に出せる日本語）。
    戻り値は (仕事の名前, 仕事, 説明, すでに同じ仕事がある)。"""
    title, desc = str(item.get("title") or "").strip(), str(item.get("text") or item.get("caption") or "").strip()
    at = str(item.get("at") or "").strip()
    if not title or not desc:
        raise ValueError("YouTubeは題名と説明の両方が要ります（予約に入れていません）")
    if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", at):
        at += ":00+09:00"
    stem = re.sub(r"[^\w\-]", "_", os.path.splitext(os.path.basename(video))[0])[:60] + "_" + re.sub(r"\D", "", at)[:12]
    name, path = stem + ".json", os.path.join(folder, stem + ".json")
    desc_file = os.path.abspath(os.path.join(folder, stem + ".desc.txt"))
    if not os.path.isfile(video):
        raise ValueError("動画か説明のファイルがない")
    job = {"file": os.path.abspath(video), "title": title, "desc_file": desc_file, "publish_at": at,
           "ok_video": ok, "ok_title": ok, "ok_sha1": digest(video)}
    job["ok_text"] = hashlib.sha1("\n".join([title, desc, at]).encode()).hexdigest()
    if os.path.exists(path):
        old = load(path, {})
        if all(old.get(k) == job[k] for k in ("ok_sha1", "ok_text")):
            return name, job, desc, True       # もう置いてある（OKの押し直し）
        raise ValueError(f"同じ名前で中身の違う仕事がもうあります（{name}）")
    why = problem(job, dt.datetime.now(dt.timezone(dt.timedelta(hours=9))), desc)
    if why:
        raise ValueError(why)
    # 同じ動画・同じ日時は、置く前に止める（あとで上げる段で止まると「OKしたのに出ない」になる）
    for n, sha, when_at in _others(folder, ledger_path):
        if n != name and (sha == job["ok_sha1"] or when(when_at) == when(at)):
            raise ValueError(f"同じ動画か、同じ日時の仕事がもうあります（{n}）")
    if when(at) in reserved(plan_path):
        raise ValueError("その日時には、YouTubeの予約がもうあります")
    return name, job, desc, False


def reserved(plan_path, now=None):
    """YouTubeの予約の一覧（Dropbox の post-bot/yt_plan.json。checked の時刻がない一覧は使わない）の今後の日時。
    読めない・古い一覧のまま入れると重なるので、ValueError で止める。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        with open(plan_path, encoding="utf-8") as f:
            rows = json.load(f)
        assert isinstance(rows, list) and rows
        times, checked = set(), []
        for r in rows:
            at = dt.datetime.fromisoformat(str(r.get("at") or r["publishAt"]).replace("Z", "+00:00"))
            assert at.tzinfo
            times.add(at.timestamp())
            if r.get("checked"):
                checked.append(dt.datetime.fromisoformat(r["checked"]))
        assert checked      # 確かめた時刻がない一覧は、古くても分からないので使わない
        old = now - max(checked) > dt.timedelta(hours=72)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, AssertionError):
        raise ValueError("YouTubeの予約の一覧が読めないので止めました") from None
    if old:
        raise ValueError("YouTubeの予約の一覧が3日より古いので止めました")
    return times


def _others(folder, ledger_path):
    """置いてある仕事と台帳の (名前, 動画の指紋, 日時)。送る前に失敗しただけの台帳の行は数えない。"""
    ledger = load(ledger_path, {}) if ledger_path else {}
    out = [(n, r.get("sha1"), r.get("publish_at")) for n, r in ledger.items() if r.get("state") != "not_sent"]
    if os.path.isdir(folder):
        for n in sorted(os.listdir(folder)):
            if n.endswith(".json"):
                j = load(os.path.join(folder, n), {})
                if isinstance(j, dict):
                    out.append((n, j.get("ok_sha1"), j.get("publish_at")))
    return out


def check(folder, video, item, ledger_path, plan_path):
    """置かずに確かめるだけ。アプリは全SNSを確かめてから置く（半分だけ入るのを防ぐ）。出せなければ ValueError。"""
    return _job(folder, video, item, "確かめ", ledger_path, plan_path)[0]


def add(folder, video, item, ok, ledger_path, plan_path):
    """動画編集アプリのOKボタンから呼ぶ。下書き1件 {"at": "2027-01-04T19:00", "title": 題名, "text": 説明} を仕事にする。
    指紋はこの場（OKを押したとき）に作る。戻り値は仕事の名前。出せないものは ValueError で、何も置かない。
    台帳（上げ済み）と予約の一覧の両方と重なりを見る。"""
    os.makedirs(folder, exist_ok=True)
    name, job, desc, again = _job(folder, video, item, ok, ledger_path, plan_path)
    if not again:
        with open(job["desc_file"], "w", encoding="utf-8") as f:
            f.write(desc)
        save(os.path.join(folder, name), job)
    return name


def remove(folder, name, ledger_path):
    """まだ上げていない仕事を外す。上げ始めた・上げたかもしれないものは外さない（ValueError）。"""
    if os.path.basename(name) != name or not name.endswith(".json"):
        raise ValueError("仕事の名前が違います")
    with open(ledger_path + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("いま上げている回があるので外せません。少し待ってください") from None
        rec = load(ledger_path, {}).get(name)
        if rec and rec.get("state") != "not_sent":
            raise ValueError("もう上げたか、上げたかもしれないので外せません。Studioで確かめてください")
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            raise ValueError("その仕事はありません")
        os.remove(path)
        desc = path[:-5] + ".desc.txt"
        if os.path.exists(desc):
            os.remove(desc)
        if rec:   # 送る前に失敗しただけの行。残すと、直して置き直しても同じ名前なので、失敗の回数で止まったままになる
            led = load(ledger_path, {})
            led.pop(name, None)
            save(ledger_path, led)


QUIET = ("済み", "ほかの回が動いているので何もしない", "上げた ")


def alerts(results):
    """知らせる必要がある結果だけ。"""
    return [(n, m) for n, m in results if not m.startswith(QUIET)]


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
    full = (r.stderr or "") + (r.stdout or "")
    err = full.strip()[-200:]
    # 送る前の失敗だと分かるものだけ。その1本が悪いもの（not_sent）と、全部に効くもの（stop）を分ける
    if re.search(r"題名の点検|No such file|init failed: 400", full):
        return "not_sent", err
    if re.search(r"token refresh failed|init failed", full):
        return "stop", err
    return "unknown", err


def run(folder, ledger_path, upload, now=None):
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    with open(ledger_path + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return [("-", "ほかの回が動いているので何もしない")]
        if not os.path.exists(ledger_path):
            return [("-", "台帳がないので何もしない（最初の1回は --init。消えたのなら、Studioで上げ済みを確かめる）")]
        return _run(folder, ledger_path, upload, now)


def _run(folder, ledger_path, upload, now):
    out = []
    ledger = load(ledger_path, {})
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        rec = ledger.get(name)
        try:
            job = load(os.path.join(folder, name), {})
            why = None
            if not isinstance(job, dict):
                why = "壊れている"
            elif rec and rec.get("state") != "not_sent":
                if job.get("ok_sha1") and job["ok_sha1"] != rec.get("sha1"):
                    why = "名前が同じで中身が違う。別の名前で置く"
                else:
                    why = {"posted": "済み", "uploading": "途中で止まった。Studioで確かめる"}.get(rec["state"], "出たかもしれない。Studioで確かめる")
            elif rec and rec.get("tries", 0) >= MAX_TRIES:
                why = f"{MAX_TRIES}回失敗したので止めている。直して別の名前で置く"
            else:
                why = problem(job, now)
        except (OSError, ValueError):
            why = "壊れている"
        if why:
            out.append((name, why))
            continue
        sha = job["ok_sha1"]
        twin = next((n for n, r in ledger.items() if n != name and r.get("state") != "not_sent"
                     and (r.get("sha1") == sha or when(r.get("publish_at")) == when(job["publish_at"]))), None)
        if twin:
            out.append((name, f"同じ動画か、同じ日時が {twin} にある。上げない"))
            continue
        tries = (rec or {}).get("tries", 0)
        ledger[name] = {"state": "uploading", "sha1": sha, "title": job["title"], "publish_at": job["publish_at"],
                        "at": now.isoformat(timespec="minutes"), "tries": tries}
        save(ledger_path, ledger)  # 書けなければ例外で止まり、上げない
        state, info = upload(job)
        if state == "ok":
            ledger[name].update(state="posted", id=info)
        elif state == "not_sent":
            ledger[name].update(state="not_sent", error=info, tries=tries + 1)
        elif state == "stop":
            ledger[name].update(state="not_sent", error=info)
        else:
            ledger[name].update(state="unknown", error=info)
        save(ledger_path, ledger)
        out.append((name, f"上げた {info}" if state == "ok" else f"{state}: {info}"))
        if state == "not_sent":
            continue  # 送る前の失敗は次の1本へ
        break  # 1回に1本。鍵切れ・枠切れはその回はここで止める（失敗の回数に数えない）
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--init":
        if os.path.exists(sys.argv[2]):
            sys.exit("台帳はもうある")
        save(sys.argv[2], {})
        sys.exit(0)
    if sys.argv[1] == "--fingerprint":
        job = load(sys.argv[2], {})
        print(json.dumps({"ok_sha1": digest(job["file"]), "ok_text": text_print(job)}))
        sys.exit(0)
    folder, ledger_path, tool = sys.argv[1:4]
    results = run(folder, ledger_path, lambda j: real_upload(tool, j))
    for n, m in results:
        print(n, m)
    # 裏方モニターが読む1行（同じ場所の ytqueue_状態.txt）
    bad = alerts(results)
    line = f"{dt.datetime.now():%m/%d %H:%M} " + (f"要確認 {len(bad)}件：{bad[0][0]} {bad[0][1]}" if bad else "問題なし")
    with open(os.path.join(os.path.dirname(os.path.abspath(ledger_path)), "ytqueue_状態.txt"), "w", encoding="utf-8") as f:
        f.write(line[:160] + "\n")
