# usage: python3 apply_cn_edits.py <作業フォルダ> <edits.json>
# 訳を直し(cn_lines.txt と script.tsv の訳の列)、直した行のできている声を gen_old_<日時>/ に移す(作り直させるため)
import sys, json, os, shutil, time
D = sys.argv[1].rstrip('/') + '/work/'
E = {int(k): v for k, v in json.load(open(sys.argv[2], encoding='utf-8')).items()}
stamp = time.strftime('%m%d_%H%M')
cn = [l.rstrip('\n') for l in open(D + 'cn_lines.txt', encoding='utf-8') if l.strip()]
shutil.copy(D + 'cn_lines.txt', D + f'cn_lines.before_{stamp}.txt')
for k, v in E.items():
    cn[k] = v
open(D + 'cn_lines.txt', 'w', encoding='utf-8').write('\n'.join(cn) + '\n')
moved = []
if os.path.exists(D + 'script.tsv'):
    shutil.copy(D + 'script.tsv', D + f'script.before_{stamp}.tsv')
    rows = [l.rstrip('\n').split('\t') for l in open(D + 'script.tsv', encoding='utf-8') if l.strip()]
    for r in rows:
        k = int(r[0])
        if k in E and r[5] != E[k]:
            r[5] = E[k]
            p = D + f'gen/l{k:03d}.wav'
            if os.path.exists(p):
                os.makedirs(D + f'gen_old_{stamp}', exist_ok=True)
                shutil.move(p, D + f'gen_old_{stamp}/l{k:03d}.wav')
                moved.append(k)
    open(D + 'script.tsv', 'w', encoding='utf-8').write('\n'.join('\t'.join(r) for r in rows) + '\n')
print(json.dumps({"edited": len(E), "voice_redo": moved}, ensure_ascii=False))
