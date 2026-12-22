#!/bin/bash
# omarchy-gentoo, phase 13 (root): each battery gets its own bar widget, with
# its own icon, open mark and popup (omarchy-4.0.4-r9).
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase13.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase13.log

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
	--description "before omarchy-gentoo phase 13"

step "2/3 Update the overlay copy (omarchy-4.0.4-r9)"
bash "$here/../sync-to-system.sh"

step "3/3 Install omarchy-4.0.4-r9: a bar widget per battery"
emerge --ask --verbose --oneshot gui-apps/omarchy

cat <<'EOF'

Phase 13 complete.
- Run omarchy-restart-shell (as yourself, not root) to load the new widgets.
  The internal battery's icon is omarchy.power, the removable one's is
  omarchy.power-2 (already in ~/.config/omarchy/shell.json).
- Super+Ctrl+Alt+B (battery notification) reports both batteries together.
- Check without the bar: tools/test-power-icons.sh
EOF
