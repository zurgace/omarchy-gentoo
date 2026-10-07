#!/bin/bash
# Render gentoo-update's live tray icon offscreen through Quickshell's tray
# client, as Omarchy's bar would draw it.
#   tools/test-gentoo-update-tray.sh <out dir> [shot name] [icon size]
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
out=${1:?out dir}; mkdir -p "$out/home"
OUT_DIR="$out" SHOT="${2:-tray}" ICON_SIZE="${3:-12}" HOME="$out/home" XDG_CONFIG_HOME="$out/home/.config" \
XDG_CACHE_HOME="$out/home/.cache" XDG_STATE_HOME="$out/home/.local/state" \
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
	timeout 30 quickshell -p "$here/test-gentoo-update-tray" --no-color 2>&1 | sed -n 's/.*\(icon \|tooltip \|status \|FAIL\)/\1/p'
