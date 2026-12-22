#!/bin/bash
# omarchy-gentoo, phase 26 (root): GENTOO as the screensaver's default text.
# - omarchy-4.5.0-r3 installs files/gentoo-wordmark.txt (tools/
#   gen-gentoo-wordmark.py, the login screen's wordmark in half blocks) as
#   /usr/share/omarchy/logo.txt, in place of OMARCHY. The first login seeds
#   ~/.config/omarchy/branding/screensaver.txt from it, the screensaver's Reset
#   copies it again (Appearance > Branding > Screensaver > Restore Default),
#   and Omarchy's floating terminals print it on top.
#   Nothing else in the package changes (its image was compared with r2's).
# - Your own screensaver.txt already shows GENTOO (set 2026-12-10, the old one
#   kept as screensaver.txt.omarchy); this makes it the default too.
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase26.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase26.log

set -euo pipefail
# set -e stops without a word; say where, and that the rest didn't run.
trap 'rc=$?; printf "\n\033[1;31m==> Stopped at line %s (exit %s): %s\033[0m\n    The steps after it did not run (exit 130: you answered No). Fix the cause, then run this script again.\n" "$LINENO" "$rc" "$BASH_COMMAND" >&2' ERR

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
user=$(id -nu "${PKEXEC_UID:-${SUDO_UID:-1000}}")
home=$(getent passwd "$user" | cut -d: -f6)
guard=/usr/share/omarchy/bin/omarchy-hyprland-reload-guard
wordmark=/var/db/repos/omarchy-gentoo/gui-apps/omarchy/files/gentoo-wordmark.txt

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

# The guard's own test: the session's compositor runs a binary that an update
# has since replaced (the kernel reports it deleted).
hyprland_replaced() {
	local pid
	for pid in $(pgrep -u "$user" -x Hyprland || true); do
		[[ $(readlink "/proc/$pid/exe" 2>/dev/null) == *" (deleted)" ]] && return 0
	done
	return 1
}

step "1/4 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 26"

step "2/4 Update the overlay copy (omarchy-4.5.0-r3)"
bash "$here/../sync-to-system.sh"

step "3/4 Install omarchy-4.5.0-r3"
# The merge rewrites Omarchy's Hyprland config files, so the guard holds
# Hyprland's auto-reload off while it runs.
"$guard" pause
trap '"$guard" resume' EXIT
# --update: a re-run finds r3 installed and merges nothing (not --noreplace:
# installed r2 would satisfy the unversioned atom and r3 would be skipped).
emerge --ask --verbose --oneshot --update gui-apps/omarchy
"$guard" resume
trap - EXIT

step "4/4 Checks"
qlist -Iv gui-apps/omarchy
if cmp -s /usr/share/omarchy/logo.txt "$wordmark"; then
	echo "/usr/share/omarchy/logo.txt: GENTOO"
else
	echo "/usr/share/omarchy/logo.txt is not the GENTOO wordmark: is omarchy-4.5.0-r3 installed?"
fi
cat /usr/share/omarchy/logo.txt
if cmp -s "$home/.config/omarchy/branding/screensaver.txt" /usr/share/omarchy/logo.txt; then
	echo "Your screensaver text: GENTOO, the same as the default"
else
	echo "Your screensaver text differs from the default; Appearance > Branding > Screensaver > Restore Default (omarchy-branding-screensaver reset) sets GENTOO."
fi

cat <<'EOF2'

Phase 26 complete.
- Nothing to restart: the screensaver reads its text each time it starts.
- To see it now: omarchy-launch-screensaver force (any key ends it).
EOF2
if hyprland_replaced; then
	cat <<'EOF3'
- Hyprland was rebuilt by an update since you logged in, and this session
  still runs the copy it started with. For that case the reload guard leaves
  Hyprland's config auto-reload off and config errors hidden (on purpose):
  log out and back in to restore both. Until then, edits to your Hyprland
  config apply when something reloads it (a theme change, a toggle).
EOF3
fi
