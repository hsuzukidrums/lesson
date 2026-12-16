# usage (chatterbox venv): HF_HOME=... python 03_gen.py <workdir>   -> work/gen/lNNN.wav  (resumable)
import sys, os, json, time, torch, torchaudio as ta
from chatterbox.mtl_tts import ChatterboxMultilingualTTS
D=sys.argv[1]+'/work/'
dev='mps' if torch.backends.mps.is_available() else 'cpu'
t0=time.time(); m=ChatterboxMultilingualTTS.from_pretrained(device=dev); print('loaded',flush=True)
rows=[l.rstrip('\n').split('\t') for l in open(D+'script.tsv',encoding='utf-8') if l.strip()]
os.makedirs(D+'gen',exist_ok=True)
m.prepare_conditionals(D+'ref_voice.wav', exaggeration=0.5)
CHUNK=int(os.environ.get('DUB_CHUNK','0') or 0)  # この行数だけ作ったら一度終わる(重い作業の順番待ちでほかの作業に順番を回すため)
made=0
def nchar(s): return sum(1 for c in s if '一'<=c<='鿿') + sum(1 for w in s.split() if w.isascii())*1.5
for r in rows:
    k=int(r[0]); p=D+f'gen/l{k:03d}.wav'
    if os.path.exists(p): continue
    txt=r[5]; best=None
    for tries in range(3):
        t1=time.time(); w=m.generate(txt, language_id='zh', exaggeration=0.5, cfg_weight=0.5)
        d=w.shape[-1]/m.sr; cps=nchar(txt)/max(d,0.1)
        print(k, f'{d:.2f}s', f'cps={cps:.1f}', f'{time.time()-t1:.0f}s', flush=True)
        if best is None or abs(cps-4.5)<abs(best[1]-4.5): best=(w,cps)
        if 3.2<=cps<=6.5: break
    ta.save(p, best[0].cpu(), m.sr)
    made+=1
    if CHUNK and made>=CHUNK: print('chunk done',made,flush=True); break
print('total',round(time.time()-t0),flush=True)
