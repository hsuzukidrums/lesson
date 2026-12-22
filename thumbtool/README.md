# 外国語サムネの作り方（YouTube 言語別サムネ）
- 元：今の日本語サムネ（~/Downloads/jpthumb_<ID>.jpg）。日本語の文字を消して（OpenCV inpaint か、本編の同じ場面のコマで置き換え）、同じ位置・同じ色・同じ縁取り（白い太縁＋外側に細い黒線＋軽い影）で各言語の文字を置く。
- 言語とフォント：en=Anton（大）/Montserrat Black（小）、es=同じ、ko=Black Han Sans、zh-TW=Noto Sans TC Black（繁体字、台湾表記：バークリー=柏克萊）。google/fonts から取得。
- 右下の再生時間の場所には文字を置かない。人物の顔・手元にかぶせない。AIっぽい色にしない（元の色のまま）。
- 出力：en_thumbs/<ID>_<lang>.jpg（lang = en, ko, zhTW, es）1280x720 JPEG q92。
- mk.py は文字の配置の参考実装（example_motive.json）。

## 外国語サムネの基準（v7、2026/12/11 鈴木さん決定）
- 背景は本編のコマ（元サムネと同じカット）。画面の左側（人物を避けた側）に、短い言葉を4行、左寄せで並べる。
- 文字の大きさの順＝言葉の大事さの順。
  - 1行目 黄：トピック（ジャズ、ドラム、ルーディメント、バスドラなど）。少し小さめ（画面の高さの約14%）。
  - 2・3行目 赤・青：いちばん見てほしい核心の言葉。いちばん大きく（各 約22%）。
  - 4行目 緑：ちょっとした付け足し（バークリー、ビギナー、基礎編など）。黄と同じか、黄より小さめ。
- 各行は1〜2語・2〜5字程度。長い語は横幅に合わせて小さくなるので、なるべく短い語を選ぶ。
- どの行も白い太い縁取り＋外側に黒い縁。
- 顔と、右下の時間表示（1280x720で x>900 かつ y>590）には文字をかけない。
- 小さい表示（168x94）でも赤・青の2行が読めることを確かめる。
- 言葉の一覧は v7_words.py、作成は v7_run.py <ID>...
- 背景のコマ：目が半開き・閉じている・口が変な形のコマは使わない。同じカットの前後（nearby.py <ID> <秒> <顔のx>）から、目がしっかり開いて自然な表情のコマを選ぶ（2026/12/11 鈴木さん）。
- 言葉：日本語版でバズった核心（元の日本語サムネの一番大きい言葉）を赤・青に入れる。当たり前すぎる言葉（HOW-TO、BASICS だけなど）は避ける。
- 大きさ：赤・青は画面の高さの約27%、黄 約15%、緑 約13%。文字は横に1.15倍。顔と右下の時間表示は避ける（v8_run.py）。

## 元サムネと同じコマを使うとき（2026/12/11追加）
- 全体の一致だけで決めない。顔（目・口）と手・スティックの拡大で、元サムネと一致しているかを確かめる（facematch.py で顔・手の範囲だけを照合し、facesheet.py で元サムネ・選んだコマ・前後のコマの拡大を並べて目で確認）。
- 前後1〜2フレームで口の開き具合やスティックの角度が変わるので、全フレーム（30fps）で比べる。
- 比較画像は en_thumbs/compare/compare_<ID>.jpg（上：元サムネ｜英語版、下：顔・手の拡大 元｜新しい背景）。

- en_thumbs/v8/ は未採用（2026/12/12）。x_41YbagY1k は v7 の版（commit 4c0c470）が正。

## インドネシア語・タイ語（2026/12/22）
- en_thumbs/v7/<ID>_id.jpg（インドネシア語）と <ID>_th.jpg（タイ語）。確認用は en_thumbs/check_<ID>_idth.jpg（左から 英語・インドネシア語・タイ語）。
- 作成：thumbwork フォルダで `python idth_run.py ../gh_lesson/en_thumbs <ID>...`（PIL, opencv, uharfbuzz, freetype-py が要る）。言葉は v7_words_idth.py。
- 配置・色・縁取り・背景は英語の v7 版と同じ（英語版を作り直して一致を確かめてから作る）。英語版と背景が違う動画（別のコマ・STUDENT の丸など）は、英語版の画像の文字以外の部分を背景に使う。
- フォント：インドネシア語と、タイ語の中の英語だけの行（技術名）は Anton。タイ語は Noto Sans Thai の Black（wght 900）。タイ語は HarfBuzz で組んでから描く（上下の記号が正しい位置に来る）。
- 文字（縁取り込み）は端から28px以上あけ、右下（x>900 かつ y>590）にかけない。はみ出す行だけ、その行の枠を少しずつ縮めて収める（英語版より少し小さくなる行がある）。

## 5言語（en, ko, zhTW, id, th）を新しい動画で作る（gen5.py）
- 背景：automask.py で日本語の文字の大まかな範囲 → findframe2.py でカメラ合わせ → personmatch.py（EDGE=1 で輪郭の一致、人物の範囲だけを比べる）で同じ瞬間のコマ → fullbg.py。固定カメラの動画は findframe2 だけだと部屋だけ合って人物のポーズがずれるので、必ず personmatch を通す。
- 配置：v7_layout_new.py の BOX5（黄・赤・青・緑の順）と FACE（比較画像の拡大範囲）。言葉：v7_words.py（en/ko/zhTW）と v7_words_idth.py（id/th）。
- 実行（thumbwork フォルダで）：PYTHONPATH=$PWD python ../gh_lesson/thumbtool/gen5.py ../gh_lesson/en_thumbs <ID>...
- 出力：en_thumbs/v7/<ID>_<lang>.jpg、en_thumbs/check_<ID>_v7.jpg（日本語＋5言語）、en_thumbs/compare/compare_<ID>.jpg（元｜英語、顔・手の拡大）。
- 360pしかない動画（vUj_N58l9bM、zMgzDOLfdWI）は背景が少し甘い。

## 残り58本（new58.tsv、2026/12/23）
- 日本語サムネ：src/jpthumb_<ID>.jpg（i.ytimg.com の maxresdefault）。
- 文字の範囲：macOS の文字認識（ocr_boxes.swift、swiftc でビルド）で文字の枠を取り → ocrmask.py（枠を縁取りぶん広げる。OCRDIR に ocr.tsv）→ lama_batch.py（LaMa で消す、chatterbox の venv）→ clean/<ID>.png。
- 消すと人物が崩れるもの（文字が顔・体にかかる）は本編のコマが要る。
- 言葉は v7_words_idth.py の末尾（5言語まとめて）、配置は v7_layout_new.py の末尾。
