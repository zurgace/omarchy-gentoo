#!/bin/bash
# omarchy-gentoo, phase 29 (root): gui-apps/omarchy-4.6.1-r1, Super+Return fix.
# - 4.6 launches terminals with `uwsm-app -p OOMPolicy=continue -- ...`; the
#   OpenRC uwsm-app shim did not know -p and tried to run "OOMPolicy=continue",
#   so Super+Return (and floating terminals, agent resume) opened nothing.
#   The shim now skips -p and its value. Takes effect at once, no reload.
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase29.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase29.log

set -euo pipefail
trap 'rc=$?; printf "\n\033[1;31m==> Stopped at line %s (exit %s): %s\033[0m\n    The steps after it did not run (exit 130: you answered No). Fix the cause, then run this script again.\n" "$LINENO" "$rc" "$BASH_COMMAND" >&2' ERR

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
guard=/usr/share/omarchy/bin/omarchy-hyprland-reload-guard

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/4 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 29"

step "2/4 Update the overlay copy"
bash "$here/../sync-to-system.sh"

step "3/4 Install omarchy-4.6.1-r1"
# The merge rewrites Omarchy's Hyprland config files: hold auto-reload off.
"$guard" pause
trap '"$guard" resume' EXIT
emerge --ask --verbose --oneshot --update gui-apps/omarchy
"$guard" resume
trap - EXIT

step "4/4 Check"
qlist -Iv gui-apps/omarchy
grep -q -- '-d | -p)' /usr/libexec/omarchy-openrc/shims/uwsm-app && echo "uwsm-app shim: knows -p"

echo
echo "Phase 29 complete. Press Super+Return: a terminal should open."
