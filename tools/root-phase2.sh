#!/bin/bash
# omarchy-gentoo, phase 2 (root): fixes found on the first Omarchy login,
# Omarchy's login screen, battery care, and removal of the pre-Omarchy tools.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/root-phase2.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase2.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/7 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 2"

step "2/7 Update the overlay copy (omarchy-4.0.4-r1, notification-daemon virtual)"
bash "$here/sync-to-system.sh"

step "3/7 USE flags: setpriv for clipboard history, xkbcli for keyboard layouts"
use_file=/etc/portage/package.use/omarchy
if ! grep -q '^sys-apps/util-linux caps$' "$use_file"; then
	cat >>"$use_file" <<'EOF'
# Omarchy's shell runs wl-paste under setpriv (clipboard history) and lists
# keyboard layouts with xkbcli.
sys-apps/util-linux caps
x11-libs/libxkbcommon tools
EOF
fi

step "4/7 Rebuild util-linux and libxkbcommon; update Omarchy and the notification virtual"
emerge --ask --verbose --oneshot sys-apps/util-linux x11-libs/libxkbcommon \
	virtual/notification-daemon gui-apps/omarchy

step "5/7 Battery care: charge both batteries from 75% up to 80%"
cat >/etc/tlp.d/50-omarchy-gentoo.conf <<'EOF'
# omarchy-gentoo: battery care for a mostly plugged-in T480.
# For one full charge before a trip: sudo tlp fullcharge
START_CHARGE_THRESH_BAT0=75
STOP_CHARGE_THRESH_BAT0=80
START_CHARGE_THRESH_BAT1=75
STOP_CHARGE_THRESH_BAT1=80
EOF
tlp start

step "6/7 Omarchy login screen (SDDM's Wayland greeter on Hyprland), from the next login"
install -m 0644 /usr/share/omarchy-openrc/sddm/10-omarchy.conf /etc/sddm.conf.d/10-omarchy.conf

step "7/7 Remove the pre-Omarchy desktop tools and whatever only they needed"
emerge --deselect gui-apps/waybar gui-apps/mako gui-apps/wofi gui-apps/hyprpaper \
	gui-apps/hypridle gui-apps/hyprlock net-wireless/blueman gui-apps/kanshi
emerge --ask --depclean

cat <<'EOF'

Phase 2 complete. Log out (Super+Escape > Log out) to get Omarchy's login screen.
If it does not come up: Ctrl+Alt+F3, log in, then run
  sudo rm /etc/sddm.conf.d/10-omarchy.conf && sudo rc-service display-manager restart
EOF
