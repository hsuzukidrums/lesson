"""話と演奏の音量をそろえる(12/18 鈴木さんの編集のくせ、音のルールの例外として OK)。
録音を「話の場面」と「演奏の場面」に分け、それぞれの場面全体に一律の音量(ゲイン)を掛けるだけ。
コンプ・リミッター・ノーマライザー(dynaudnorm)・ノイズ除去などの加工はしない(12/8 の「整音3」はそれらを使っていたが、決まりで禁止)。
場面の切り替えは音の小さい瞬間に置く。上げすぎて割れないよう、ピークが -1.5dBFS を超える分は上げない。"""
import numpy as np

from .common import load_pcm

SR = 16000
BLK = 0.4              # 調べる区切り(秒)
PLAY_OVER = 12.0       # 話の大きさより これだけ大きい区切りを演奏とみなす(dB)
PLAY_MIN = 1.5         # これより短い演奏の場面は話に含める(秒)
PLAY_JOIN = 1.5        # これより近い演奏の場面はつなぐ(秒)
TARGET_DB = -20.0      # 話も演奏も、この平均の大きさにそろえる(dBFS RMS。過去の動画の -17 LUFS 前後)
PEAK_MAX = -1.5        # 上げたあとのピークの上限(dBFS)
MAX_UP = 24.0
STEP_MAX = -45.0       # 切り替えの瞬間の音の大きさ(dBFS、上げたあと)の上限。これより大きいと段差が聞こえるおそれ(12/22)
EDGE = 0.07            # 演奏の場面の前後に足す余裕(秒)


def _db(p):
    return 10 * np.log10(np.maximum(p, 1e-12))


