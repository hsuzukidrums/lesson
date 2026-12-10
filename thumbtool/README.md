# 外国語サムネの作り方（YouTube 言語別サムネ）
- 元：今の日本語サムネ（~/Downloads/jpthumb_<ID>.jpg）。日本語の文字を消して（OpenCV inpaint か、本編の同じ場面のコマで置き換え）、同じ位置・同じ色・同じ縁取り（白い太縁＋外側に細い黒線＋軽い影）で各言語の文字を置く。
- 言語とフォント：en=Anton（大）/Montserrat Black（小）、es=同じ、ko=Black Han Sans、zh-TW=Noto Sans TC Black（繁体字、台湾表記：バークリー=柏克萊）。google/fonts から取得。
- 右下の再生時間の場所には文字を置かない。人物の顔・手元にかぶせない。AIっぽい色にしない（元の色のまま）。
- 出力：en_thumbs/<ID>_<lang>.jpg（lang = en, ko, zhTW, es）1280x720 JPEG q92。
- mk.py は文字の配置の参考実装（example_motive.json）。
