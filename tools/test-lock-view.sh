#!/bin/bash
# Check the lock screen's view without locking the session: render it in an
# offscreen Quickshell through the states the lock service puts it in, compare
# it with the SDDM login page, and save screenshots of both.
#
#   tools/test-lock-view.sh [omarchy shell dir] [sddm theme dir]
#
# Defaults to the installed /usr/share/omarchy/shell and the omarchy SDDM theme.

set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
shell_dir=${1:-/usr/share/omarchy/shell}
theme_dir=${2:-/usr/share/sddm/themes/omarchy}
out=$(mktemp -d "${TMPDIR:-/tmp}/omarchy-lock-view.XXXXXX")

mkdir -p "$out/home"
LOCK_VIEW="file://$shell_dir/plugins/lock/LockView.qml" \
SDDM_MAIN="file://$theme_dir/Main.qml" \
OUT_DIR="$out" \
HOME="$out/home" \
XDG_CONFIG_HOME="$out/home/.config" \
XDG_CACHE_HOME="$out/home/.cache" \
XDG_STATE_HOME="$out/home/.local/state" \
QT_QPA_PLATFORM=offscreen \
QT_QUICK_BACKEND=software \
	timeout 60 quickshell -p "$here/test-lock-view" --no-color >"$out/quickshell.log" 2>&1 || true

sed -n '/^ok \|^FAIL \|^RESULT /p' "$out/quickshell.log" | sed 's/^/  /'
status=0
grep -q '^RESULT PASS' "$out/quickshell.log" || status=1

if [[ -f $out/sddm.png && -f $out/lock.png ]] && cmp -s "$out/sddm.png" "$out/lock.png"; then
	echo "  ok   lock screen renders identically to the login screen"
else
	echo "  FAIL lock screen and login screen renders differ (or one is missing)"
	status=1
fi

echo "Screenshots and log: $out"
exit "$status"
