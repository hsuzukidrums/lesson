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
# Chrome のふつうの窓（タブ1つ）で開く（12/16 鈴木さん：Macを軽くするため。専用の窓はやめた）
echo "$(date '+%H:%M:%S') 起動" >>"$LOG"
if [ -d "/Applications/Google Chrome.app" ] || [ -d "$HOME/Applications/Google Chrome.app" ]; then
  osascript >>"$LOG" 2>&1 <<'OSA'
tell application "Google Chrome"
  activate
  set found to false
  repeat with w in windows
    set i to 0
    repeat with t in tabs of w
      set i to i + 1
      if URL of t starts with "http://127.0.0.1:8765" then
        set active tab index of w to i
        set index of w to 1
        set found to true
        exit repeat
      end if
    end repeat
    if found then exit repeat
  end repeat
  if not found then
    if (count of windows) = 0 then make new window
    tell front window to make new tab with properties {URL:"http://127.0.0.1:8765/"}
  end if
end tell
OSA
else
  open http://127.0.0.1:8765/
fi
exit 0
