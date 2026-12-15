# usage: python3 04_mix.py <workdir> <video.mp4>
# mix = original non-vocal stem (untouched) + dub voice (single uniform gain to match original voice level).
# outputs in <workdir>: cn_dub.mp4, cn_dub_sub.mp4 (burned simplified-Chinese subs), cn.srt
import sys, os, subprocess, wave, numpy as np
D=sys.argv[1].rstrip('/')+'/'; W=D+'work/'; V=sys.argv[2]
O=(os.environ.get('DUB_OUT') or D).rstrip('/')+'/'; os.makedirs(O,exist_ok=True); T=W if O==D else O  # アプリ：書き出し先（途中ファイルは T）
FF=os.environ.get('DUB_FF') or os.path.expanduser('~/Downloads/dub_sample/bin/ffmpeg'); SR=44100
rows=[l.rstrip('\n').split('\t') for l in open(W+'script.tsv',encoding='utf-8') if l.strip()]
nov=np.load(W+'sep/no_vocals.npy'); voc=np.load(W+'sep/vocals.npy'); N=len(nov); END=N/SR
def load(k,tempo):
    subprocess.run([FF,'-loglevel','error','-y','-i',W+f'gen/l{k:03d}.wav','-af',f'atempo={tempo:.4f}','-ac','1','-ar',str(SR),'-c:a','pcm_s16le',T+'_fit.wav'],check=True)
    w=wave.open(T+'_fit.wav'); a=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype(np.float32)/32768
    nz=np.where(np.abs(a)>0.01)[0]; return a[max(nz[0]-200,0):nz[-1]+2000] if len(nz) else a
place=[]; prev=0
for i,r in enumerate(rows):
    k=int(r[0]); a0,slot,se=float(r[1]),float(r[2]),float(r[3]); txt=r[5]
    st=max(a0,prev+0.15)
    hard=(float(rows[i+1][1])+0.4) if i+1<len(rows) else END-0.1
    tgt=max(se,st+0.5)
    a=load(k,1.0); d=len(a)/SR; tempo=1.0
    if st+d>hard: tempo=min(1.25,d/max(0.1,hard-st))
    elif st+d<tgt-0.5: tempo=max(0.85,d/(tgt-st))
    if tempo!=1.0: a=load(k,tempo)
    place.append((st,a,txt)); prev=st+len(a)/SR
    print(f'{k} st={st:.2f} end={prev:.2f} speech_end={se:.2f} tempo={tempo:.3f}',flush=True)
def act_rms(x):
    h=2205; f=np.sqrt(np.add.reduceat(x[:len(x)//h*h]**2,np.arange(0,len(x)//h*h,h))/h); f=f[f>np.percentile(f,50)*0.3]; return np.sqrt((f**2).mean())
g=act_rms(voc.mean(1))/act_rms(np.concatenate([p[1] for p in place])); print('gain dB',20*np.log10(g))
dub=np.zeros(N,np.float32)
for st,a,_ in place:
    i=int(st*SR); j=min(N,i+len(a))
    if j>i: dub[i:j]+=a[:j-i]*g
out=nov.copy(); out[:,0]+=dub; out[:,1]+=dub
pk=float(np.abs(out).max()); print('peak',pk)
if pk>0.99: out*=0.99/pk; print('uniform gain dB',20*np.log10(0.99/pk))  # 全体を一律に下げるだけ（割れ防止）
o=wave.open(T+'mix.wav','wb'); o.setnchannels(2); o.setsampwidth(2); o.setframerate(SR)
o.writeframes((np.clip(out,-1,1)*32767).astype(np.int16).tobytes()); o.close()
def srt(x): h=int(x//3600); m=int(x%3600//60); s=x%60; return f'{h:02d}:{m:02d}:{int(s):02d},{int(round((s-int(s))*1000))%1000:03d}'
with open(O+'cn.srt','w',encoding='utf-8') as f:
    for k,(st,a,txt) in enumerate(place):
        e=st+len(a)/SR+0.3
        if k+1<len(place): e=min(e,place[k+1][0]-0.05)
        f.write(f'{k+1}\n{srt(st)} --> {srt(min(e,END))}\n{txt}\n\n')
subprocess.run([FF,'-loglevel','error','-y','-i',V,'-i',T+'mix.wav','-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','192k','-shortest','-movflags','+faststart',O+'cn_dub.mp4'],check=True)
# 字幕・画面の文字の焼き込みは run.sh で一度にまとめて行う
print('done')
