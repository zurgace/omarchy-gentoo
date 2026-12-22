#!/bin/bash
# omarchy-gentoo, phase 31 (root): quieter background helpers, and a clean-up.
# - omarchy-4.6.1-r3: the helper that keeps the sleep lock, bt-agent and the
#   update tray running waits for them instead of checking every 2 seconds.
# - Removes sys-block/io-scheduler-udev-rules: Omarchy's own rule (kyber) runs
#   after it and wins, so it changes nothing.
# - Deletes downloaded sources that no installed package needs (4.4 GB on
#   2026-12-22, old Omarchy versions among them).
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase31.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase31.log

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

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 31"

step "2/5 Update the overlay copy"
bash "$here/../sync-to-system.sh"

step "3/5 Install omarchy-4.6.1-r3"
# The merge rewrites Omarchy's Hyprland config files: hold auto-reload off.
"$guard" pause
trap '"$guard" resume' EXIT
emerge --ask --verbose --oneshot --update gui-apps/omarchy
"$guard" resume
trap - EXIT

step "4/5 Remove io-scheduler-udev-rules (asks first)"
if qlist -Iq sys-block/io-scheduler-udev-rules >/dev/null; then
	emerge --ask --depclean sys-block/io-scheduler-udev-rules || echo "(left installed)"
fi

step "5/5 Delete old downloaded sources, then check"
eclean-dist --deep --fetch-restricted
du -sh /var/cache/distfiles
qlist -Iv gui-apps/omarchy
grep -q waitpid /usr/libexec/omarchy-openrc/omarchy-openrc-respawn && echo "waiting helper: installed"
grep -H . /sys/block/{nvme*,sd*}/queue/scheduler 2>/dev/null || true

echo
echo "Phase 31 complete. Restart the laptop when it suits you: the new helpers start with it."
