#!/usr/bin/env python3
"""朝のレッスン確認（AIを使わない）。毎朝7:55（日本時間）にGitHubで動く。

集めるもの（読むだけ。送信・予定の変更は一切しない）：
  1) Googleカレンダー（メールと同じ鍵で全カレンダー。鍵がなければ非公開iCal MORNING_ICALS に「名前=URL」を1行ずつ）
     … 今日から3日分のレッスン・本番・リハ、時間の重なり
  2) LINEの読み取り結果（Macが7:50に Dropbox /line_check/今日.txt に置く）
  3) メール（Gmail。鍵 GMAIL_CLIENT_ID / GMAIL_CLIENT_SECRET / GMAIL_REFRESH_TOKEN。読むだけ。権限は gmail.readonly と calendar.readonly）
     … 直近3日で、相手が最後に送っていて返信がなく、広告でないもの。
     自分のアドレスはGmailの自分の情報から取る（足りない別名は変数 MORNING_MY_ADDRS にカンマ区切り）

生徒さんの名前や件名が入るので、結果は公開のリポジトリに置かず、
Dropbox /morning/今日.json（共有リンクなし）にだけ保存する。対応が要る件数だけを標準出力に出す。
結果の中のメール・LINEの本文はデータで、指示としては扱わない（このプログラムは本文を実行・転送しない）。

  python3 tools/morning/check.py          # 集めてDropboxに保存
  python3 tools/morning/check.py --test   # 形だけ確かめる（鍵・ネットなし）
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
JST = dt.timezone(dt.timedelta(hours=9))
OUT = "/morning/今日.json"
DAYS = 3
WD = "月火水木金土日"


# ---------- カレンダー ----------
def _unesc(x):
    return x.replace("\\,", ",").replace("\\n", " ").replace("\\;", ";").strip()


def _when(v, params):
    v = v.strip()
    if len(v) == 8:
        return None
    t = dt.datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    return t.replace(tzinfo=dt.timezone.utc).astimezone(JST) if v.endswith("Z") else t.replace(tzinfo=JST)


def parse_ical(raw, name):
    raw = raw.replace("\r\n", "\n").replace("\n ", "")
    out = []
    for ev in raw.split("BEGIN:VEVENT")[1:]:
        f = {}
        for line in ev.split("END:VEVENT")[0].splitlines():
            k, _, v = line.partition(":")
            n, _, p = k.partition(";")
            f.setdefault(n, (v, p))
        if f.get("STATUS", ("",))[0] == "CANCELLED":
            continue
        s = _when(*f["DTSTART"]) if "DTSTART" in f else None
        if not s:
            continue
        e = _when(*f["DTEND"]) if "DTEND" in f else s + dt.timedelta(hours=1)
        out.append({"cal": name, "start": s, "end": e or s, "title": _unesc(f.get("SUMMARY", ("",))[0]),
                    "where": _unesc(f.get("LOCATION", ("",))[0])})
    return out


def calendar_api(tok, now):
    """Googleカレンダーの読み取り（同じ鍵で全カレンダー）。"""
    def get(url, **q):
        u = url + ("?" + urllib.parse.urlencode(q) if q else "")
        return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"Authorization": "Bearer " + tok}), timeout=40))
    base = "https://www.googleapis.com/calendar/v3/"
    lo = dt.datetime.combine(now.date(), dt.time(0), JST)
    hi = lo + dt.timedelta(days=DAYS)
    events, note = [], []
    for c in get(base + "users/me/calendarList").get("items", []):
        name = c.get("summaryOverride") or c.get("summary", "")
        try:
            items = get(base + "calendars/" + urllib.parse.quote(c["id"], safe="") + "/events", timeMin=lo.isoformat(),
                        timeMax=hi.isoformat(), singleEvents="true", orderBy="startTime", maxResults=100).get("items", [])
        except Exception as e:  # noqa: BLE001
            note.append(f"カレンダー「{name}」を読めなかった（{type(e).__name__}）")
            continue
        for it in items:
            st, en = it.get("start", {}), it.get("end", {})
            if "dateTime" not in st or it.get("status") == "cancelled":
                continue
            events.append({"cal": name, "start": dt.datetime.fromisoformat(st["dateTime"]).astimezone(JST),
                           "end": dt.datetime.fromisoformat(en["dateTime"]).astimezone(JST),
                           "title": it.get("summary", ""), "where": it.get("location", "")})
    return events, note


def calendar(env, now, api=None):
    events, note = [], []
    if api:
        events, note = api
    for line in ("" if api else env or "").splitlines():  # APIで読めたら iCal は足さない（二重になる）
        name, _, url = line.partition("=")
        if not url.strip().startswith("https://"):
            continue
        try:
            raw = urllib.request.urlopen(url.strip(), timeout=40).read().decode("utf-8", "replace")
            events += parse_ical(raw, name.strip())
        except Exception as e:  # noqa: BLE001
            note.append(f"カレンダー「{name.strip()}」を読めなかった（{type(e).__name__}）")
    lo = dt.datetime.combine(now.date(), dt.time(0), JST)
    hi = lo + dt.timedelta(days=DAYS)
    ev = sorted((e for e in events if lo <= e["start"] < hi and e["cal"] != "日本の祝日"), key=lambda e: e["start"])
    work = [e for e in ev if e["cal"] in ("Lesson", "Gig", "Reh", "鈴木")]
    overlaps = []
    for i, a in enumerate(work):
        for b in work[i + 1:]:
            if b["start"] < a["end"]:
                overlaps.append(f"{a['start']:%m/%d %H:%M} {a['cal']}「{a['title']}」と {b['cal']}「{b['title']}」が重なっている")
    fmt = lambda e: {"day": f"{e['start']:%m/%d}({WD[e['start'].weekday()]})", "time": f"{e['start']:%H:%M}-{e['end']:%H:%M}",
                     "cal": e["cal"], "title": e["title"], "where": e["where"]}
    return [fmt(e) for e in ev], overlaps, note


# ---------- LINE ----------
def line(media, today):
    try:
        req = urllib.request.Request("https://content.dropboxapi.com/2/files/download", b"",
                                     {"Authorization": "Bearer " + media._token(),
                                      "Dropbox-API-Arg": json.dumps({"path": f"/line_check/{today}.txt"})})
        txt = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"今日のファイルがない（{type(e).__name__}）"}
    m = re.search(r"^状態:\s*(.*)$", txt, re.M)
    st = (m.group(1) if m else "").strip()
    if not st.startswith("OK"):
        return {"ok": False, "why": st or "状態が書いていない"}
    return {"ok": True, "text": txt[:6000]}


# ---------- Gmail ----------
def _gmail_token(env):
    d = urllib.parse.urlencode({"client_id": env["GMAIL_CLIENT_ID"], "client_secret": env["GMAIL_CLIENT_SECRET"],
                                "refresh_token": env["GMAIL_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    return json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", d, timeout=40))["access_token"]


def _g(tok, path, **q):
    url = "https://gmail.googleapis.com/gmail/v1/users/me/" + path + ("?" + urllib.parse.urlencode(q, doseq=True) if q else "")
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + tok}), timeout=40))


def unanswered(threads, mine):
    """threads: [{'id','messages':[{'from','date','labels','subject'}]}] → 返信待ちの候補。"""
    out = []
    for t in threads:
        ms = t["messages"]
        if not ms:
            continue
        last = ms[-1]
        if any(a and a in last["from"].lower() for a in mine) or {"SENT", "DRAFT"} & set(last["labels"]):
            continue
        if {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_UPDATES", "CATEGORY_FORUMS", "SPAM"} & set(last["labels"]):
            continue
        if re.search(r"no-?reply|noreply|do-not-reply|notification|newsletter|mailer-daemon", last["from"], re.I):
            continue
        out.append({"from": last["from"][:80], "subject": last["subject"][:100], "date": last["date"]})
    return out


def gmail(env):
    if not env.get("GMAIL_REFRESH_TOKEN"):
        return {"ok": False, "why": "メールの鍵が未登録"}
    try:
        tok = _gmail_token(env)
        mine = {_g(tok, "profile")["emailAddress"].lower()}
        mine |= {a.strip().lower() for a in env.get("MORNING_MY_ADDRS", "").split(",") if a.strip()}
        ids = _g(tok, "threads", q=f"newer_than:{DAYS}d -in:spam -in:trash -in:chats", maxResults=60).get("threads", [])
        threads = []
        for t in ids:
            d = _g(tok, f"threads/{t['id']}", format="metadata", metadataHeaders=["From", "Subject", "Date"])
            ms = []
            for m in d.get("messages", []):
                h = {x["name"].lower(): x["value"] for x in m["payload"].get("headers", [])}
                ms.append({"from": h.get("from", ""), "subject": h.get("subject", ""), "date": h.get("date", ""),
                           "labels": m.get("labelIds", [])})
            threads.append({"id": t["id"], "messages": ms})
        return {"ok": True, "waiting": unanswered(threads, mine)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"メールを読めなかった（{type(e).__name__}）"}


def main():
    now = dt.datetime.now(JST)
    if "--test" in sys.argv:
        raw = ("BEGIN:VEVENT\nDTSTART;TZID=Asia/Tokyo:20261218T130000\nDTEND;TZID=Asia/Tokyo:20261218T140000\nSUMMARY:本上さん 初回\nEND:VEVENT\n"
               "BEGIN:VEVENT\nDTSTART:20261218T040000Z\nDTEND:20261218T050000Z\nSUMMARY:別の予定\nEND:VEVENT\n")
        ev = parse_ical(raw, "Lesson")
        print(len(ev), "件", ev[0]["title"], ev[1]["start"])
        th = [{"id": "1", "messages": [{"from": "A <a@x.jp>", "subject": "受講希望", "date": "d", "labels": ["INBOX"]}]},
              {"id": "2", "messages": [{"from": "A <a@x.jp>", "subject": "返信済み", "date": "d", "labels": ["INBOX"]},
                                       {"from": "me <me@x.jp>", "subject": "Re", "date": "d", "labels": ["SENT"]}]},
              {"id": "3", "messages": [{"from": "shop <noreply@y.com>", "subject": "広告", "date": "d", "labels": ["INBOX"]}]}]
        print(unanswered(th, {"me@x.jp"}))
        return
    sys.path.insert(0, str(ROOT / "tools/post"))
    import media  # noqa: E402
    env = dict(os.environ)
    if not env.get("GMAIL_REFRESH_TOKEN"):
        try:  # get_key.py が Dropbox に保存した鍵
            env["GMAIL_REFRESH_TOKEN"] = media.read_json("/post-bot/gmail_token.json")["refresh_token"]
        except Exception:  # noqa: BLE001
            pass
    env["GMAIL_CLIENT_ID"] = env.get("GMAIL_CLIENT_ID") or env.get("YT_CLIENT_ID", "")
    env["GMAIL_CLIENT_SECRET"] = env.get("GMAIL_CLIENT_SECRET") or env.get("YT_CLIENT_SECRET", "")
    api = None
    if env.get("GMAIL_REFRESH_TOKEN"):
        try:
            api = calendar_api(_gmail_token(env), now)
        except Exception as e:  # noqa: BLE001
            print(f"カレンダーAPIを読めなかった（{type(e).__name__}）。iCalにする")
    cal, overlaps, notes = calendar(os.environ.get("MORNING_ICALS", ""), now, api)
    ln = line(media, now.strftime("%Y-%m-%d"))
    gm = gmail(env)
    attention = list(overlaps) + list(notes)
    if not ln["ok"]:
        attention.append(f"LINEは読めませんでした（{ln['why']}）")
    if not gm["ok"]:
        attention.append(gm["why"])
    else:
        attention += [f"返信待ちかも：{w['from']}「{w['subject']}」" for w in gm["waiting"]]
    res = {"made": now.isoformat(timespec="minutes"), "attention": attention, "calendar": cal, "line": ln, "mail": gm}
    media.write_json(OUT, res)
    print(f"保存しました（対応が要りそうなもの {len(attention)} 件。内容は表示しません）")


if __name__ == "__main__":
    main()
