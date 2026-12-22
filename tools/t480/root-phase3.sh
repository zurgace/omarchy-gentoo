#!/bin/bash
# omarchy-gentoo, phase 3 (root): make apps launch from the Omarchy shell, keep
# logs for troubleshooting, and turn Omarchy's login screen back on.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase3.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase3.log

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
	--description "before omarchy-gentoo phase 3"

step "2/5 Update the overlay copy (omarchy-4.0.4-r2)"
bash "$here/../sync-to-system.sh"

step "3/5 Install omarchy-4.0.4-r2: apps-menu PATH fix, session and login-screen logs"
emerge --ask --verbose --oneshot gui-apps/omarchy

step "4/5 Accept SDDM's pending config update (only adds DisplayServer=x11, which 10-omarchy.conf overrides)"
if [[ -f /etc/sddm.conf.d/._cfg0000_01gentoo.conf ]]; then
	mv -f /etc/sddm.conf.d/._cfg0000_01gentoo.conf /etc/sddm.conf.d/01gentoo.conf
fi

step "5/5 Turn Omarchy's login screen back on, from the next boot"
install -m 0644 /usr/share/omarchy-openrc/sddm/10-omarchy.conf /etc/sddm.conf.d/10-omarchy.conf

cat <<'EOF'

Phase 3 complete. Reboot to get the login screen (SDDM only reads its config when it starts).
Expect a few seconds of black screen while the login screen starts, and again after
the password while the session and the Omarchy shell start. Roughly how long each
black stretch lasts is useful to know.

If the login screen does not come up: Ctrl+Alt+F3, log in, then run
  sudo rm /etc/sddm.conf.d/10-omarchy.conf && sudo reboot
Logs: /var/tmp/omarchy-sddm-greeter.log (login screen), ~/.local/state/omarchy-openrc/ (session)
EOF
