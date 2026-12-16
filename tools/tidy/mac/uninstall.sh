#!/bin/bash
# Mac の整理係を外す
launchctl bootout "gui/$(id -u)/com.hsuzuki.tidy" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/com.hsuzuki.tidy.plist"
rm -rf "$HOME/Applications/整理係.app"
echo "外しました"
