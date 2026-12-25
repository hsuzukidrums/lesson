#!/usr/bin/env python3
"""YouTubeの動画に、日本語の字幕（自動・手作り）と英語の自動吹き替えが付いているかを調べる。
見るだけで何も変えない。鍵もAPIの枠も使わず、だれでも見られる動画ページを読む。
  python3 -I ytcheck.py ids.txt 出力フォルダ [--weekly] [--limit N]
ids.txt は1行に「動画ID<TAB>題名」。出力フォルダに ids_local.txt（同じ形）があれば、それも調べる。
新しい公開動画は、毎日の数字の記録（GitHubの公開ファイル）から自動で足す。
--weekly: 前に調べてから6日たっていなければ何もしない。--limit N: 試し用に先頭N本だけ。
出力: result.json（今回の結果）, changes.txt（前回から変わったもの）, summary.txt（裏方モニター用の1行）"""
import html, json, os, re, sys, time, urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def parse(page):
    m = re.search(r"ytInitialPlayerResponse\s*=\s*", page)
    if not m:
        return {"error": "ページの形が違う"}
    p = json.JSONDecoder().raw_decode(page[m.end():])[0]
    st = p.get("playabilityStatus", {}).get("status")
    if st != "OK":
        return {"error": f"再生できない（{st}）"}
    tr = p.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
    if not p.get("streamingData", {}).get("adaptiveFormats"):
        return {"error": "音声の一覧がない"}      # 「吹き替えなし」と取り違えない
    au = {f["audioTrack"]["id"]: bool(f["audioTrack"].get("isAutoDubbed"))
          for f in p.get("streamingData", {}).get("adaptiveFormats", []) if f.get("audioTrack")}
    return {"ja_auto": any(t["languageCode"].startswith("ja") and t.get("kind") == "asr" for t in tr),
            "ja_made": any(t["languageCode"].startswith("ja") and t.get("kind") != "asr" for t in tr),
            "en_autodub": any(k.startswith("en") and v for k, v in au.items()),
            "audio": sorted(k + ("*" if v else "") for k, v in au.items())}


def fetch(vid):
    r = urllib.request.Request(f"https://www.youtube.com/watch?v={vid}&hl=ja", headers={"User-Agent": UA})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.read().decode("utf-8", "replace")


LIMIT_SEC = 2100      # 整理係は2400秒で打ち切る。その前に自分で終わって記録を残す
NEW = "https://raw.githubusercontent.com/hsuzukidrums/lesson/main/stats/youtube_videos.csv"


def videos(ids, local=""):
    """ids.txt と、あれば Mac の中だけの一覧（限定公開の回。GitHubには置かない）の動画に、
    毎日の数字の記録にある公開動画を足す。記録が読めなければ一覧の分だけ。"""
    out = {}
    for path in (ids, local):
        if path == local and not os.path.exists(path):
            continue
        for line in open(path, encoding="utf-8"):
            vid, _, title = line.rstrip("\n").partition("\t")
            if vid:
                out[vid] = out.get(vid) or title
    try:
        with urllib.request.urlopen(NEW, timeout=30) as f:
            for row in f.read().decode("utf-8").splitlines()[1:]:
                vid = row.split(",")[1] if row.count(",") else ""
                if re.fullmatch(r"[\w-]{11}", vid):
                    out.setdefault(vid, "")
    except Exception as e:  # noqa: BLE001
        print(f"新しい動画の一覧を読めない（{type(e).__name__}）")
    return out


def main(ids, out, weekly=False, limit=0):
    os.makedirs(out, exist_ok=True)
    rp = os.path.join(out, "result.json")
    sp = os.path.join(out, "summary.txt")
    if weekly and os.path.exists(sp) and time.time() - os.path.getmtime(sp) < 6 * 86400:
        return
    try:
        old = json.load(open(rp, encoding="utf-8"))
    except (OSError, ValueError):      # はじめて、または書きかけで壊れている。壊れたままだと毎回止まるので、空から始める
        old = {}
    new, ch, bad, got = {}, [], 0, 0
    todo = list(videos(ids, os.path.join(out, "ids_local.txt")).items())
    todo.sort(key=lambda v: old.get(v[0], {}).get("at", 0))      # 前に見てから長いものから。途中で止まっても、次は残りから見られる
    if limit:
        todo = todo[:limit]
    stopped, end = False, time.time() + LIMIT_SEC
    for vid, title in todo:
        try:
            page = fetch(vid)
            if not title:
                m = re.search(r"<title>(.*?) - YouTube</title>", page)
                title = html.unescape(m.group(1)) if m else old.get(vid, {}).get("title", "")
            r = parse(page)
        except Exception as e:
            r = {"error": str(e)[:80]}
        bad = bad + 1 if "error" in r else 0
        got += "error" not in r
        if "error" in r:                      # 読めないときは前回の結果を残し、「無い」とは書かない
            r = {**old.get(vid, {}), **r}
        new[vid] = {**r, "title": title, "at": int(time.time())}
        o = old.get(vid)
        for k in ("ja_auto", "ja_made", "en_autodub"):
            if o and k in o and k in r and o[k] != r[k]:
                ch.append(f"{vid}\t{k}\t{o[k]} -> {r[k]}\t{title}")
        if bad >= 5 or time.time() > end:     # 続けて5本読めなければ、止められたとみて終わる。時間切れでも、ここまでの分は残す
            new, stopped = {**old, **new}, True
            break
        time.sleep(1.5)
    with open(rp + ".tmp", "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
    os.replace(rp + ".tmp", rp)
    with open(os.path.join(out, "changes.txt"), "a" if stopped else "w", encoding="utf-8") as f:
        f.write("".join(x + "\n" for x in ch))
    ok = [v for v in new.values() if "error" not in v]
    line = (f"今回{got}本を確認（全部で{len(new)}本）、読めない {len(new)-len(ok)}本／日本語の自動字幕なし {sum(not (v['ja_auto'] or v['ja_made']) for v in ok)}本"
            f"／英語の自動吹き替えなし {sum(not v['en_autodub'] for v in ok)}本／変化 {len(ch)}件" + ("（途中で止まった）" if stopped else ""))
    open(sp, "w", encoding="utf-8").write(time.strftime("%m/%d ") + line + "\n")
    if stopped:      # ネットがない朝などに1週間あけない。次の朝にもう一度見る
        os.utime(sp, (time.time(), time.time() - 5.5 * 86400))
    print(line)


if __name__ == "__main__":
    a = sys.argv[3:]
    main(sys.argv[1], sys.argv[2], "--weekly" in a, int(a[a.index("--limit") + 1]) if "--limit" in a else 0)
