#!/bin/zsh
# 中国語吹き替え（ビリビリ用）をまとめて作る。アプリが nohup caffeinate で動かす。
# usage: run.sh <作業フォルダ> <元動画> <画面の文字の指定フォルダ or -> <書き出し先>
#  作業フォルダ/work に ja.tsv と cn_lines.txt（同じ行数）が要る。
#  途中で止まっても、同じコマンドで続きから動く（分離・置き場所・声はできている分を飛ばす）。
D=${1%/}; V=$2; TL=$3; O=${4%/}
S=${0:A:h}
DS=${DUB_SAMPLE:-$HOME/Downloads/dub_sample}
CB=$DS/chatterbox
FF=${DUB_FF:-$DS/bin/ffmpeg}; [ -x "$FF" ] || FF=${0:A:h}/../../../bin/ffmpeg
export DUB_FF=$FF DUB_OUT=$O
PY=/usr/bin/python3
# 重い作業は Mac の順番待ち（~/.claude-tools/heavy）を通して1つずつ動かす（12/16 フリーズ対策、鈴木さんOK）
HV=$HOME/.claude-tools/heavy
hv(){ local n=$1; shift; if [ -x "$HV" ]; then "$HV" "$n" "$@"; else "$@"; fi }
PYV="$HOME/Library/Application Support/動画編集/venv/bin/python"; [ -x "$PYV" ] || PYV=$PY  # 画像を扱う所はアプリの Python
W=$D/work; ST=$O/app_status.txt
mkdir -p $O
step(){ echo "$(date '+%H:%M:%S')	$1" >> $ST; echo "== $1"; }
fail(){ step "止まりました：$1"; exit 1; }
: > $ST
step "開始"
[ -f "$V" ] || fail "元動画が見つかりません"
OCR=${0:A:h}/../../../bin/ocr; [ -x "$OCR" ] || OCR=$DS/telop/ocr
# 画面の文字：指定がなければ、アプリが自分で探す（訳だけ Claude が一覧に書き込む）
if [ -z "$TL" ] || [ "$TL" = "-" ]; then
  AUTO_TL=1
  if [ ! -f $W/telop_list.tsv ]; then
    step "画面の文字を探しています（15〜30分）"
    mkdir -p $W
    "$PYV" $S/telop_auto.py scan "$V" $D $FF $OCR >> $O/telop.log 2>&1 || fail "画面の文字を探せませんでした"
    step "画面の文字が見つかりました：$(($(grep -c . $W/telop_list.tsv)-1)) 件"
  fi
fi
[ -f $W/ja.tsv ] || fail "日本語の字幕（ja.tsv）がありません"
# 訳がまだなければ、Macの中のAIで作る（Claudeを使わない。昼はメモリが空くまで待つので、ふだんは夜1時から）
if [ ! -f $W/cn_lines.txt ] || { [ -n "$AUTO_TL" ] && awk -F'\t' 'NR>1 && $4!="en" && $14==""{f=1} END{exit !f}' $W/telop_list.tsv; }; then
  step "訳を作っています（MacのAI。メモリが空くのを待つことがあります）"
  $S/cn_auto.sh $D >> $O/cn_auto.log 2>&1 || fail "訳を作れませんでした（cn_auto.log）"
  step "訳ができました：見てほしい行 $(($(grep -c . $W/review.tsv)-1)) 行（work/review.tsv）"
fi
NJ=$(grep -c . $W/ja.tsv); NC=$(grep -c . $W/cn_lines.txt)
[ $NJ -eq $NC ] || fail "日本語 $NJ 行と訳 $NC 行の数が合いません"

if [ ! -f $W/sep/no_vocals.npy ]; then
  step "声と声以外を分けています（10〜20分）"
  mkdir -p $W/sep
  $FF -loglevel error -y -i "$V" -vn -ac 2 -ar 44100 -c:a pcm_s16le $W/orig.wav || fail "音声を取り出せません"
  hv 吹き替え_声の分離 $PY $S/sep.py $W/orig.wav $W/sep || fail "声の分離に失敗しました"
fi
if [ ! -f $W/script.tsv ]; then
  step "声を置く位置を決めています"
  $PY $S/02_timing.py $D || fail "置く位置を決められません"
