"""文字起こし(Macの中だけで動く faster-whisper)。単語ごとの時刻を出す。結果は素材ごとに保存して使い回す。"""
import hashlib
import json
import os

from .common import EditError, load_pcm

CACHE = os.path.expanduser("~/Library/Caches/動画編集") if os.uname().sysname == "Darwin" else "/tmp/ve_cache"
PROMPT = "えー、えっと、あのー、まあ、ドラム、ハイハット、スネア、バスドラ、シンバル、パラディドル、ジャズ。"


def _key(path, start, end):
    st = os.stat(path)
    h = hashlib.md5(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{start}|{end}".encode()).hexdigest()[:16]
    return os.path.join(CACHE, h + ".json")


def available():
    try:
        import faster_whisper  # noqa
        return True
    except Exception:
        return False


def transcribe(path, start=None, end=None, model_name=None, log=print, progress=None):
    """返り値: {"words":[[s,e,word],...], "segments":[[s,e,text],...]} 時刻は元動画の秒。"""
    os.makedirs(CACHE, exist_ok=True)
    ck = _key(path, start, end)
    if os.path.exists(ck):
        log("前に聞き取った結果を使います")
        return json.load(open(ck))
    try:
        from faster_whisper import WhisperModel
    except Exception:
        raise EditError("文字起こしの道具が入っていません。はじめに.command をもう一度開いてください。")
    model_name = model_name or os.environ.get("VE_WHISPER", "small")
    log(f"文字起こしの準備（{model_name}）…初回だけ数分かかります")
    m = WhisperModel(model_name, device="cpu", compute_type="int8")
    t0 = start or 0.0
    x = load_pcm(path, start=start, dur=(end - t0) if end else None, sr=16000, mono=True)
    total = len(x) / 16000
    log(f"聞き取り中…（{total / 60:.1f}分の音）")
    segs, _ = m.transcribe(x, language="ja", word_timestamps=True, initial_prompt=PROMPT,
                           vad_filter=False, condition_on_previous_text=False, beam_size=5)
    words, segments = [], []
    for s in segs:
        segments.append([round(s.start + t0, 3), round(s.end + t0, 3), s.text.strip()])
        for w in s.words or []:
            words.append([round(w.start + t0, 3), round(w.end + t0, 3), w.word.strip()])
        if progress and total:
            progress(min(0.99, s.end / total))
    res = {"words": words, "segments": segments, "source": path, "start": start, "end": end}
    json.dump(res, open(ck, "w"), ensure_ascii=False)
    return res


def words_in(tr, a, b):
    return [w for w in tr["words"] if w[1] > a and w[0] < b]
