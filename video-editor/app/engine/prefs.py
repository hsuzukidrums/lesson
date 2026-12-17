"""鈴木さんの好み(手直しの指示)の一覧。一度出た直しは二度と言わせない(2026/12/16 鈴木さん)。

- 新しい直しが出たら、ここに1行足す(いつ・何を)。作る処理(lesson_short / live / dub)はこれを当てはめ、
  書き出しのあと check_* で全部を確かめる。自動で確かめられないものは「目で見る」として毎回一覧に出す。
- 一覧は書き出し先の「鈴木さんの好み.md」にも書き出す(write_md)。
"""
import os
import re

from . import rules

# (番号, 種類, 好み, いつ, 確かめ方) 確かめ方: auto=アプリが自動で確かめる / eye=書き出し後に目で見る
PREFS = [
    # ---- 音(全部の動画)
    ("A1", "音", "音質・音色は元のまま。コンプ・リミッター・ラウドネス処理・フェード・EQ・声の加工はしない", "11/28", "auto"),
    ("A4", "音", "例外: 話のカットのつなぎ目だけ、Final Cut と同じ0.1秒のS字クロスフェード(音を前後0.05秒伸ばして重ねる)。ぶつぶつノイズを防ぐため。演奏の途中・演奏とのつなぎ目・ライブ切り抜きには入れない。照合はこのクロスフェードも同じに作って比べる", "12/17", "auto"),
    ("A2", "音", "音量が標準より小さいときだけ、全体を一律に上げる(割れない範囲)", "11/28", "auto"),
    ("A3", "音", "書き出し後、元の音と比べて音量以外に違いがないか確かめる", "11/28", "auto"),
    # ---- レッスン切り抜きショート
    ("L1", "レッスン", "生徒募集は終わりの5秒前が基準。基準で出ている字幕は2秒以上見えるなら切り、足りなければその頭から。直前が字幕のない演奏ならその頭から。映像は止めない。募集中はセリフの字幕なし", "11/26・12/16", "auto"),
    ("L2", "レッスン", "生徒募集の文は「レッスン生徒募集中」を大きく、下に「詳細はプロフィールから」「↓本編はこちら」", "12/16", "auto"),
    ("L3", "レッスン", "字幕は話したとおり。抜け・聞き間違いなし。色は青", "11/26", "eye"),
    ("L4", "レッスン", "一瞬だけ映る字幕は出さない(1.2秒以上)", "12/16", "auto"),
    ("L13", "レッスン", "「ボー」ではなく「ボウ」", "12/16", "auto"),
    ("L16", "レッスン", "バックビート論争になりそうな題材(スネアが走る・もたる、バックビートの位置など)は切り抜かない。炎上の恐れ", "12/16", "eye"),
    ("L17", "レッスン", "字幕は声と0.3秒以内に出る。書き出し後に仕上がりの音を聞き取って確かめる", "12/16", "auto"),
    ("L14", "レッスン", "口ドラム・歌って見せる所(ザン、ツッツカなど)は演奏と同じで、中の間を詰めない", "12/16", "eye"),
    ("L15", "レッスン", "字幕の文は確認済みの文(指示書)を使い、聞き取りのままにしない。区間の外にはみ出さない", "12/16", "eye"),
    ("L18", "レッスン", "字幕は語の途中で切らない。行を助詞(は・が・の・を など)で始めない。聞き取れない語は字幕から外して担当に知らせる。聞き取りのままの字幕は確認待ちに回さない", "12/17", "auto"),
    ("L19", "レッスン", "ジェットカットは本人の編集どおり: 切り口は声の頭の約0.1秒前・おしりの少し後、0.3秒未満の間は切らない、残す間は0.2〜0.25秒、長尺は0.5秒を超える間を切る", "12/17", "auto"),
    ("L20", "レッスン", "「あのー」「えーっと」「えー」などの口ぐせは切る。聞き取りが文字にしない短い声(前後が静かな0.3〜1.1秒)も口ぐせとして切り、どこを切ったか記録に残す。字幕にも書かない", "12/17", "auto"),
    ("L21", "レッスン", "言い直し・取り直しは後の方を残して前を丸ごと切る。同じ内容を2回言った所は片方を切る", "12/17", "eye"),
    ("L5", "レッスン", "ドラムを続けて演奏している間だけBGMを消す(カウントから)。短い音・口ドラム・歌って見せる所では切らない", "11/26・12/16", "auto"),
    ("L6", "レッスン", "足元を切らない", "11/26", "eye"),
    ("L7", "レッスン", "冒頭の「ね」などの余分な言葉は切る", "11/26", "auto"),
    ("L8", "レッスン", "話の内容と合わない所は切り、いちばん大事な演奏は残す", "11/26", "eye"),
    ("L9", "レッスン", "ジェットカットを丁寧に。小さい「っ」の間・言葉の頭とおしりは詰めない。文の中の0.3秒未満の無音は切らず、切る所は0.2秒残す", "12/15・12/16", "auto"),
    ("L10", "レッスン", "最後の演奏は長くしすぎない。悪い例で終わらせず、良い例で終える", "12/15", "eye"),
    ("L11", "レッスン", "60秒以内", "11/26", "auto"),
    ("L12", "レッスン", "被りチェック: 題名・字幕・大事な画が型の黒い範囲に収まる", "12/11", "auto"),
    ("T1", "トーク", "最初の3秒に、本編で言っているキラーワードを先に出す(本編でも残す)", "11/27", "eye"),
    ("T2", "トーク", "同じことを繰り返している所は使わない。初心者の疑問を優先", "11/27", "eye"),
    # ---- ライブ
    ("V1", "ライブ", "顔のアップは使わない。寄りは全身か腰から上で、顔から手元まで", "11/26", "eye"),
    ("V2", "ライブ", "頭に間をあけない。再生0.5秒ほどで最初の音", "11/26", "auto"),
    ("V3", "ライブ", "曲の終わりは、音が止まって拍手が始まってから", "11/27", "eye"),
    ("V4", "ライブ", "表情やミスの場面に寄らない。寄るのは手元が面白い所だけ。主役(ソリスト)に寄り、全員にバランスよく", "11/27", "eye"),
    ("V5", "ライブ", "見出しやキャッチコピーの文字を重ねない", "11/28", "auto"),
    ("V6", "ライブ", "引きの画は、メンバー全員がちゃんと映る範囲でなるべくアップにする", "12/16", "auto"),
    ("V8", "ライブ", "ライブ切り抜きを「長く」と言われたら、次の大きな区切り(全員が止まる所・フレーズの終わり)まで延ばす。ショートは59秒以内", "12/16", "eye"),
    ("V9", "ライブ", "ライブ切り抜きは短すぎないほうが好み。20秒台より、大きな区切りまでの50秒前後", "12/16", "eye"),
    ("V10", "ライブ", "絵の向きを確かめる。床が下に来ていない(横に寝ている)ものは回してから縦にする。書き出し後に全ライブで向きを検査", "12/16", "auto"),
    ("V11", "ライブ", "確認用の動画は mp4 で書き出す", "12/16", "auto"),
    ("V12", "ライブ", "切り抜きは最初の1秒からドラムの音が鳴っている所で始める(ドラムだけで始まるイントロ・ソロ・4バース、ブラシの場面を優先。前置きが長いもの、バンド全体のバラードから始まるものは避ける)", "12/17", "eye"),
    ("V7", "ライブ", "バンド名が人の名前だけ(板谷薫、Erisa など)なら、名前のあとに「Band」を付ける(例: Erisa Band)", "12/16", "eye"),
    # ---- 確認待ち・OK
    ("K1", "OK", "確認待ちの OK ボタンを押すのは鈴木さんだけ。Claude のスレッドは画面からも /api/approve からも絶対に押さない(アプリの決まり D3)。押した記録は作業.log に残る", "12/17", "eye"),
    # ---- ロング
    ("R1", "ロング", "冒頭のあいさつ「はい、こんにちは。ドラマーの鈴木宏紀です。」は言い直しも全部残し、Final Cut の印(あいさつ1〜)から鈴木さんが選ぶ(言い直しは後を残す、の例外)", "12/17", "auto"),
    ("R2", "ロング", "冒頭に予告を置く型を覚えておく(標準はオフ。言われたときだけ)。ジャズ超上級者編の構成(題名カード・章の見出し・チャイム)はその動画だけの特別版", "12/17", "eye"),
    # ---- 中国語吹き替え(ビリビリ)
    ("C1", "中国語", "ドラム用語は対訳表(drum_terms.tsv)の訳にそろえる", "12/16", "auto"),
    ("C2", "中国語", "「日本」「日本人」は題名・字幕・画面のどこにも入れない", "12/11", "auto"),
    ("C3", "中国語", "画面の日本語は全部簡体字に差し替える(小さい文字も)", "12/14", "auto"),
    ("C4", "中国語", "字幕は声の長さに合わせて読みやすく短いカードに分ける", "12/16", "auto"),
    ("C5", "中国語", "声以外の音は元のまま(声の差し替えだけ例外)", "12/11", "auto"),
    ("C6", "中国語", "ネイティブが読んでも違和感のない中国語。直訳っぽい言い方をしない(cn_native.tsv)", "12/16", "auto"),
    ("C7", "中国語", "セリフの間が空きすぎない。訳が短すぎて声が早く終わる行は、中身を省かず自然に足す", "12/16", "auto"),
]


