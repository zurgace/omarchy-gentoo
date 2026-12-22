#!/bin/bash
# omarchy-gentoo, phase 7 (root): gentoo-update, a cachy-update-style updater
# with a tray icon and compiles that can be paused and resumed, also across a
# shutdown (app-portage/gentoo-update, omarchy-4.0.4-r6).
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase7.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase7.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 7"

step "2/5 Update the overlay copy (gentoo-update-1.0.0, omarchy-4.0.4-r6)"
bash "$here/../sync-to-system.sh"

step "3/5 Install gentoo-update and omarchy-4.0.4-r6"
# omarchy-r6 depends on gentoo-update, so both stay installed for depclean.
emerge --ask --verbose --oneshot gui-apps/omarchy

step "4/5 Check the sudo rule gentoo-update installed"
# Only this file: visudo -c fails on any file in sudoers.d it doesn't like
# (e.g. one made with mode 0640), which would stop the script here.
visudo -c -f /etc/sudoers.d/gentoo-update

step "5/5 Pause a running update at shutdown (OpenRC service, default runlevel)"
rc-update add gentoo-update default
rc-service gentoo-update start

cat <<'EOF'

Phase 7 complete.
- Tray icon: starts with your next Omarchy session. To start it now, run as
  yourself (not root):  setsid -f gentoo-update tray
  On first start it pins itself in the bar's tray, so it is always visible;
  unpin it from the tray's manage menu if you'd rather it sat in the drawer.
- Update window: click the icon, pick Update > Omarchy in the menu, or run
  gentoo-update in a terminal. Ctrl+C in the window pauses the update; so
  does shutting down. Resume it from the icon, even after a reboot.
- The first background check runs a minute after the tray starts and syncs
  (the repositories were last synced on Oct 4); after that it syncs at most
  once a day.
EOF
