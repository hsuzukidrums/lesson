#!/bin/zsh
# 中国語の訳をMacのAIだけで作る。メモリが空くのを順番待ちの外で待ち、途中で足りなくなったら手放して、続きからやり直す
# usage: cn_auto.sh <作業フォルダ>
S=${0:A:h}; H=${DUB_SAMPLE:-$HOME/Downloads/dub_sample}; n=0
while :; do
  $H/mem_gate.sh 9 && $H/ssd_wait.sh && $H/mt/serve.sh || exit 1; sleep 3
  ~/.claude-tools/heavy 中国語の訳 nice -n 10 /usr/bin/python3 $S/cn_auto.py "$1"; r=$?
  [ $r -eq 75 ] || exit $r
  n=$((n+1)); [ $n -gt 48 ] && exit 1; sleep 300
done
