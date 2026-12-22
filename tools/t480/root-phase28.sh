#!/bin/bash
# omarchy-gentoo, phase 28 (root): Omarchy 4.6.1.
# - gui-apps/omarchy-4.6.1: the five patches redone for 4.6 (autostart without
#   4.6's prewarmed hidden browser; menu: 39 rows hidden, incl. 4.6's Arch
#   factory reset; GENTOO lock page; two battery widgets merged with 4.6's new
#   charge-limit switches; lean: no dock). 4.6 dropped SDDM for greetd; this
#   install keeps SDDM with 4.5.0's theme, carried in the overlay.
#   systemctl shim: "Reboot to BIOS" now really opens the firmware setup.
# - New dependencies, split out of Omarchy in 4.6: app-misc/omarchy-screensaver
#   (Rust, compiled here, a few minutes; it replaces foot + ttfx) and
#   x11-themes/omarchy-themes-backgrounds (the themes' wallpapers, 83 MB).
# - Offers to depclean app-misc/ttfx, which nothing needs any more.
# Afterwards, as yourself (not sudo): bash ~/src/omarchy-gentoo/tools/t480/user-phase28.sh
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase28.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase28.log

set -euo pipefail
trap 'rc=$?; printf "\n\033[1;31m==> Stopped at line %s (exit %s): %s\033[0m\n    The steps after it did not run (exit 130: you answered No). Fix the cause, then run this script again.\n" "$LINENO" "$rc" "$BASH_COMMAND" >&2' ERR

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
user=$(id -nu "${PKEXEC_UID:-${SUDO_UID:-1000}}")
home=$(getent passwd "$user" | cut -d: -f6)
guard=/usr/share/omarchy/bin/omarchy-hyprland-reload-guard

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 28 (Omarchy 4.6.1)"

step "2/5 Update the overlay copy"
bash "$here/../sync-to-system.sh"

step "3/5 Install omarchy-4.6.1 (+ omarchy-screensaver, omarchy-themes-backgrounds)"
# The merge rewrites Omarchy's Hyprland config files, so the guard holds
# Hyprland's auto-reload off while it runs (the 4.5 guard, still installed).
"$guard" pause
trap '"$guard" resume' EXIT
emerge --ask --verbose --oneshot --update gui-apps/omarchy
"$guard" resume
trap - EXIT

step "4/5 Remove what nothing needs any more (ttfx; asks first)"
emerge --ask --depclean || echo "(depclean skipped)"

step "5/5 Checks"
qlist -Iv gui-apps/omarchy app-misc/omarchy-screensaver x11-themes/omarchy-themes-backgrounds
[[ -x /usr/lib/omarchy-screensaver/omarchy-screensaver ]] && echo "screensaver binary: ok"
echo "theme wallpapers: $(find /usr/share/omarchy/themes -path '*/backgrounds/*' -type f | wc -l) files"
ls /usr/share/omarchy/shell/plugins/lock/assets/ | tr '\n' ' '; echo
runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$(id -u "$user")" Hyprland --verify-config -c "$home/.config/hypr/hyprland.lua" 2>&1 | tail -1 || true

cat <<'EOF'

Phase 28 complete. Now, as yourself (no sudo), in this terminal:
  bash ~/src/omarchy-gentoo/tools/t480/user-phase28.sh
It runs the 4 migrations that apply here, marks the other 213 as done, reloads
Hyprland and restarts the Omarchy shell. Rollback: the snapshot from step 1.
EOF
