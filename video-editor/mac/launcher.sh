#!/bin/bash
# 動画編集アプリの起動。初回だけ必要な道具をこのMacの中に用意する(数分)。
D="$(cd "$(dirname "$0")/../../.." && pwd)"
SUP="$HOME/Library/Application Support/動画編集"
V="$SUP/venv"
LOG="$SUP/起動の記録.txt"
mkdir -p "$SUP"
export VE_BIN="$D/bin"
export PATH="$D/bin:$PATH"
export UV_PYTHON_INSTALL_DIR="$SUP/python"
export UV_CACHE_DIR="$SUP/cache"
xattr -dr com.apple.quarantine "$D/bin" 2>/dev/null
chmod +x "$D/bin/"* 2>/dev/null
DEPS=3   # 道具を足したら数字を上げる
if [ "$(cat "$V/.ok" 2>/dev/null)" != "$DEPS" ]; then
  osascript -e 'display notification "初回の準備をしています（5分ほど）。終わると画面が開きます。" with title "動画編集"'
  {
    { [ -x "$V/bin/python" ] || "$D/bin/uv" venv --python 3.11 "$V"; } &&
    "$D/bin/uv" pip install --python "$V/bin/python" numpy pillow faster-whisper budoux pywebview && echo "$DEPS" > "$V/.ok"
  } >"$LOG" 2>&1
  if [ "$(cat "$V/.ok" 2>/dev/null)" != "$DEPS" ]; then
    osascript -e 'display dialog "初回の準備がうまくいきませんでした。ネットにつながっているか確かめて、もう一度開いてください。" buttons {"OK"} with title "動画編集"'
    exit 1
  fi
fi
# Final Cut で題名・字幕の文字を同じ書体で出すため、書体を入れておく
for f in "$D/app/assets/fonts/"*.ttf; do [ -f "$HOME/Library/Fonts/$(basename "$f")" ] || cp "$f" "$HOME/Library/Fonts/" 2>/dev/null; done
up(){ curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/api/env; }
# サーバー（作業を受け持つ部分）は裏で動かし続ける。窓を閉じても止まらない
if ! up; then
  VE_NO_BROWSER=1 nohup "$V/bin/python" "$D/app/server.py" >>"$LOG" 2>&1 </dev/null &
  disown
  for i in {1..40}; do up && break; sleep 0.5; done
fi
# 独立した窓で開く（窓の道具が使えないときだけブラウザで開く）
echo "$(date '+%H:%M:%S') 起動" >>"$LOG"
if "$V/bin/python" -c "import webview" >>"$LOG" 2>&1; then
  exec "$V/bin/python" "$D/app/window.py" >>"$LOG" 2>&1
fi
open http://127.0.0.1:8765/
sleep 3
exit 0
