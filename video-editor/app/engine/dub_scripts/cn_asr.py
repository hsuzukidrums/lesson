# 声の点検：作った声を1行ずつ文字に起こし、訳とどれだけ合うかを出す（0.75未満は review.tsv に載る）
# usage: <書き起こしの venv の python> cn_asr.py <作業フォルダ>   → work/asr_check.tsv（声を作り直した行だけ聞き直す）
import sys, os, re, difflib
W = sys.argv[1].rstrip('/') + '/work/'; P = W + 'asr_check.tsv'
L = [l.rstrip('\n').split('\t') for l in open(W + 'script.tsv', encoding='utf-8') if l.strip()]
cl = lambda s: re.sub(r'[^\w]', '', s.lower()); out = {}
if os.path.exists(P):
    for l in open(P, encoding='utf-8'):
        c = l.rstrip('\n').split('\t')
        if len(c) > 3: out[int(c[0])] = c
old = os.path.getmtime(P) if os.path.exists(P) else 0
todo = []
for r in L:
    k = int(r[0]); p = W + f'gen/l{k:03d}.wav'
    if not os.path.exists(p): out.pop(k, None); continue
    if k in out and out[k][2] == r[5] and os.path.getmtime(p) < old: continue
    todo.append((k, p, r[5]))
if todo:
    import mlx_whisper
    for k, p, s in todo:
        t = mlx_whisper.transcribe(p, path_or_hf_repo='mlx-community/whisper-large-v3-turbo', language='zh', initial_prompt='以下是普通话的句子，简体中文。爵士鼓、叮叮镲、军鼓、底鼓、踩镲、反拍。')['text']
        out[k] = [str(k), f'{difflib.SequenceMatcher(None, cl(s), cl(t)).ratio():.2f}', s, t.strip()]
open(P, 'w', encoding='utf-8').write(''.join('\t'.join(out[k]) + '\n' for k in sorted(out)))
print(len(todo), '行を聞き直しました。0.75未満:', sum(1 for c in out.values() if float(c[1]) < 0.75))
