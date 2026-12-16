# 字幕を読みやすい長さのカードに分ける（声の長さに合わせて時間を割り振る）
# usage: python3 srt_cards.py <cn.srt> <出力.srt>
# - 1枚は1行 CARD 字まで（句読点の切れ目で分ける）。1つの句がそれより長いときだけ2行にする。
# - 分けたカードの時間は、その字幕の時間を字数で割り振る。1枚は MIN_DUR 秒以上（足りなければ分けない）。
# - カードの終わりの「，、。；」は出さない（？！は残す）。
import sys, re
CARD, LINE, MIN_DUR = 22, 22, 0.9
PUNCT = '，、；：。？！）」”'


def t2s(t):
    h, m, s = t.replace(',', '.').split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


def s2t(x):
    h = int(x // 3600); m = int(x % 3600 // 60); s = x % 60
    return f'{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)) % 1000:03d}'


def W(t):
    """見た目の幅（漢字=1、英数字=0.5）"""
    return sum(0.5 if ord(ch) < 0x2E80 and ch not in '“”‘’' else 1 for ch in t)


def clauses(t):
    out, cur = [], ''
    for ch in t:
        cur += ch
        if ch in PUNCT:
            out.append(cur); cur = ''
    if cur:
        out.append(cur)
    # 閉じかっこ・引用符だけの句は前につなぐ
    res = []
    for c in out:
        if res and (len(c.strip(PUNCT)) == 0):
            res[-1] += c
        else:
            res.append(c)
    return res


def wrap(t):
    if W(t) <= LINE:
        return t
    half = W(t) / 2
    # 英単語の途中では切らない
    ok = [i for i in range(4, len(t) - 3) if not (t[i - 1].isascii() and t[i - 1].isalnum() and t[i].isascii() and t[i].isalnum())]
    pun = [i for i in ok if t[i - 1] in PUNCT]
    cand = pun if pun and min(abs(W(t[:i]) - half) for i in pun) <= W(t) * 0.25 else ok
    i = min(cand, key=lambda i: abs(W(t[:i]) - half))
    return t[:i] + '\n' + t[i:]


def tidy(t):
    t = t.strip()
    while t and t[-1] in '，、；：。':
        t = t[:-1]
    return t


def split_text(t):
    cards, cur = [], ''
    for c in clauses(t):
        if cur and W(cur) + W(c) > CARD:
            cards.append(cur); cur = c
        else:
            cur += c
    if cur:
        cards.append(cur)
    return cards


def main(src, dst):
    blocks = [b.split('\n') for b in open(src, encoding='utf-8').read().strip().split('\n\n') if b.strip()]
    res = []
    for b in blocks:
        a, e = [t2s(x.strip()) for x in b[1].split('-->')]
        text = ''.join(b[2:])
        cards = split_text(text)
        n = sum(W(c) for c in cards)
        # 短すぎるカードができるなら、隣とまとめ直す
        while len(cards) > 1 and min(W(c) / n * (e - a) for c in cards) < MIN_DUR:
            k = min(range(len(cards)), key=lambda i: W(cards[i]))
            j = k - 1 if k > 0 and (k == len(cards) - 1 or W(cards[k - 1]) <= W(cards[k + 1])) else k + 1
            lo, hi = min(j, k), max(j, k)
            cards[lo:hi + 1] = [cards[lo] + cards[hi]]
        t = a
        for c in cards:
            d = (e - a) * W(c) / n
            res.append((t, t + d, wrap(tidy(c))))
            t += d
    with open(dst, 'w', encoding='utf-8') as f:
        for k, (a, e, t) in enumerate(res):
            if t:
                f.write(f'{k + 1}\n{s2t(a)} --> {s2t(e)}\n{t}\n\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
