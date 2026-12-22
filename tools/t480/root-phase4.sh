#!/bin/bash
# omarchy-gentoo, phase 4 (root): foot >= 1.26, which Omarchy's terminal themes
# need ([colors-dark] sections); Gentoo's stable foot is 1.24.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase4.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase4.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/4 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 4"

step "2/4 Update the overlay copy (omarchy-4.0.4-r3)"
bash "$here/../sync-to-system.sh"

step "3/4 Accept foot from ~amd64 (Omarchy's themes need >= 1.26; stable is 1.24)"
keywords=/etc/portage/package.accept_keywords/omarchy-gentoo
grep -qx 'gui-apps/foot ~amd64' "$keywords" || echo 'gui-apps/foot ~amd64' >>"$keywords"

step "4/4 Upgrade foot and install omarchy-4.0.4-r3"
emerge --ask --verbose --oneshot gui-apps/foot gui-apps/omarchy

cat <<'EOF'

Phase 4 complete. New foot windows (Super+Return) pick up the fix; close any open ones.
Reboot when convenient to get Omarchy's login screen (from phase 3).
EOF
