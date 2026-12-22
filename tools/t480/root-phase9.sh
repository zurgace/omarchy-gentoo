#!/bin/bash
# omarchy-gentoo, phase 9 (root): no more passwordless sudo.
# - gentoo-update-1.1.0: the update window asks for your password (sudo)
#   instead of running the root helper through a NOPASSWD rule; Portage
#   removes /etc/sudoers.d/gentoo-update. The gentoo-update OpenRC service
#   becomes a daemon that checks for updates in the background and takes the
#   tray's "check now" and "pause", which need no password (they can't
#   change what is installed).
# - Removes /etc/sudoers.d/wheel-nopasswd (%wheel ALL=(ALL:ALL) NOPASSWD: ALL),
#   so sudo asks for your password again, as wheel's rule in /etc/sudoers says.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase9.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase9.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
user=${SUDO_USER:-t480}

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/6 Check that no update is running"
if [[ -s /run/gentoo-update/job.pid ]] && kill -0 "$(cat /run/gentoo-update/job.pid)" 2>/dev/null; then
	echo "An update is running. Let it finish, or pause it, then run this again." >&2
	exit 1
fi
# Removing the passwordless rule is only safe while wheel's own rule, with a
# password, is there to fall back on.
if ! sudo -l -U "$user" | grep -Eq '^[[:space:]]+\(ALL( : ALL)?\) ALL$'; then
	echo "$user has no '(ALL : ALL) ALL' sudo rule with a password; stopping here so you keep sudo." >&2
	exit 1
fi
echo "No update running; $user keeps sudo with a password."

step "2/6 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 9"

step "3/6 Update the overlay copy (gentoo-update-1.1.0)"
bash "$here/../sync-to-system.sh"

step "4/6 Install gentoo-update-1.1.0"
emerge --ask --verbose --oneshot app-portage/gentoo-update

step "5/6 Restart the gentoo-update service (now a daemon) and the tray icon"
rc-update add gentoo-update default
rc-service gentoo-update restart
for _ in $(seq 20); do
	[[ -p /run/gentoo-update/requests ]] && break
	sleep 0.5
done
stat -c '%A %U:%G %n' /run/gentoo-update/requests
if [[ $(stat -c '%a %U %G' /run/gentoo-update/requests) != "620 root wheel" ]]; then
	echo "The service's request FIFO should be root:wheel 0620; see /var/log/gentoo-update/daemon.log" >&2
	exit 1
fi
# The running tray icon is 1.0's, which used the passwordless rule; the
# session's respawner starts it again with 1.1.0. The pattern is anchored so
# it can only match the tray itself.
pkill -u "$user" -f '^/usr/bin/python[0-9.]* /usr/bin/gentoo-update tray$' || true

step "6/6 Remove passwordless sudo"
rm -fv /etc/sudoers.d/wheel-nopasswd /etc/sudoers.d/gentoo-update
echo "sudo rules for $user now:"
sudo -l -U "$user"
if sudo -l -U "$user" | grep -q 'NOPASSWD: ALL'; then
	echo "A NOPASSWD: ALL rule is still there." >&2
	exit 1
fi

cat <<'EOF'

Phase 9 complete.
- sudo asks for your password again. To see it, as yourself:
    sudo -k; sudo -n true      (says "a password is required")
- The update window asks for your password once, when it first needs root,
  and keeps it for as long as the window is open. Watching an update and
  pausing it need none.
- The gentoo-update service checks for updates hourly (syncing at most once
  a day); the tray's "Check for updates" and "Pause" go through it.
- Still passwordless, by narrow rules: /etc/sudoers.d/poweroff (your
  poweroff/reboot) and /etc/sudoers.d/omarchy-theme-browser (Omarchy's theme
  switcher setting Brave's colour policy).
EOF
