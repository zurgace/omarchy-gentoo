#!/bin/bash
# Check the bar's battery widgets without touching the running shell: render
# them in an offscreen Quickshell against the live UPower devices and save
# screenshots (the icons, each battery's popup, a vertical bar).
#
#   tools/test-power-icons.sh [omarchy shell dir]
#
# Defaults to the installed /usr/share/omarchy/shell.

set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
shell_dir=${1:-/usr/share/omarchy/shell}
out=$(mktemp -d "${TMPDIR:-/tmp}/omarchy-power-icons.XXXXXX")

# qs.* imports resolve against the config's own folder, so the test config
# runs from a copy of the shell, with a stand-in for the layer-shell popup.
cp -a "$shell_dir" "$out/shell"
cp "$here/test-power-icons/shell.qml" "$out/shell/test-power-icons.qml"
cp "$here/test-power-icons/KeyboardPanel.qml" "$out/shell/Ui/KeyboardPanel.qml"
mkdir -p "$out/home"
# The popup runs omarchy-battery-status: take the one beside the shell, and the
# translations (Omarchy 4.5) from the same tree.
PATH="$(cd "$shell_dir/../bin" && pwd):$PATH" \
OMARCHY_PATH="$(cd "$shell_dir/.." && pwd)" \
OUT_DIR="$out" \
HOME="$out/home" \
XDG_CONFIG_HOME="$out/home/.config" \
XDG_CACHE_HOME="$out/home/.cache" \
XDG_STATE_HOME="$out/home/.local/state" \
QT_QPA_PLATFORM=offscreen \
QT_QUICK_BACKEND=software \
	timeout 60 quickshell -p "$out/shell/test-power-icons.qml" --no-color >"$out/quickshell.log" 2>&1 || true

sed -n '/^ok \|^FAIL \|^RESULT /p' "$out/quickshell.log" | sed 's/^/  /'
echo "Screenshots and log: $out"
grep -q '^RESULT PASS' "$out/quickshell.log"
