import sys, wave, numpy as np, torch
from demucs.pretrained import get_model
from demucs.apply import apply_model
src, outdir = sys.argv[1], sys.argv[2]
w = wave.open(src); sr = w.getframerate(); ch = w.getnchannels()
x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, ch).T.astype(np.float32) / 32768
m = get_model('htdemucs'); m.eval()
wav = torch.from_numpy(x)
ref = wav.mean(0); mean, std = ref.mean(), ref.std()
with torch.no_grad():
    s = apply_model(m, ((wav - mean) / std)[None], device='cpu', shifts=1, split=True, overlap=0.25, progress=False)[0]
s = s * std + mean
vi = m.sources.index('vocals')
voc = s[vi]; rest = s.sum(0) - voc
for name, a in (('vocals', voc), ('no_vocals', rest)):
    a = a.numpy().T
    np.save(f'{outdir}/{name}.npy', a.astype(np.float32))
    o = wave.open(f'{outdir}/{name}.wav', 'wb'); o.setnchannels(ch); o.setsampwidth(2); o.setframerate(sr)
    o.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes()); o.close()
print('done', m.sources)
