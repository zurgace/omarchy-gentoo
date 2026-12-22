#!/bin/bash
# omarchy-gentoo, phase 6 (root): GENTOO on the login screen, and a lock screen
# that matches it (omarchy-4.0.4-r5).
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase6.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase6.log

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
	--description "before omarchy-gentoo phase 6"

step "2/3 Update the overlay copy (omarchy-4.0.4-r5)"
bash "$here/../sync-to-system.sh"

step "3/3 Install omarchy-4.0.4-r5: GENTOO login screen, matching lock screen"
emerge --ask --verbose --oneshot gui-apps/omarchy

cat <<'EOF'

Phase 6 complete.
- Lock screen: run omarchy-restart-shell (as yourself, not root); the running
  shell keeps the old lock screen until it restarts.
  Preview without locking: omarchy-shell lock preview (click to close).
- Login screen: shows GENTOO from the next logout or reboot.
EOF
