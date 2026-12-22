#!/bin/bash
# omarchy-gentoo, phase 14 (root): gentoo-update 1.2.0. When emerge can't
# calculate the update, the window works out the package.use lines that fix it
# and offers to add them; the service checks again soon after /etc/portage
# changes, so a bad edit shows in the tray at once.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase14.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase14.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/3 Update the overlay copy (gentoo-update-1.2.0)"
bash "$here/../sync-to-system.sh"

step "2/3 Install gentoo-update-1.2.0"
emerge --ask --verbose --oneshot app-portage/gentoo-update

step "3/3 Restart the service, which checks for updates in the background"
# A running update is left alone by a restart (it only pauses one at shutdown).
if rc-service -q gentoo-update status; then
	rc-service gentoo-update restart
else
	echo "gentoo-update service isn't started; rc-service gentoo-update start to use it."
fi

echo
echo "Phase 14 complete."
