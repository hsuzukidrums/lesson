# 中国語訳の見直し（声を作る前に毎回）
# usage: python3 cn_check.py <作業フォルダ>
# 1) 用語: 日本語にドラム用語があるのに、対訳表の訳が入っていない／使わない訳が入っている行
# 2) 長さ: 声を置ける長さに対して字が多すぎる行（速く読まれて聞きにくい）。字幕は srt_cards.py が読みやすい長さに分ける
# 3) 「日本」「日本人」・かなが入っている行、空の行
# 4) 直訳っぽい言い回し（cn_native.tsv）。ネイティブが読んで違和感のない文にする（12/16 鈴木さん）
# 結果: work/cn_check.tsv（行・種類・内容）と work/cn_check.json。止めはしない（直すのは訳を書く側）。
import sys, os, re, json
D = sys.argv[1].rstrip('/') + '/'; W = D + 'work/'
HERE = os.path.dirname(os.path.abspath(__file__))
VOICE_CPS = 4.2       # 声の速さ（実測 4.2字/秒）
MIN_TEMPO = 0.85      # 04_mix.py がゆっくりにできる下限
GAP_MAX = 1.5         # 元より空いてよい秒数
MAX_CPS = 5.5          # 1秒あたりの字数の上限（普通話の話す速さの目安は 4〜5字/秒）


def ts(s):
    s = s.strip()
    if ':' in s:
        m, x = s.rsplit(':', 1)
        return float(m) * 60 + float(x)
    return float(s)


def cn_len(s):
    # 英字のことばは1語=1.5字として数える。記号は数えない
    words = re.findall(r'[A-Za-z][A-Za-z\'\-]*', s)
    s2 = re.sub(r'[A-Za-z][A-Za-z\'\-]*', '', s)
    han = len(re.findall(r'[㐀-鿿0-9]', s2))
    return han + 1.5 * len(words)


terms = []
for l in open(os.path.join(HERE, 'drum_terms.tsv'), encoding='utf-8'):
    if not l.strip() or l.startswith('#'):
        continue
    c = l.rstrip('\n').split('\t') + [''] * 5
    terms.append(dict(no=c[0], ja=[x for x in c[1].split('|') if x], cn=c[2], ng=[x for x in c[3].split('|') if x]))
# 長い言葉から先に見る（フロアタム→タム の取り違えを防ぐ）
terms.sort(key=lambda t: -max(len(x) for x in t['ja']))

# 直訳っぽい言い回し（ネイティブが読んで不自然なもの）。見つけたら言いかえる
native = []
for l in open(os.path.join(HERE, 'cn_native.tsv'), encoding='utf-8'):
    if l.strip() and not l.startswith('#'):
        c = l.rstrip('\n').split('\t') + ['', '']
        native.append((c[0], c[1], c[2]))
ja = [l.rstrip('\n').split('\t') for l in open(W + 'ja.tsv', encoding='utf-8') if l.strip()]
cn = [l.rstrip('\n') for l in open(W + 'cn_lines.txt', encoding='utf-8') if l.strip()]
slots = {}
if os.path.exists(W + 'script.tsv'):
    for l in open(W + 'script.tsv', encoding='utf-8'):
        c = l.rstrip('\n').split('\t')
        if len(c) >= 3:
            slots[int(c[0])] = (float(c[1]), float(c[2]))
out = []
if len(ja) != len(cn):
    out.append((-1, '行数', f'日本語 {len(ja)} 行・中国語 {len(cn)} 行で合っていません'))
for i, (j, c) in enumerate(zip(ja, cn)):
    jt = j[-1]
    used = jt
    for t in terms:
        hit = False
        for x in t['ja']:
            # カタカナの言葉の途中は数えない（マクブライド の「ライド」、アコースティック の「スティック」など）
            pat = r'(?<![ァ-ヴー])' + re.escape(x)
            if re.search(pat, used):
                hit = True
                used = re.sub(pat, '＿', used)
        if not hit:
            continue
        cns = t['cn'].split('|')
        if not any(x.lower() in c.lower() for x in cns):
            out.append((i, '用語', f'「{"/".join(t["ja"])}」→「{cns[0]}」が入っていません | {jt} | {c}'))
        for g in t['ng']:
            if g in c and not any(g in x for x in cns):
                out.append((i, '用語', f'「{g}」ではなく「{cns[0]}」 | {c}'))
    for pat, alt, why in native:
        if re.search(pat, c):
            out.append((i, '直訳', f'{why}：「{re.search(pat, c).group(0)}」→「{alt}」 | {c}'))
    if '日本' in c:
        out.append((i, '日本', c))
    if re.search(r'[぀-ヿ]', c):
        out.append((i, 'かな', c))
    if i in slots:
        s, e = slots[i]
    else:
        s, e = ts(j[1]), ts(j[2])
    d = max(0.3, e - s)
    n = cn_len(c)
    # 短すぎ: 声が早く終わってセリフの間が空きすぎる（12/16 鈴木さん「セリフの間が空きすぎないように」）
    if i + 1 < len(ja) and (i + 1) in slots:
        nxt = slots[i + 1][0]
    else:
        nxt = e
    gap_more = (nxt - s - (n / VOICE_CPS) / MIN_TEMPO) - max(0, nxt - e)
    if gap_more > GAP_MAX and not re.search(r'聞いて|見て|こうやって|こう|こんな感じ', jt):
        want = int((e - s) * VOICE_CPS * 0.9)
        out.append((i, '短い', f'声が{gap_more:.1f}秒早く終わります → {n:.0f}字を{want}字くらいに（日本語の中身を省かず、自然に） | {jt} | {c}'))
    if n / d > MAX_CPS:
        keep = int(MAX_CPS * d)
        out.append((i, '長い', f'{n:.0f}字 / {d:.1f}秒（{n / d:.1f}字/秒）→ {keep}字くらいに | {c}'))
with open(W + 'cn_check.tsv', 'w', encoding='utf-8') as f:
    for i, k, m in out:
        f.write(f'{i}\t{k}\t{m}\n')
summ = {}
for _, k, _ in out:
    summ[k] = summ.get(k, 0) + 1
json.dump({"lines": len(cn), "issues": len(out), "by_kind": summ}, open(W + 'cn_check.json', 'w'), ensure_ascii=False)
print(json.dumps({"lines": len(cn), "issues": len(out), "by_kind": summ}, ensure_ascii=False))
