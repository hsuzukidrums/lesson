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


def transcribe(path, start=None, end=None, model_name=None, log=print, progress=None, partial=None):
    """返り値: {"words":[[s,e,word],...], "segments":[[s,e,text],...]} 時刻は元動画の秒。
    5分ずつ聞き取り、partial(結果) で途中経過を渡す(終わった所から選べるように)。"""
    os.makedirs(CACHE, exist_ok=True)
    ck = _key(path, start, end)
    if os.path.exists(ck):
        log("前に聞き取った結果を使います")
        return json.load(open(ck))
    try:
        from faster_whisper import WhisperModel
    except Exception:
        raise EditError("文字起こしの道具が入っていません。アプリを一度終了して、もう一度開いてください。")
    model_name = model_name or os.environ.get("VE_WHISPER", "small")
    log(f"文字起こしの準備（{model_name}）…初回だけ数分かかります")
    m = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    t0 = start or 0.0
    x = load_pcm(path, start=start, dur=(end - t0) if end else None, sr=16000, mono=True)
    total = len(x) / 16000
    log(f"聞き取り中…（{total / 60:.1f}分の音、5分ずつ）")
    words, segments = [], []
    CH = 300.0
    pos = 0.0
    while pos < total - 0.5:
        # 区切りは無音の所に寄せる(言葉の途中で切らない)
        cut = min(total, pos + CH)
        if cut < total:
            a, b = int((cut - 8) * 16000), int(cut * 16000)
            seg = x[a:b]
            F = 1600
            n = len(seg) // F
            if n > 0:
                e = (seg[: n * F].reshape(n, F) ** 2).mean(1)
                cut = (a + int(e.argmin()) * F + F // 2) / 16000
        chunk = x[int(pos * 16000):int(cut * 16000)]
        segs, _ = m.transcribe(chunk, language="ja", word_timestamps=True, initial_prompt=PROMPT,
                               vad_filter=False, condition_on_previous_text=False, beam_size=5)
        off = t0 + pos
        for s in segs:
            segments.append([round(s.start + off, 3), round(s.end + off, 3), s.text.strip()])
            for w in s.words or []:
                words.append([round(w.start + off, 3), round(w.end + off, 3), w.word.strip()])
        pos = cut
        if progress and total:
            progress(min(0.99, pos / total))
        if partial:
            partial({"words": list(words), "segments": list(segments), "done_until": t0 + pos})
        log(f"  {pos / 60:.0f}分 / {total / 60:.0f}分")
    res = {"words": words, "segments": segments, "source": path, "start": start, "end": end}
    json.dump(res, open(ck, "w"), ensure_ascii=False)
    return res


def words_in(tr, a, b):
    return [w for w in tr["words"] if w[1] > a and w[0] < b]
