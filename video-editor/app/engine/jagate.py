"""日本語のロング動画の OK の印(12/18 鈴木さんの決まり)。
新しいロング動画は、まず日本語で仕上げて鈴木さんが OK を出すまで、翻訳・外国語の字幕・吹き替え・サムネに取りかからない。
- lesson_long が書き出すと「日本語OK待ち」に入る
- 鈴木さんが確認待ちの画面で「日本語OK」を押すと印が付く(押すのは鈴木さんだけ。Claude は押さない)
- 吹き替え(dub.start)と /api/foreign_ok は、OK待ちのままの動画を断る"""
import json
import os
import time

from .common import out_dir


def _path():
    return os.path.join(out_dir(), "日本語OK.json")


def _load():
    try:
        return json.load(open(_path()))
    except Exception:
        return {"items": {}}


def _save(d):
    os.makedirs(out_dir(), exist_ok=True)
    tmp = _path() + ".part"
    json.dump(d, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, _path())


def key(p):
    return os.path.splitext(os.path.basename(p or ""))[0]


def add_pending(src, out):
    d = _load()
    k = key(src)
    it = d["items"].get(k) or {}
    it.update({"src": src, "out": out, "made": time.strftime("%Y-%m-%d %H:%M")})
    it.pop("ok", None)   # 作り直したら OK はやり直し
    d["items"][k] = it
    _save(d)


def mark_ok(name):
    d = _load()
    if name not in d["items"]:
        raise ValueError(f"{name} は日本語OK待ちにありません")
    d["items"][name]["ok"] = time.strftime("%Y-%m-%d %H:%M")
    _save(d)
    return d["items"][name]


def listing():
    return [dict(name=k, **v) for k, v in sorted(_load()["items"].items(), key=lambda kv: kv[1].get("made", ""), reverse=True)]


def blocked(*names):
    """names(元動画の名前やパス、フォルダ名)のどれかが OK待ちのままなら、その名前を返す。なければ None"""
    items = _load()["items"]
    for n in names:
        if not n:
            continue
        for cand in {key(n), os.path.basename(str(n).rstrip("/"))}:
            it = items.get(cand)
            if it and not it.get("ok"):
                return cand
    return None


def check(*names):
    b = blocked(*names)
    if b:
        raise ValueError(f"{b} はまだ日本語の OK が出ていません。鈴木さんが日本語版を確認して「日本語OK」を押してから、翻訳・字幕・吹き替え・サムネに取りかかります(12/18 鈴木さんの決まり)")