fi
$PY $S/cn_check.py $D > $W/cn_check.log 2>&1 && step "訳の見直し: $(tail -1 $W/cn_check.log)（くわしくは work/cn_check.tsv）"
N=$($PY -c "import re,sys;print(sum(1 for l in open(sys.argv[1],encoding='utf-8') if l.strip() and not re.fullmatch(r'（[^）]*）',l.rstrip(chr(10)).split(chr(9))[5].strip())))" $W/script.tsv)  # （演奏）だけの行は声にしないので数えない
mkdir -p $W/gen
# Mac 1台で声づくりは同時に1本だけ（ほかの声づくりが終わるまで待つ）
G=$(ls $W/gen | grep -c '^l.*\.wav$')
if [ $G -lt $N ] && pgrep -f "03_gen.py" >/dev/null; then step "ほかの動画の声づくりが終わるのを待っています"; while pgrep -f "03_gen.py" >/dev/null; do sleep 60; done; fi
for i in {1..300}; do
  G=$(ls $W/gen | grep -c '^l.*\.wav$')
  [ $G -ge $N ] && break
  step "声を作っています $G/$N 行"
  # 15行ずつ順番待ちを通す（ほかの書き出しを何時間も待たせない）
  (cd $CB && hv 吹き替え_声づくり env HF_HOME=$CB/hf PYTORCH_ENABLE_MPS_FALLBACK=1 DUB_CHUNK=15 venv/bin/python $S/03_gen.py $D) >> $W/run.log 2>&1
  sleep 5
done
G=$(ls $W/gen | grep -c '^l.*\.wav$'); [ $G -ge $N ] || fail "声が $G/$N 行で止まりました"
step "声を作り終えました $N/$N 行"
# 声を聞き取って訳と合うか確かめる（できなくても止めない）
AP=$DS/jacc/venv/bin/python
if [ -x $AP ]; then
  step "声を聞き取って確かめています"
  (export PATH=$DS/bin:$PATH; hv 吹き替え_声の点検 $AP $S/cn_asr.py $D) >> $O/asr.log 2>&1 && step "声の点検: $(tail -1 $O/asr.log)" || step "声の点検はできませんでした（asr.log）"
  $PY $S/cn_auto.py $D --step review >> $O/asr.log 2>&1
fi

step "声以外の音と新しい声を重ねています"
hv 吹き替え_合成 $PY $S/04_mix.py $D "$V" > $O/mix.log 2>&1 || fail "合成に失敗しました"

if [ -n "$AUTO_TL" ]; then
  "$PYV" $S/telop_auto.py build "$V" $D $FF >> $O/telop.log 2>&1 || fail "$(tail -1 $O/telop.log)"
  TL=$W/telop
fi
step "字幕と画面の文字を焼き込んでいます（20〜40分）"
$PY $S/srt_cards.py $O/cn.srt $O/cn_wrapped.srt || fail "字幕を分けられませんでした"
STY="FontName=Hiragino Sans GB,FontSize=17,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=1.6,Shadow=0.6,MarginV=18,MarginL=30,MarginR=30"
if [ -n "$TL" ] && [ "$TL" != "-" ]; then
  FCF=$(ls $TL/*_fc.txt 2>/dev/null | head -1); [ -n "$FCF" ] || fail "画面の文字の指定（*_fc.txt）が見つかりません"
  cp $O/cn_wrapped.srt $TL/_app_wrapped.srt
  B="drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill"
  FC=$(sed "s/\${B}/$B/g" $FCF | tr -d '\n'); FC=${FC%\[v\]}
  (cd $TL && hv 吹き替え_焼き込み $FF -loglevel error -y -i $O/cn_dub.mp4 -filter_complex "${FC},subtitles=_app_wrapped.srt:force_style='${STY}'[v]" -map '[v]' -map 0:a -c:v libx264 -crf 20 -preset medium -c:a copy -movflags +faststart $O/_new.mp4) || fail "焼き込みに失敗しました"
  rm -f $TL/_app_wrapped.srt
else
  (cd $O && hv 吹き替え_焼き込み $FF -loglevel error -y -i cn_dub.mp4 -vf "subtitles=cn_wrapped.srt:force_style='${STY}'" -c:v libx264 -crf 20 -preset medium -c:a copy -movflags +faststart _new.mp4) || fail "焼き込みに失敗しました"
fi
mv -f $O/_new.mp4 $O/cn_dub_sub.mp4

# 表紙（簡体字の4段）。背景と言葉がそろっていれば作る
ID=${D:t}; ID=${ID#*_}; TW=$DS/thumbwork
if [ ! -f $D/cn_thumb.jpg ] && [ -f $TW/clean/$ID.png ] && [ -f $W/thumb_words.txt ]; then
  step "表紙を作っています"
  TPY=$TW/venv/bin/python; [ -x $TPY ] || TPY="$PYV"
  $TPY $S/thumb_zh.py $TW $ID $W/thumb_words.txt $D/cn_thumb.jpg >> $O/thumb.log 2>&1 || step "表紙は作れませんでした（thumb.log）"
fi
step "仕上がりを確かめています"
$PY $S/check.py "$D" "$V" "$O" "$FF" "$DS/telop/ocr" > $O/check.log 2>&1 || fail "確認で問題が見つかりました（check.log）"
step "完成"
