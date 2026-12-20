"""Claude の確認をどこまで減らすか(12/20 鈴木さん OK の方針)。

機械でできる点検(autocheck)に合格したものは、ふだんは Claude が見ない。Claude が見るのは次のときだけ:
  1. 新しい種類の動画(その種類の合格がまだ NEW_KIND 本に届かない)
  2. 鈴木さんの直しの直後(その種類にかかわる決まりが AFTER_FIX_DAYS 日以内に足された、またはミスが記録された)
  3. 注意(△)が出たもの(字幕と声のずれ、字幕の抜けなど)
  4. 抜き取り: ミスなしが CLEAN_DAYS 日に届くまでは SAMPLE_EVERY 本に1本
ミスなしが CLEAN_DAYS 日続いたら、1〜3 のときだけ見る(ふだんは確認なし)。
ミスは /api/mistake で記録する(鈴木さんの直しが入ったとき。その種類の連続がリセットされる)。
"""
import datetime as _dt
import json
import os
import threading

NEW_KIND = 5
AFTER_FIX_DAYS = 3
CLEAN_DAYS = 21
SAMPLE_EVERY = 3

# 決まりの分け方(prefs の分類)と、動画の種類の対応
PREF_CATS = {"lesson": {"レッスン", "トーク", "字幕", "題材", "セリフ", "冒頭", "口ぐせ", "置き方", "音"},
             "live": {"ライブ", "寄り", "音"},
             "long": {"ロング", "口ぐせ", "音"}}

_lock = threading.Lock()


def kind_key(kind, rep):
    """種類: lesson / live:縦 / live:寄せ / long など。置き方が違えば別の種類として数える"""
    if kind == "live":
        lay = rep.get("layout") or "fit"
        sub = "寄せ" if rep.get("src_crop") or rep.get("frame") else lay
        return f"live:{sub}"
    return kind


def _path(out_root):
    return os.path.join(out_root, "確認待ち", "_確認の記録.json")


def load(out_root):
    try:
        with open(_path(out_root)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"kinds": {}, "mistakes": []}


def _save(out_root, st):
    p = _path(out_root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _today():
    return _dt.date.today()


def _recent_pref_fix(kind, today):
    """その種類にかかわる決まりが AFTER_FIX_DAYS 日以内に足されたか(prefs の日付は「12/20」の形)"""
    from . import prefs
    base = kind.split(":")[0]
    cats = PREF_CATS.get(base, set())
    hits = []
    for p in prefs.PREFS:
        pid, cat, _txt, d = p[0], p[1], p[2], p[3]
        if cat not in cats:
            continue
        try:
            m, dd = [int(x) for x in str(d).split("/")[:2]]
            y = today.year if (m, dd) <= (today.month, today.day) else today.year - 1
            age = (today - _dt.date(y, m, dd)).days
        except (ValueError, TypeError):
            continue
        if 0 <= age < AFTER_FIX_DAYS:
            hits.append(pid)
    return hits


def decide(out_root, kind, rep, check_res, today=None):
    """合格した書き出しを Claude が見るかどうか。{"review": bool, "reason": str} を返し、記録を進める"""
    today = today or _today()
    k = kind_key(kind, rep)
    with _lock:
        st = load(out_root)
        ks = st["kinds"].setdefault(k, {"passed": 0, "since": today.isoformat(), "last_mistake": None})
        reasons = []
        if not check_res.get("pass"):
            return {"review": True, "reason": "自動点検が不合格(要直し)", "kind": k}
        if ks["passed"] < NEW_KIND:
            reasons.append(f"新しい種類({k}。合格{ks['passed']}本、{NEW_KIND}本までは見る)")
        lm = ks.get("last_mistake")
        if lm:
            age = (today - _dt.date.fromisoformat(lm)).days
            if age < AFTER_FIX_DAYS:
                reasons.append(f"直しの直後({lm}にミスの記録)")
        fx = _recent_pref_fix(k, today)
        if fx:
            reasons.append("決まりを足した直後(" + "・".join(fx[:4]) + ")")
        warn = [i["id"] for i in check_res.get("warn") or []]
        if warn:
            reasons.append("注意あり(" + "・".join(warn) + ")")
        clean_from = _dt.date.fromisoformat(lm) if lm else _dt.date.fromisoformat(ks["since"])
        clean = (today - clean_from).days
        if not reasons and clean < CLEAN_DAYS and ks["passed"] % SAMPLE_EVERY == 0:
            reasons.append(f"抜き取り({SAMPLE_EVERY}本に1本。ミスなし{clean}日目、{CLEAN_DAYS}日で確認なしへ)")
        ks["passed"] += 1
        ks["last"] = today.isoformat()
        _save(out_root, st)
    return {"review": bool(reasons), "reason": "／".join(reasons) if reasons else f"確認なし(ミスなし{clean}日)", "kind": k}


def mistake(out_root, kind, note="", today=None):
    """鈴木さんの直しが入ったときに記録する。その種類の「ミスなしの日数」が0に戻る"""
    today = today or _today()
    with _lock:
        st = load(out_root)
        ks = st["kinds"].setdefault(kind, {"passed": 0, "since": today.isoformat(), "last_mistake": None})
        ks["last_mistake"] = today.isoformat()
        st["mistakes"].append({"date": today.isoformat(), "kind": kind, "note": str(note)[:300]})
        st["mistakes"] = st["mistakes"][-200:]
        _save(out_root, st)
    return ks
