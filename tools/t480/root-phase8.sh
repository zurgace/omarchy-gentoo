#!/bin/bash
# omarchy-gentoo, phase 8 (root): gentoo-update-1.0.1. In 1.0.0 an update
# started from the tray or the update window never ran: the background job
# inherited sudo's SUDO_USER, took that as being run by hand, and refused, so
# the update showed as "paused by an error". 1.0.1 starts it with a clean
# environment, says why in the window if it ever fails to start, and stops
# there instead of going on to the post-update steps.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase8.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase8.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/3 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 8"

step "2/3 Update the overlay copy (gentoo-update-1.0.1)"
bash "$here/../sync-to-system.sh"

step "3/3 Install gentoo-update-1.0.1"
emerge --ask --verbose --oneshot app-portage/gentoo-update

cat <<'EOF'

Phase 8 complete.
- The update that failed to start is still waiting, paused, with nothing done
  yet. Click the tray icon (or run gentoo-update) and answer Y to "Resume it
  now?"; or discard it there and start over with a fresh sync.
- The tray icon itself picks up 1.0.1 at your next login (it only changes
  how it tidies up after the window closes).
EOF
