#!/usr/bin/env python3
"""本人Xの告知のOKを、動画編集アプリのボタンで受ける（Claude を使わない）。予約・アップ係の回で毎回動く。
  1) 12時以降は、明日の下書きを Dropbox の CARD に置く（アプリが画面に出す）
  2) アプリがOKを押すと OKFILE に {"day", "sha", "ok_at", "text"(直したときだけ)} を書く
  3) sha が画面に出した下書きと同じなら、予約（post-queue/items）に入れる
OKがなければ何も出ない。押せるのは当日の8:50まで（告知は朝8時台だけ。読むのは約10分おき）。8:17を過ぎたOKは8:47〜8:59に出す。
一度使ったOKは USED に残し、予約を消したあとに同じOKで入り直さないようにする（もう一度押せば入る）。"""
import datetime as dt, hashlib, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402
import xdraft  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
CARD = "/post-bot/ok/x_announce.json"
OKFILE = "/post-bot/ok/x_announce_ok.json"
LATE, LAST, CLOSE = "08:47", "08:59", "08:50"
USED = os.path.join("post-queue", "x_ok_used.json")


def used(root):
    try:
        with open(os.path.join(root, USED), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}


def sha(d):
    return hashlib.sha1(json.dumps([d.get("day") or str(d.get("at", ""))[:10], d.get("text"), d.get("reply")], ensure_ascii=False).encode()).hexdigest()[:16]


def queued(root, day):
    return any(os.path.exists(os.path.join(root, "post-queue", s, f"{day}_x_announce.json")) for s in ("items", "done"))


def card_for(root, day):
    """アプリに見せる下書き。出すものがない・点検に合わない・予約済みの日は state で知らせる。"""
    for s in ("items", "done"):   # 予約に入ったものは、その文と時刻をアプリに見せる
        p = os.path.join(root, "post-queue", s, f"{day}_x_announce.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                it = json.load(f)
            return {"day": str(day), "state": "queued", "at": it.get("at"), "text": it.get("text"), "reply": it.get("reply"), "prefix": it.get("prefix", "")}
    out = xdraft.make(*xdraft.load(root), day)
    if out.get("none"):
        return {"day": str(day), "state": "none", "why": out["none"]}
    c = {"day": str(day), "state": "ng" if out["check_errors"] else "wait", "at": out["at"], "text": out["text"],
         "reply": out.get("reply"), "gig": out["gig"], "prefix": out["prefix"], "errors": out["check_errors"]}
    c["sha"] = sha(c)
    c["deadline"] = f"{day}T{CLOSE}"
    return c


def accept(root, card, ok, now):
    """OKを予約に移す。移したら True。合わないOKは何もしない（理由を返す）。"""
    if not (isinstance(card, dict) and isinstance(ok, dict)) or card.get("state") != "wait":
        return False, "待っている下書きがない"
    day = card["day"]
    if ok.get("day") != day or ok.get("sha") != card.get("sha"):
        return False, "OKが画面の下書きと合わない"
    if queued(root, day):
        return False, "予約済み"
    u = used(root)
    if u.get(day) == str(ok.get("ok_at") or ""):
        return False, "このOKは前に使ったもの。出すときは、もう一度OKを押す"
    today = now.date().isoformat()
    at = card["at"]
    if day < today or (day == today and now.hour >= 9):
        return False, "締切を過ぎた"
    if day == today and at <= f"{now:%Y-%m-%dT%H:%M}":
        at = max(f"{day}T{LATE}", min(f"{day}T{LAST}", f"{now + dt.timedelta(minutes=10):%Y-%m-%dT%H:%M}"))
    text = str(ok.get("text") or card["text"]).rstrip("\n")
    it = {"platform": "x", "kind": "text", "at": at, "text": text, "announce": True, "gig": card["gig"],
          "prefix": card.get("prefix", ""), "ok": f"鈴木さんOK {str(ok.get('ok_at', ''))[:16]} 動画編集アプリ"}
    if card.get("reply"):
        it["reply"] = card["reply"]
    errs = rules.check(it)
    if errs:
        return False, "点検で止めた: " + " / ".join(errs)
    u = {k: v for k, v in u.items() if k >= today}
    u[day] = str(ok.get("ok_at") or "")
    with open(os.path.join(root, USED), "w", encoding="utf-8") as f:
        json.dump(u, f, ensure_ascii=False)
    with open(os.path.join(root, "post-queue", "items", f"{day}_x_announce.json"), "w", encoding="utf-8") as f:
        json.dump(it, f, ensure_ascii=False, indent=1)
    with open(os.path.join(root, "announce", "history.jsonl"), "a", encoding="utf-8") as h:
        h.write(json.dumps({"day": day, "gig": it["gig"], "prefix": it["prefix"]}, ensure_ascii=False) + "\n")
    return True, at


def run(root, now, box):
    """box は read_json / write_json を持つもの（本番は media）。"""
    card = box.read_json(CARD)
    ok = box.read_json(OKFILE)
    rejected = None
    card, ok = (x if isinstance(x, dict) else None for x in (card, ok))
    if card and ok:
        done, why = accept(root, card, ok, now)
        print("アプリのOK:", "予約に入れた " + why if done else why)
        if not done and ok.get("day") == card.get("day") and ok.get("sha") == card.get("sha"):
            rejected = why  # 画面に理由を出せるようにする
    day = now.date() + dt.timedelta(days=1) if now.hour >= 12 else now.date()
    if now.hour >= 9 and day == now.date():  # 9〜12時は、前に置いたものをそのままにする。入らなかったOKのわけだけ足す
        if rejected and card.get("rejected") != rejected:
            box.write_json(CARD, dict(card, rejected=rejected))
        return
    new = card_for(root, day)
    if rejected and new.get("state") == "wait":
        new["rejected"] = rejected
    if new != card:
        box.write_json(CARD, new)


if __name__ == "__main__":
    import media  # noqa: E402
    run(ROOT, dt.datetime.now(JST), media)
