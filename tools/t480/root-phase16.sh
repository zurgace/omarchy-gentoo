#!/bin/bash
# omarchy-gentoo, phase 16 (root): gentoo-update 1.2.1 and omarchy-4.0.4-r10.
# - gentoo-update 1.2.1: the tray and `gentoo-update status` flag the updates
#   emerge skips over a dependency conflict (every @world run since
#   2026-10-22 skipped some and was reported as fine), and say why; the tray
#   no longer leaves a traceback in its log at each logout.
# - omarchy r10: the 2026-11-11 audit's compat-layer fixes (shims that looped
#   on a trailing option, alacritty config only where alacritty is installed).
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase16.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase16.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
user=${SUDO_USER:-t480}

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 16"

step "2/5 Update the overlay copy (gentoo-update-1.2.1, omarchy-4.0.4-r10)"
bash "$here/../sync-to-system.sh"

step "3/5 Install gentoo-update-1.2.1 and omarchy-4.0.4-r10"
emerge --ask --verbose --oneshot app-portage/gentoo-update gui-apps/omarchy

step "4/5 Restart the gentoo-update service"
# A running update is left alone by a restart (it only pauses one at shutdown).
if rc-service -q gentoo-update status; then
	rc-service gentoo-update restart
else
	echo "gentoo-update service isn't started; rc-service gentoo-update start to use it."
fi

step "5/5 Look for updates again (about a minute), then restart the tray icon"
# The service's next check would keep the 1.2.0 list for up to 12 hours.
/usr/libexec/gentoo-update/gentoo-update-root plan || echo "emerge could not calculate the update (see gentoo-update status)"
# The session's respawner starts the tray again, now 1.2.1; the pattern is
# anchored so it can only match the tray itself.
pkill -u "$user" -f '^/usr/bin/python[0-9.]* /usr/bin/gentoo-update tray$' || true
sleep 4
pgrep -u "$user" -af '^/usr/bin/python[0-9.]* /usr/bin/gentoo-update tray$' ||
	echo "The tray icon isn't running; log out and back in to start it."
echo
gentoo-update status

cat <<'EOF'

Phase 16 complete.
- The tray icon should show "Updates need attention · N skipped over a
  dependency conflict", with a notification and a "Skipped updates" submenu;
  `gentoo-update status` lists each one and why. Session 2 fixes the cause,
  and the warning clears with the check after that.
- No logout needed: the shims are read on each use. Vesktop now starts with
  each session (~/.config/hypr/autostart.lua), from the next login.
EOF
