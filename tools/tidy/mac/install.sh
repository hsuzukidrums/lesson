#!/bin/bash
# Mac の整理係を入れる（1回だけ）。毎日 4:30 に自動で動く（Macが寝ていたら起きた後に動く）。
# 使い方: bash install.sh   （このフォルダの中で）
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/整理係.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$HOME/Library/LaunchAgents"
cp "$HERE/../mac_tidy.py" "$APP/Contents/Resources/mac_tidy.py"
cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>CFBundleName</key><string>整理係</string>
 <key>CFBundleDisplayName</key><string>整理係</string>
 <key>CFBundleIdentifier</key><string>com.hsuzuki.tidy</string>
 <key>CFBundleExecutable</key><string>tidy</string>
 <key>CFBundlePackageType</key><string>APPL</string>
 <key>CFBundleVersion</key><string>1</string>
 <key>LSUIElement</key><true/>
 <key>NSDesktopFolderUsageDescription</key><string>デスクトップの「クロード」フォルダのいらないファイルを片付けるためです。</string>
 <key>NSDownloadsFolderUsageDescription</key><string>ダウンロードフォルダのいらないファイルを片付けるためです。</string>
</dict></plist>
PL
cat > "$APP/Contents/MacOS/tidy" <<'SH'
#!/bin/bash
R="$(cd "$(dirname "$0")/../Resources" && pwd)"
PY=/usr/bin/python3; [ -x /opt/homebrew/bin/python3 ] && PY=/opt/homebrew/bin/python3
"$PY" "$R/mac_tidy.py" "$@" >> "$HOME/Library/Logs/整理係.log" 2>&1
SH
chmod +x "$APP/Contents/MacOS/tidy"
codesign --force --deep -s - "$APP" 2>/dev/null || true
PLIST="$HOME/Library/LaunchAgents/com.hsuzuki.tidy.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>Label</key><string>com.hsuzuki.tidy</string>
 <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-g</string><string>-a</string><string>$APP</string></array>
 <key>StartCalendarInterval</key><dict><key>Hour</key><integer>4</integer><key>Minute</key><integer>30</integer></dict>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.hsuzuki.tidy" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "入れました: $APP（毎日4:30）。ログ: ~/Desktop/クロード/整理ログ/"
