# usage: python3 02_timing.py <workdir>
# in : work/ja.tsv (idx,start,end,ja from YouTube JA captions), work/cn_lines.txt (one CN line per JA row), work/sep/vocals.npy
# out: work/script.tsv  idx  start  slot_end  speech_end  ja  cn      (+ work/ref_voice.wav for cloning)
import sys, numpy as np, wave
D=sys.argv[1]+'/work/'; SR=44100
def ts(s): m,x=s.split(':'); return int(m)*60+float(x)
ja=[l.rstrip('\n').split('\t') for l in open(D+'ja.tsv',encoding='utf-8') if l.strip()]
cn=[l.strip() for l in open(D+'cn_lines.txt',encoding='utf-8') if l.strip()]
assert len(ja)==len(cn),(len(ja),len(cn))
voc=np.load(D+'sep/vocals.npy').mean(1); N=len(voc)/SR
H=int(SR*0.02); fr=np.sqrt(np.add.reduceat(voc[:len(voc)//H*H]**2,np.arange(0,len(voc)//H*H,H))/H)
db=20*np.log10(fr+1e-9); thr=np.percentile(db[db>-80],60)-18
v=db>thr
k=np.ones(15); v=np.convolve(v,k,'same')>0   # 0.3 s hangover
t=np.arange(len(v))*0.02
S=[ts(r[1]) for r in ja]; E=[ts(r[2]) for r in ja]
bog=[E[i]-S[i]<0.2 for i in range(len(ja))]
bogstarts=[S[i] for i in range(len(ja)) if bog[i]]
heads=[i for i in range(len(ja)) if i==0 or (not bog[i] and all(abs(S[i]-b)>0.05 for b in bogstarts))]
starts=[None]*len(ja)
for gi,h in enumerate(heads):
    nx=heads[gi+1] if gi+1<len(heads) else len(ja)
    g0=S[h]; g1=S[nx] if nx<len(ja) else min(N,E[-1]+1)
    m=(t>=g0)&(t<g1)&v; cum=np.cumsum(m)*0.02; tot=cum[-1] if cum[-1]>0 else 1
    ch=[len(cn[i]) for i in range(h,nx)]; cc=np.concatenate([[0],np.cumsum(ch)])/sum(ch)
    for j,i in enumerate(range(h,nx)):
        if j==0: s=g0
        else:
            idx=np.searchsorted(cum,cc[j]*tot); s=t[min(idx,len(t)-1)]
        on=np.where(v&(t>=s-0.05))[0]; s2=t[on[0]] if len(on) else s
        starts[i]=max(s if j==0 else s2, g0)
        if j==0 and len(on) and t[on[0]]-s<3: starts[i]=t[on[0]]
for i in range(1,len(starts)): starts[i]=max(starts[i],starts[i-1]+0.3)
with open(D+'script.tsv','w',encoding='utf-8') as f:
    for i in range(len(ja)):
        a=starts[i]; b=starts[i+1] if i+1<len(ja) else min(N,max(E[-1],a+3))
        sel=np.where(v&(t>=a)&(t<b))[0]; se=t[sel[-1]]+0.02 if len(sel) else min(b,a+2)
        f.write(f'{i}\t{a:.2f}\t{b:.2f}\t{se:.2f}\t{ja[i][3]}\t{cn[i]}\n')
# reference voice: first ~13.5 s of voiced speech
on=np.where(v)[0]; a=t[on[0]]
seg=voc[int(a*SR):int((a+13.5)*SR)]
o=wave.open(D+'ref_voice.wav','wb'); o.setnchannels(1); o.setsampwidth(2); o.setframerate(SR)
o.writeframes((np.clip(seg/max(1e-6,np.abs(seg).max())*0.9,-1,1)*32767).astype(np.int16).tobytes()); o.close()
print('rows',len(ja),'groups',len(heads),'dur',round(N,1))