def items(kind):
    k = {"lesson": ("音", "レッスン", "トーク"), "live": ("音", "ライブ"), "dub": ("音", "中国語")}[kind]
    return [p for p in PREFS if p[1] in k]


def _r(pid, ok, note=""):
    p = next(x for x in PREFS if x[0] == pid)
    return {"id": pid, "text": p[2], "ok": ok, "note": note, "how": p[4]}


def check_lesson(S, caps, tail, report):
    """レッスンショートの書き出し後に、好みを全部確かめる。返り値: [{id,text,ok,note,how}]"""
    R, st, dur = S["_R"], S["_st"], S["_dur"]
    a = report.get("audio_check") or {}
    out = []
    out.append(_r("A1", bool(a.get("pass")), "元の音と照合"))
    out.append(_r("A2", (report.get("gain_db") or 0) >= 0, f"全体 {report.get('gain_db') or 0:+.1f}dB"))
    out.append(_r("A3", bool(a.get("pass"))))
    # L1 生徒募集
    okp = tail >= min(dur, rules.PROMO_TAIL) - 0.01   # 出し始めの決め方は lesson_short.promo_tail
    capin = [c for c in caps if c[1] > dur - tail + 0.01]
    out.append(_r("L1", okp and not capin, f"{dur - tail:.1f}秒から終わりまで" + (f"／募集中にセリフの字幕 {len(capin)}枚" if capin else "")))
    promo = S.get("promo", rules.PROMO_TEXT)
    out.append(_r("L2", promo.split("\n")[0] == "レッスン生徒募集中" and len(promo.split("\n")) <= 3))
    out.append(_r("L3", True, "目で見る"))
    short = [c for c in caps if c[1] - c[0] < rules.CAP_MIN_SHOW - 0.01]
    out.append(_r("L4", not short, f"短い字幕 {len(short)}枚" if short else ""))
    bow = [c[2] for c in caps if re.search(rules.CAP_FIX[0][0], c[2])]
    out.append(_r("L13", not bow, "／".join(bow[:2])))
    # L5 BGM: 演奏中に鳴っていないか
    spans = S.get("_bgm_spans") or []
    bad = 0
    for k, (a0, b0, kind) in enumerate(R):
        if kind == "play" and not S.get("bgm_always"):
            ks = S.get("_bgm_kept_short") or []
            if any(min(kb, st[k + 1]) - max(ka, st[k]) > 0.05 for ka, kb in ks):
                continue   # 短い音・口ドラムは BGM を流したままでよい(L5b)
            for s0, e0 in spans:
                if min(e0, st[k + 1]) - max(s0, st[k]) > 0.05:
                    bad += 1
    out.append(_r("L5", bad == 0, "" if not bad else f"演奏中にBGM {bad}か所"))
    out.append(_r("L6", True, "目で見る(横の映像を縮めて全部見せる作り)"))
    first = caps[0][2] if caps else ""
    out.append(_r("L7", not re.match(r"^(ね|ねえ|えー|あの|えっと|まあ)", first), first[:8]))
    out.append(_r("L8", True, "目で見る"))
    warn = S.get("jet_warn", [])
    out.append(_r("L9", not warn, "；".join(warn[:3])))
    out.append(_r("L10", True, "最後は演奏" if R and R[-1][2] == "play" else "最後が話です。良い例の演奏で終わっているか目で見る"))
    out.append(_r("L11", dur <= rules.MAX_SHORT, f"{dur:.1f}秒"))
    sc = report.get("safe_check") or {}
    out.append(_r("L12", bool(sc.get("pass"))))
    out.append(_r("T1", True, "トークのときだけ。目で見る"))
    out.append(_r("T2", True, "目で見る"))
    return out


