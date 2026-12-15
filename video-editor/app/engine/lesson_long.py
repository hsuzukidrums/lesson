"""レッスンのロング: 口ぐせ・無音を詰めたジェットカットを、Final Cut で開けるファイル(FCPXML)にする。
元の動画を直接参照するだけで、音も映像も書き換えない。切りすぎ・切り残しは Final Cut 上で直せる。"""
import json
import os

from . import jetcut
from .common import EditError, probe
from .fcpxml import export_cuts
from .transcribe import transcribe


def make(src, out_dir, strength="ロング", remove_fillers=True, use_words=True, log=print, progress=None):
    info = probe(src)
    words = []
    if use_words:
        try:
            tr = transcribe(src, log=log, progress=(lambda p: progress(p * 0.7)) if progress else None)
            words = tr["words"]
        except EditError as e:
            log(str(e) + "（音の大きさだけで詰めます）")
    log("ジェットカットの位置を決めています")
    rs = jetcut.keep_ranges(src, 0.0, info["duration"], words, strength, info["fps"], remove_fillers, log=log)
    name = os.path.splitext(os.path.basename(src))[0]
    path = os.path.join(out_dir, f"{name}_ジェットカット_FinalCut用.fcpxml")
    n, total = export_cuts(src, rs, path, name=f"{name} ジェットカット")
    json.dump({"src": src, "ranges": rs}, open(path[:-7] + "_残す範囲.json", "w"), ensure_ascii=False)
    if progress:
        progress(1.0)
    return {"out": path, "clips": n, "before_min": round(info["duration"] / 60, 1), "after_min": round(total / 60, 1), "ok": True}
