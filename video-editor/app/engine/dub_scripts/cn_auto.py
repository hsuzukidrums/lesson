# 中国語（普通話）の訳を、Macの中のAIだけで作る（Claudeを使わない）
# usage: python3 cn_auto.py <作業フォルダ> [--step all|context|lines|fix|telop|back|review]
# 入力 work/ja.tsv（あれば work/telop_list.tsv） → 出力 work/cn_lines.txt、telop_list.tsv の cn の列、work/review.tsv
#  1 context : 動画の話の流れ・人名・用語の説明を作る（work/context.txt、人名は work/names.tsv）
#  2 lines   : translate.py（対訳表・style つき）で訳す
#  3 fix     : cn_check.py で引っかかった行（用語・直訳・かな・日本・長い）だけ直させる。良くならなければ元のまま
#  4 telop   : 画面の文字を訳す（空の所だけ）
#  5 back    : 別のAI（gemma3）が日本語に訳し戻し、元と意味が合うか 1〜5 で見る（work/back.tsv）
#  6 review  : 怪しい行と無作為の10行だけを work/review.tsv に書く（Claudeが読むのはこれだけ）
# メモリが足りないときは終了コード75で止まる。外側（cn_auto.sh）が待って続きからやり直す。できた段は飛ばす。
import sys, os, re, json, random, subprocess, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
DS = os.environ.get('DUB_SAMPLE', os.path.expanduser('~/Downloads/dub_sample'))
MT = os.path.join(DS, 'mt')
D = sys.argv[1].rstrip('/'); W = D + '/work/'
STEP = sys.argv[sys.argv.index('--step') + 1] if '--step' in sys.argv else 'all'
MAIN, SECOND = 'qwen3:14b', 'gemma3:12b'
API = 'http://127.0.0.1:11434/api/generate'


def post(body, timeout):
    q = urllib.request.Request(API, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(q, timeout=timeout).read())


def unload(model):
    try: post({'model': model, 'keep_alive': 0}, 60)
    except Exception: pass


def ask(prompt, model=MAIN, ctx=8192, ok=lambda j: True):
    if subprocess.call([DS + '/ssd_wait.sh']) != 0: sys.exit('SSDが見えないので止まります')
    if os.environ.get('DAY_OK') != '1' and not (1 <= time.localtime().tm_hour < 8):  # 昼はメモリの空き3割を守る
        fp = int(subprocess.run(['memory_pressure', '-Q'], capture_output=True, text=True).stdout.split()[-1].rstrip('%'))
        if fp < 30: unload(model); sys.exit(75)
    body = {'model': model, 'prompt': prompt + ('\n/no_think' if 'qwen3' in model else ''), 'stream': False, 'format': 'json',
            'options': {'temperature': 0.2, 'num_ctx': ctx}, 'keep_alive': '2m'}
    for t in range(3):
        try:
            j = json.loads(re.sub(r'<think>.*?</think>', '', post(body, 900)['response'], flags=re.S))
            if ok(j): return j
        except Exception as e: sys.stderr.write(f'retry {t}: {e}\n')
    return None


