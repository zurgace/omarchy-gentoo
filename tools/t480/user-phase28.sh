#!/bin/bash
# omarchy-gentoo, phase 28 (you, not root): after root-phase28.sh installed Omarchy 4.6.1.
# - Runs the 4 of 4.6's 217 new migrations that apply to this install:
#     1793179949 keep your own touchpad gestures over 4.6's new defaults
#     1793461630 move monitor workspace/scaling state into ~/.local/state/omarchy/monitors
#     1793467369 upgrade ~/.config/hypr/monitors.lua for 4.6's monitor panel (backup kept)
#     1795967957 GTK header bars: no close button, if the layout is GNOME's default
#   and marks the rest done (pacman, systemd, Limine/Plymouth/greetd, the dock,
#   agents/local models, titlebars, Chromium, other hardware; and 1794495065,
#   which adds omarchy-browser.desktop: you declined Omarchy's browser routing).
# - Reloads Hyprland and restarts the Omarchy shell, then checks both.
#
#   bash ~/src/omarchy-gentoo/tools/t480/user-phase28.sh

set -euo pipefail
trap 'printf "\n\033[1;31m==> Stopped at line %s: %s\033[0m\n" "$LINENO" "$BASH_COMMAND" >&2' ERR

((EUID != 0)) || { echo "Run as yourself, not root." >&2; exit 1; }
export OMARCHY_PATH=/usr/share/omarchy
# Upstream's version file still says 4.0.0.alpha, and omarchy-version asks pacman.
[[ $(qlist -Iv gui-apps/omarchy) == gui-apps/omarchy-4.6.1 ]] || { echo "Omarchy 4.6.1 isn't installed: run root-phase28.sh first." >&2; exit 1; }
[[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] || { echo "Run this inside the Omarchy session (a foot terminal)." >&2; exit 1; }

done_dir=$HOME/.local/state/omarchy/migrations
mkdir -p "$done_dir"

for m in 1793179949 1793461630 1793467369 1795967957; do
	if [[ -e $done_dir/$m.sh ]]; then
		echo "already done: $m"
		continue
	fi
	echo "==> migration $m"
	bash "$OMARCHY_PATH/migrations/$m.sh"
	touch "$done_dir/$m.sh"
done

n=0
for f in "$OMARCHY_PATH"/migrations/*.sh; do
	[[ -e $done_dir/${f##*/} ]] && continue
	touch "$done_dir/${f##*/}"
	((++n))
done
echo "marked $n other migrations as done"

echo "==> reload Hyprland, restart the shell"
hyprctl reload >/dev/null
sleep 1
errors=$(hyprctl configerrors)
[[ -z ${errors//[[:space:]]/} ]] && echo "Hyprland config: no errors" || printf 'Hyprland config errors:\n%s\n' "$errors"
echo "key bindings: $(hyprctl binds -j | jq length)"
omarchy-restart-shell
sleep 4
pgrep -u "$UID" -f "quickshell.*omarchy/shell" >/dev/null && echo "Omarchy shell: running" || echo "Omarchy shell: NOT running (see ~/.local/state/omarchy-openrc/session.log)"
echo
echo "Done. Check: the bar (both battery icons), Super+Space menu, lock preview (omarchy-shell lock preview),"
echo "screensaver (omarchy-launch-screensaver force; any key ends it)."