def plan(audio, t0=0.0, t1=None, log=print):
    """戻り値 {"zones": [[a,b,"talk"|"play"],...](録音の秒), "gain": {"talk": dB, "play": dB}, "level": {...}}"""
    x = load_pcm(audio, sr=SR, ch=2)          # 16kHz なので 51分で約390MB
    F = 320                                     # 20ms
    nf = len(x) // F
    p20 = np.empty(nf, np.float64)
    k20 = np.empty(nf, np.float32)
    step = 3000                                 # 60秒ずつ(メモリを使いすぎない)
    for i in range(0, nf, step):
        c = x[i * F:min(nf, i + step) * F].reshape(-1, F, x.shape[1])
        p20[i:i + len(c)] = (c * c).mean(axis=(1, 2), dtype=np.float64)
        k20[i:i + len(c)] = np.abs(c).max(axis=(1, 2))
    dur = len(x) / SR
    del x
    # ピークは元のサンプルレートで測る(16kHz に落とすとシンバル・スネアの鋭いピークが消え、上げすぎて割れる。12/18)
    try:
        csec = 60.0
        for c0 in range(0, int(np.ceil(dur / csec))):
            y = load_pcm(audio, start=c0 * csec, dur=csec, ch=2)
            sr0 = int(round(len(y) / min(csec, dur - c0 * csec))) if len(y) else 0
            if not sr0:
                continue
            f0 = max(1, int(round(sr0 * 0.02)))
            n0 = len(y) // f0
            kk = np.abs(y[:n0 * f0].reshape(n0, f0, y.shape[1])).max(axis=(1, 2))
            i0 = int(round(c0 * csec / 0.02))
            n = min(n0, nf - i0)
            if n > 0:
                k20[i0:i0 + n] = np.maximum(k20[i0:i0 + n], kk[:n])
            del y
    except Exception as e:
        log(f"  (元のレートでのピーク測定に失敗、16kHz の値で続けます: {e})")
    r = int(BLK / 0.02)
    m = nf // r
    pw = p20[:m * r].reshape(m, r).mean(axis=1)
    pk = k20[:m * r].reshape(m, r).max(axis=1)
    db = _db(pw)
    voiced = db > max(np.percentile(db, 5) + 8, -65.0)   # 無音でない区切り
    talk_lv = np.median(db[voiced]) if voiced.any() else -40
    play = voiced & (db > talk_lv + PLAY_OVER)
    # 近い演奏をつなぎ、短い演奏は話に戻す
    idx = np.flatnonzero(play)
    zones = []
    for i in idx:
        if zones and i - zones[-1][1] <= PLAY_JOIN / BLK:
            zones[-1][1] = i
        else:
            zones.append([i, i])
    zones = [z for z in zones if (z[1] - z[0] + 1) * BLK >= PLAY_MIN]
    isplay = np.zeros(m, bool)
    for a, b in zones:
        isplay[a:b + 1] = True
    # 話の場面に混じった短い演奏(一打だけ・デモの一瞬)も演奏の側に入れる。
    # そうしないと、その一打のピークで話を上げられない(12/18 フィルイン10選: 話 -41.5dB のまま)
    pkdb = 20 * np.log10(np.maximum(pk, 1e-6))
    for _ in range(3):
        sel = voiced & ~isplay
        if not sel.any():
            break
        gt = min(TARGET_DB - _db(pw[sel].mean()), MAX_UP)
        hit = sel & (pkdb + gt > PEAK_MAX)
        if not hit.any():
            break
        isplay |= hit
    zones = []
    for i in np.flatnonzero(isplay):
        if zones and i - zones[-1][1] <= 1:
            zones[-1][1] = i
        else:
            zones.append([i, i])
    # ゲイン(場面ごとに一律)
    out = {}
    for k, sel in (("talk", voiced & ~isplay), ("play", isplay)):
        if not sel.any():
            out[k] = 0.0
            continue
        lv = _db(pw[sel].mean())
        peak = 20 * np.log10(max(float(pk[sel].max()), 1e-6))
        g = min(TARGET_DB - lv, PEAK_MAX - peak, MAX_UP)
        out[k] = round(float(g), 1)
        log(f"  {'話' if k == 'talk' else '演奏'}: 平均 {lv:.1f}dB ピーク {peak:.1f}dB → {out[k]:+.1f}dB")
    # 場面の境目は、音の小さい瞬間(20ms 単位)に寄せる
    env = _db(p20)

    def quiet(t, back, fwd):
        a, b = max(0, int((t - back) / 0.02)), min(len(env) - 1, int((t + fwd) / 0.02))
        return (a + int(np.argmin(env[a:b + 1]))) * 0.02 if b > a else t
    Z = []
    t_end = dur if t1 is None else min(t1, dur)
    pos = t0
    for a, b in zones:
        # 演奏の頭の少し前/余韻のあとの静かな所。Final Cut のつなぎ目は映像のコマ(1/30秒)に丸まるので、
        # 演奏の側を 2 コマぶん広げ、上げた話の側に一打が入らないようにする(12/18)
        s = quiet(a * BLK, 0.4, 0.0) - EDGE
        e = quiet((b + 1) * BLK, 0.0, 0.3) + EDGE
        # 余裕を足したあと、もう一度いちばん静かな瞬間(前後30ms)に寄せる。切り替えの段差で「プチ」と鳴らないように(12/22 点検係)
        s, e = quiet(s, 0.03, 0.03), quiet(e, 0.03, 0.03)
        if e <= pos or s >= t_end:
            continue
        s, e = max(s, pos), min(e, t_end)
        if s > pos:
            Z.append([pos, s, "talk"])
        Z.append([s, e, "play"])
        pos = e
    if pos < t_end:
        Z.append([pos, t_end, "talk"])
    # 場面ごとに、実際のピークで割れないか確かめ、割れる場面だけその場面全体を少し下げる(一律のまま)
    kd = 20 * np.log10(np.maximum(k20, 1e-6))
    ZG, low = [], 0
    for a, b, k in Z:
        g = out[k]
        i, j = int(a / 0.02), max(int(a / 0.02) + 1, int(np.ceil(b / 0.02)))
        if j > i and i < len(kd):
            pz = float(kd[i:min(j, len(kd))].max())
            if pz + g > PEAK_MAX:
                g = round(PEAK_MAX - pz, 1)
                low += 1
        ZG.append([round(a, 3), round(b, 3), k, g])
    # 切り替えの段差の点検: 境目の前後10msの音の大きさ(上げたあと)。STEP_MAX を超える所は「プチ」のおそれ(12/22 点検係)
    steps = []
    for (a0, b0, k0, g0), (a1, b1, k1, g1) in zip(ZG, ZG[1:]):
        if abs(g1 - g0) < 0.5:
            continue
        i = int(b0 / 0.02)
        lv_at = float(env[max(0, i - 1):i + 2].max()) if i < len(env) else -120.0
        db = lv_at + max(g0, g1)
        if db > STEP_MAX:
            steps.append({"t": round(b0, 3), "db": round(db, 1), "jump": round(abs(g1 - g0), 1)})
    if steps:
        log(f"  △ 切り替えで段差が聞こえるおそれ {len(steps)}か所: " + "、".join(f"{x['t']:.2f}秒({x['db']}dB)" for x in steps[:5]))
    log(f"  演奏の場面 {sum(1 for z in Z if z[2] == 'play')}か所、話の場面 {sum(1 for z in Z if z[2] == 'talk')}か所"
        + (f"(割れないよう {low}か所は少し控えめ)" if low else ""))
    return {"zones": ZG, "gain": out, "talk_level_db": round(float(talk_lv), 1), "steps": steps}


def split_ranges(ranges, zones):
    """残す区間を場面の境目で分け、[[a,b,kind,gain],...] にする(続いている所はつなぎ目にならない)。"""
    out = []
    for a, b in ranges:
        for z in zones:
            s, e = max(a, z[0]), min(b, z[1])
            if e - s > 1e-3:
                out.append([s, e] + list(z[2:]))
    return out


def zone_gain(z, gain):
    """場面の音量(dB)。古い記録(場面ごとの値がない)は話/演奏の値。"""
    return z[3] if len(z) > 3 else gain[z[2]]