def check_live(report, frame=None, layout="horizontal", head_on=None):
    a = report.get("audio_check") or {}
    out = [_r("A1", bool(a.get("pass"))), _r("A2", (report.get("gain_db") or 0) >= 0), _r("A3", bool(a.get("pass")))]
    out.append(_r("V1", True, "目で見る"))
    out.append(_r("V2", head_on is not None, "最初の音から0.5秒" if head_on is not None else "最初の音が見つからず、選んだ所から"))
    out.append(_r("V3", True, "目で見る"))
    out.append(_r("V4", True, "目で見る"))
    out.append(_r("V5", True, "文字は重ねない作り"))
    out.append(_r("V10", bool(report.get("still")), "向きの静止画: " + os.path.basename(report.get("still") or "") + "(床が下か目で見る)"))
    out.append(_r("V11", str(report.get("preview", "")).endswith(".mp4"), os.path.basename(str(report.get("preview", "")))))
    out.append(_r("V12", True, "最初の1秒からドラムが鳴っているか目で見る"))
    out.append(_r("V6", bool(frame) or layout != "horizontal", "寄せた" if frame else "寄せていません。引きの画なら「寄せる」で全員が入る所まで寄せてください"))
    return out


def summary(checks):
    bad = [c for c in checks if not c["ok"]]
    eye = [c for c in checks if c["ok"] and c["how"] == "eye"]
    return {"all_ok": not bad, "bad": bad, "eye": eye, "checks": checks}


def write_md(path):
    lines = ["# 鈴木さんの好み（動画編集アプリが毎回当てはめて、書き出し後に確かめる一覧）", "",
             "新しい直しが出たら、この一覧に足します。同じ指示を二度出さなくてよいように。", ""]
    cur = None
    for pid, kind, text, when, how in PREFS:
        if kind != cur:
            lines += ["", f"## {kind}"]
            cur = kind
        lines.append(f"- {pid}. {text}（{when}）{'' if how == 'auto' else ' ※目で見る'}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return path
