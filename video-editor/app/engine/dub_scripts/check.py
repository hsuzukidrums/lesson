# 中国語吹き替えの仕上がり確認
# usage: python3 check.py <作業フォルダ> <元動画> <書き出し先> <ffmpeg> <ocr>
# 1) 焼き込み後の音声が合成した音声と完全に同じか（-c:a copy の確認）
# 2) 声以外の音が元のままか（新しい声が鳴っていない所で、合成音声＝分離した「声以外」×一律の倍率）
# 3) 長さが元動画と同じか  4) 声の速さの調整が上限・下限に当たった行
# 5) 画面に日本語（かな）が残っていないか（1秒ごとの文字認識）  6) 字幕の行の長さ・「日本」の有無
import sys, os, re, json, subprocess, tempfile, wave, shutil
import numpy as np

D, V, O, FF, OCR = sys.argv[1:6]
D = D.rstrip('/') + '/'; O = O.rstrip('/') + '/'; W = D + 'work/'
T = W if os.path.realpath(O) == os.path.realpath(D) else O
R = {"ok": True, "problems": [], "notes": []}


def bad(msg):
    R["ok"] = False; R["problems"].append(msg)


def md5_audio(p):
    r = subprocess.run([FF, '-v', 'error', '-i', p, '-map', '0:a', '-c', 'copy', '-f', 'md5', '-'], capture_output=True, text=True)
    return r.stdout.strip()


def duration(p):
    r = subprocess.run([FF, '-i', p], capture_output=True, text=True)
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


# 1
a, b = md5_audio(O + 'cn_dub.mp4'), md5_audio(O + 'cn_dub_sub.mp4')
R["audio_copy_same"] = bool(a) and a == b
if not R["audio_copy_same"]:
    bad("焼き込み後の音声が合成した音声と違います")

# 3
ds, do = duration(V), duration(O + 'cn_dub_sub.mp4')
R["duration_src"], R["duration_out"] = ds, do
if ds and do and abs(ds - do) > 0.2:
    bad(f"長さが元と違います（元 {ds:.2f}秒、仕上がり {do:.2f}秒）")

# 2
log = open(O + 'mix.log', encoding='utf-8').read()
m = re.search(r'uniform gain dB (-?[\d.]+)', log)
s = 10 ** (float(m[1]) / 20) if m else 1.0
R["nonvoice_uniform_gain_db"] = round(20 * np.log10(s), 2)
m = re.search(r'gain dB (-?[\d.]+)', log.replace('uniform gain dB', ''))
R["voice_gain_db"] = round(float(m[1]), 2) if m else None
w = wave.open(T + 'mix.wav'); SR = w.getframerate()
mix = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2).astype(np.float32) / 32768
nov = np.load(W + 'sep/no_vocals.npy')[:len(mix)]


def ts(x):
    h, mm, rest = x.split(':'); sec, ms = rest.split(','); return int(h) * 3600 + int(mm) * 60 + int(sec) + int(ms) / 1000


blocks = [bl.split('\n') for bl in open(O + 'cn.srt', encoding='utf-8').read().strip().split('\n\n')]
spans = [(ts(bl[1].split(' --> ')[0]), ts(bl[1].split(' --> ')[1])) for bl in blocks]
mask = np.ones(len(mix), bool)
for st, en in spans:
    mask[max(0, int((st - 0.3) * SR)):min(len(mix), int((en + 1.0) * SR))] = False
res = mix[mask] - np.trunc(np.clip(nov[mask] * s, -1, 1) * 32767) / 32768  # 04_mix と同じ量子化
R["nonvoice_checked_sec"] = round(mask.sum() / SR, 1)
R["nonvoice_resid_p999"] = float(np.percentile(np.abs(res), 99.9)) if mask.any() else None
R["nonvoice_resid_max"] = float(np.abs(res).max()) if mask.any() else None
if mask.any() and R["nonvoice_resid_max"] > 1.5 / 32768:
    bad("声のない所で、声以外の音が元と違います")

# 4
tempos = [(int(x[0]), float(x[1]), float(x[2]), float(x[3])) for x in re.findall(r'^(\d+) st=([\d.]+) end=([\d.]+) speech_end=[\d.]+ tempo=([\d.]+)', log, re.M)]
R["lines"] = len(tempos)
R["tempo_fast_cap"] = [k for k, _, _, t in tempos if t >= 1.249]
R["tempo_slow_cap"] = [k for k, _, _, t in tempos if t <= 0.851]
R["overlap_lines"] = [tempos[i][0] for i in range(len(tempos) - 1) if tempos[i][2] > tempos[i + 1][1] + 0.05]

# 6
lines = [l for bl in blocks for l in bl[2:]]
wr = [bl.split('\n')[2:] for bl in open(O + 'cn_wrapped.srt', encoding='utf-8').read().strip().split('\n\n')]
R["sub_max_line_chars"] = max((len(x) for b in wr for x in b), default=0)
R["sub_3row_blocks"] = sum(1 for b in wr if len(b) > 2)
wb = [bl.split('\n') for bl in open(O + 'cn_wrapped.srt', encoding='utf-8').read().strip().split('\n\n')]
R["sub_cards"] = len(wb)
R["sub_flash_cards"] = sum(1 for b in wb if ts(b[1].split(' --> ')[1]) - ts(b[1].split(' --> ')[0]) < 0.7)   # 一瞬だけ映る字幕
if os.path.exists(W + 'cn_check.json'):
    R["translation_check"] = json.load(open(W + 'cn_check.json'))
if any('日本' in l for l in lines):
    bad("字幕に「日本」が入っています")
kana = re.compile(r'[぀-ヿ]')
R["sub_kana_lines"] = [l for l in lines if kana.search(l)]
if R["sub_kana_lines"]:
    bad("字幕に日本語のかなが残っています")

# 5
def ocr_kana(p):
    if not (os.path.exists(OCR) and os.access(OCR, os.X_OK)):
        return None
    tmp = tempfile.mkdtemp()
    try:
        subprocess.run([FF, '-loglevel', 'error', '-i', p, '-vf', 'fps=1,scale=1280:-1', '-q:v', '3', tmp + '/%05d.jpg'], check=True)
        fs = sorted(os.listdir(tmp)); out = []
        for i in range(0, len(fs), 200):
            r = subprocess.run([OCR] + [tmp + '/' + f for f in fs[i:i + 200]], capture_output=True, text=True)
            for ln in r.stdout.splitlines():
                c = ln.split('\t')
                if len(c) >= 3 and kana.search(c[2]):
                    sec = int(os.path.basename(c[0])[:-4]) - 1
                    out.append((sec, c[2]))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


src_k = ocr_kana(V); out_k = ocr_kana(O + 'cn_dub_sub.mp4')
if out_k is None:
    R["notes"].append("文字認識が使えないため、画面の日本語の確認は飛ばしました")
else:
    R["screen_kana_src_sec"] = len({s_ for s_, _ in src_k})
    R["screen_kana_left"] = [f"{s_ // 60}:{s_ % 60:02d} {t}" for s_, t in out_k]
    if out_k:
        R["notes"].append(f"画面に日本語らしい文字が {len({s_ for s_, _ in out_k})} 秒分残っています（誤認識のこともあるので目で確認）")

json.dump(R, open(O + 'app_check.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps(R, ensure_ascii=False, indent=1))
sys.exit(0 if R["ok"] else 1)