def rd(p): return [l.rstrip('\n').split('\t') for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []
def wr(p, rows):
    with open(p + '.tmp', 'w', encoding='utf-8') as f: f.writelines('\t'.join(str(x).replace('\t', ' ').replace('\n', ' ') for x in r) + '\n' for r in rows)
    os.replace(p + '.tmp', p)


ja = [r[3] if len(r) > 3 else '' for r in rd(W + 'ja.tsv')]
if not ja: sys.exit('work/ja.tsv がありません')
NOISE = re.compile(r'^[\s\[\]（）()音楽拍手演奏笑]*$')


def context():
    p = W + 'context.txt'
    if os.path.exists(p): return
    parts, names = [], {}
    for i in range(0, len(ja), 120):
        j = ask('下は日本のジャズドラマー鈴木宏紀のドラムレッスン動画の字幕（自動書き起こしを直したもの）の一部です。翻訳する人のための説明を作ってください。'
                '字幕に書かれていることだけを使い、推測で足さないこと。\n'
                'JSONで答える: {"summary": "この部分の話の流れ（日本語3文以内）", '
                '"names": [{"ja": "字幕に出てくる実在の人名・曲名・アルバム名", "spelling": "正しい英語のつづり。自信がなければ空"}], '
                '"terms": [{"ja": "字幕に出てくる分かりにくい言葉・言い回し", "meaning": "この動画での意味"}]}\n\n' + '\n'.join(ja[i:i + 120]),
                ok=lambda j: isinstance(j, dict) and j.get('summary'))
        if not j: continue
        parts.append((i, j))
        part = ''.join(ja[i:i + 120])
        for n in j.get('names') or []:
            if isinstance(n, dict) and n.get('ja') and str(n['ja']) in part: names.setdefault(str(n['ja']), str(n.get('spelling') or ''))
    if not parts: sys.exit('動画の説明が作れませんでした')
    title = ''
    for f in ('title_ja.txt',):
        if os.path.exists(D + '/' + f): title = open(D + '/' + f, encoding='utf-8').read().strip()
    out = (['題名: ' + title] if title else []) + ['話の流れ:'] + [f'- {i+1}行目〜: {j["summary"]}' for i, j in parts]
    if names: out += ['人名・曲名:'] + [f'- {k} = {v}' if v else f'- {k}' for k, v in names.items()]
    seen = {}
    for _, j in parts:
        for t in (j.get('terms') or [])[:6]:
            if isinstance(t, dict) and t.get('ja') and str(t['ja']) in ''.join(ja): seen.setdefault(str(t['ja']), str(t.get('meaning') or ''))
    if seen: out += ['言葉の意味:'] + [f'- {k}: {v}' for k, v in list(seen.items())[:25]]
    wr(W + 'names.tsv', names.items())
    open(p, 'w', encoding='utf-8').write('\n'.join(out)[:3000] + '\n')


def lines():
    if os.path.exists(W + 'cn_lines.txt'): return
    wr(W + 'ja_lines.tsv', [(i, x) for i, x in enumerate(ja)])
    r = subprocess.call([sys.executable, MT + '/translate.py', W + 'ja_lines.tsv', 'zh-Hans', W + 'cn_auto.tsv', '--model', MAIN, '--context', W + 'context.txt'])
    if r: sys.exit(r)
    cn = [(r[1] if len(r) > 1 else '').strip() for r in rd(W + 'cn_auto.tsv')]
    if len(cn) != len(ja): sys.exit(f'行数が合いません {len(ja)}/{len(cn)}')
    cn = ['（演奏）' if NOISE.match(j) else (c or '（演奏）') for j, c in zip(ja, cn)]
    open(W + 'cn_lines.txt.tmp', 'w', encoding='utf-8').write('\n'.join(cn) + '\n'); os.replace(W + 'cn_lines.txt.tmp', W + 'cn_lines.txt')


BADK = ('用語', '直訳', 'かな', '日本', '長い')
def check():
    subprocess.run([sys.executable, HERE + '/cn_check.py', D], capture_output=True)
    o = {}
    for r in rd(W + 'cn_check.tsv'):
        if len(r) > 2 and r[1] in BADK: o.setdefault(int(r[0]), []).append(f'{r[1]}: {r[2]}')
    return o


def fix():
    if os.path.exists(W + 'fix_done') or not os.path.exists(W + 'cn_auto.tsv'): return  # Claudeや人が作った訳はさわらない
    cn = open(W + 'cn_lines.txt', encoding='utf-8').read().split('\n')[:len(ja)]
    ctx = open(W + 'context.txt', encoding='utf-8').read() if os.path.exists(W + 'context.txt') else ''
    def save(c): open(W + 'cn_lines.txt', 'w', encoding='utf-8').write('\n'.join(c) + '\n')
    for rnd in range(2):
        bad = check()
        if not bad: break
        new = list(cn)
        for k, why in bad.items():
            if k < 0 or k >= len(ja): continue
            j = ask('你是中国的爵士鼓老师，在改一段鼓教学视频的中文配音稿。只改这一行，解决下面的问题，意思必须和日语原文一致，不要增加原文没有的内容，用自然的普通话口语。\n'
                    f'视频背景（参考，不要翻译）:\n{ctx[:1200]}\n\n上一行: {new[k-1] if k else ""}\n下一行: {new[k+1] if k + 1 < len(new) else ""}\n'
                    f'日语原文: {ja[k]}\n现在的译文: {new[k]}\n问题: ' + ' / '.join(why) + '\n用JSON回答: {"line": "改好的一行"}', ok=lambda j: isinstance(j, dict) and str(j.get('line') or '').strip())
            if j: new[k] = str(j['line']).strip().replace('\n', '')
        save(new); after = check()
        for k in bad:  # 直しで良くならなかった行は元に戻す
            if 0 <= k < len(ja) and len(after.get(k, [])) >= len(bad[k]): new[k] = cn[k]
        save(new); cn = new
    check(); open(W + 'fix_done', 'w').write('ok')


def telop():
    p = W + 'telop_list.tsv'; R = rd(p)
    if not R: return
    h = R[0]; ci, ki, ji = h.index('cn'), h.index('kind'), h.index('ja')
    for r in R[1:]: r += [''] * (len(h) - len(r))
    need = [r for r in R[1:] if not r[ci].strip() and r[ki] != 'en']
    ctx = open(W + 'context.txt', encoding='utf-8').read() if os.path.exists(W + 'context.txt') else ''
    T = [c for c in rd(HERE + '/drum_terms.tsv') if not c[0].startswith('#')]
    sty = open(MT + '/style_zh-Hans.txt', encoding='utf-8').read() if os.path.exists(MT + '/style_zh-Hans.txt') else ''
    for i in range(0, len(need), 10):
        seg = need[i:i + 10]; txt = ' '.join(r[ji] for r in seg)
        th = [f"{c[1].split('|')[0]} = {c[2].split('|')[0]}" for c in T if any(x in txt for x in c[1].split('|'))]
        j = ask('下面是鼓教学视频画面上的日语文字（OCR识别，可能有少量错字）。请译成中国大陆的简体中文，像B站鼓教学视频的字幕卡一样简短自然。一行日语对应一行中文，不要合并，不要增加内容。\n'
                f'规则:\n{sty}\n必须使用的术语:\n' + '\n'.join(th) + f'\n视频背景:\n{ctx[:1200]}\n\n' + '\n'.join(f'{n+1}. {r[ji]}' for n, r in enumerate(seg)) +
                f'\n用JSON回答: {{"lines": [{len(seg)}个字符串]}}', ok=lambda j: isinstance(j, dict) and len(j.get('lines') or []) == len(seg))
        if j:
            for r, x in zip(seg, j['lines']): r[ci] = str(x).strip()
            wr(p, R)


def back():
    p = W + 'back.tsv'
    if os.path.exists(p): return
    unload(MAIN)
    cn = open(W + 'cn_lines.txt', encoding='utf-8').read().split('\n')[:len(ja)]
    items = [(f'L{i}', j, c) for i, (j, c) in enumerate(zip(ja, cn)) if not re.fullmatch(r'（[^）]*）', c.strip())]
    R = rd(W + 'telop_list.tsv')
    if R:
        h = R[0]; ci, ji, ki = h.index('cn'), h.index('ja'), h.index('kind')
        items += [(f'T{r[0]}', r[ji], r[ci]) for r in R[1:] if len(r) > ci and r[ci].strip() not in ('', '-') and r[ki] != 'en']
    out = rd(W + 'back.part.tsv'); done = {r[0] for r in out}
    items = [x for x in items if x[0] not in done]
    for i in range(0, len(items), 10):
        seg = items[i:i + 10]; n = len(seg); good = lambda j: isinstance(j, dict) and len(j.get('lines') or []) == n
        b = ask('次の中国語（ジャズドラムのレッスン動画の吹き替え）を1行ずつ、書いてあるとおりの日本語に訳してください。行は文の途中で切れていることがあります。足したり省いたりしないこと。\n' +
                '\n'.join(f'{k+1}. {x[2]}' for k, x in enumerate(seg)) + f'\nJSONで答える: {{"lines": [{n}個の文字列]}}', SECOND, ok=good)
        if not b: b = {'lines': [''] * n}
        s = ask('Aは元の日本語、Bは中国語訳を日本語に訳し戻したものです。Aの「えっと」「まあ」「あの」などの口ぐせが落ちるのは問題ありません。文が隣の行にずれて続くのも問題ありません。'
                '意味が違う・大事なことが抜けた・Aにないことが足された、だけを見て、5(同じ)〜1(違う)の点をつけてください。3以下のときだけ理由を短く書く。\n' +
                '\n'.join(f'{k+1}. A: {x[1]}\n   B: {y}' for k, (x, y) in enumerate(zip(seg, b['lines']))) +
                f'\nJSONで答える: {{"lines": [{{"score": 5, "why": ""}} を{n}個]}}', SECOND, ok=lambda j: good(j) and all(isinstance(z, dict) for z in j['lines']))
        for x, y, z in zip(seg, b['lines'], (s or {'lines': [{'score': 0, 'why': '点検できず'}] * n})['lines']): out.append([x[0], z.get('score', 0), y, z.get('why') or ''])
        wr(W + 'back.part.tsv', out)
    unload(SECOND); os.replace(W + 'back.part.tsv', p) if os.path.exists(W + 'back.part.tsv') else open(p, 'w').close()


def review():
    cn = open(W + 'cn_lines.txt', encoding='utf-8').read().split('\n')[:len(ja)]
    src = {f'L{i}': (j, c) for i, (j, c) in enumerate(zip(ja, cn))}
    R = rd(W + 'telop_list.tsv'); why = {}
    add = lambda k, m: why.setdefault(k, []).append(m)
    terms = [c for c in rd(HERE + '/drum_terms.tsv') if not c[0].startswith('#')]
    native = [c for c in rd(HERE + '/cn_native.tsv') if not c[0].startswith('#')]
    if R:
        h = R[0]; ci, ji, ki = h.index('cn'), h.index('ja'), h.index('kind')
        for r in R[1:]:
            if len(r) <= ci or r[ki] == 'en': continue
            k, j, c = f'T{r[0]}', r[ji], r[ci].strip(); src[k] = (j, c)
            if not c: add(k, '訳なし')
            if c == '-': continue
            if re.search(r'[぀-ヿ]', c): add(k, 'かな')
            if '日本' in c: add(k, '日本')
            used = j  # 長い言葉から先に見る（フロアタム→タム の取り違えを防ぐ）
            for t in sorted(terms, key=lambda t: -max(map(len, t[1].split('|')))):
                pat = r'(?<![ァ-ヴー])(' + '|'.join(re.escape(x) for x in sorted(t[1].split('|'), key=len, reverse=True)) + ')'
                if re.search(pat, used):
                    used = re.sub(pat, '＿', used)
                    if not any(x.lower() in c.lower() for x in t[2].split('|')): add(k, f'用語 {t[1].split("|")[0]}→{t[2].split("|")[0]}')
            for n in native:
                if re.search(n[0], c): add(k, f'言い回し {n[2] if len(n) > 2 else n[0]}')
    for k, v in check().items():
        for m in v: add(f'L{k}', m.split(' | ')[0])
    bk = {r[0]: (r + [''] * 4)[:4] for r in rd(W + 'back.tsv')}
    for k, b in bk.items():
        try: s = float(b[1])
        except ValueError: s = 0
        if s <= 3 and k in src: add(k, f'意味 {b[1]}点 {b[3]}')
    for r in rd(W + 'asr_check.tsv'):  # 声を作ったあとにもう一度 review を呼ぶと入る
        if len(r) > 3 and float(r[1]) < 0.75: add(f'L{r[0]}', f'声の聞き取り {r[1]}「{r[3]}」')
    for n in rd(W + 'names.tsv'):  # 人名は初めて出る所を1回だけ見る
        k = next((i for i, x in enumerate(ja) if n[0] in x), None)
        if k is not None: add(f'L{k}', f'人名 {n[0]}={n[1] if len(n) > 1 else ""}')
    rest = [k for k in src if k not in why and len(src[k][0]) > 6]
    random.Random(len(ja)).shuffle(rest)
    for k in rest[:10]: add(k, '抜き取り')
    key = lambda k: (k[0], int(re.sub(r'\D', '', k) or 0))
    wr(W + 'review.tsv', [['行', '日本語', '訳', '訳し戻し', '理由']] + [[k, *src[k], bk.get(k, ['', '', ''])[2], ' / '.join(why[k])] for k in sorted(why, key=key) if k in src])
    print(json.dumps({'lines': len(src), 'review': len(why), 'suspect': sum(1 for v in why.values() if v != ['抜き取り'])}, ensure_ascii=False))


for n, f in (('context', context), ('lines', lines), ('fix', fix), ('telop', telop), ('back', back), ('review', review)):
    if STEP in ('all', n):
        t = time.time(); f(); print(f'{n} {time.time()-t:.0f}s', flush=True)
unload(MAIN)
