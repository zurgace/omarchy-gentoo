#!/bin/bash
# omarchy-gentoo, phase 19 (root): Omarchy 4.0.6 and xdg-terminal-exec 0.14.4.
# - omarchy-4.0.6 (from 4.0.4-r10): upstream's 4.0.5 and 4.0.6 fixes (lock
#   state read afresh before suspend, no stealing another shell's lock, bar
#   startup stall and restart race, Qt 6.12 colors, calendar month grid, ...)
#   with the four Gentoo patches carried over. Its 14 new migrations don't
#   apply here and are already marked done; links keep opening as before.
# - xdg-terminal-exec 0.14.4: double-forks its cache write.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase19.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase19.log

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
	--description "before omarchy-gentoo phase 19"

step "2/3 Update the overlay copy (omarchy-4.0.6, xdg-terminal-exec-0.14.4)"
bash "$here/../sync-to-system.sh"

step "3/3 Install omarchy-4.0.6 and xdg-terminal-exec-0.14.4 (fetches 125 MB from GitHub)"
emerge --ask --verbose --oneshot gui-apps/omarchy x11-misc/xdg-terminal-exec

cat <<'EOF'

Phase 19 complete. No logout needed: Claude restarts the shell next
(omarchy-restart-shell) and checks the bar, the lock screen, the menus and
both battery widgets.
EOF
