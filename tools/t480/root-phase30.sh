#!/bin/bash
# omarchy-gentoo, phase 30 (root): fixes from the 2026-12-22 audit.
# - gentoo-update 1.2.4: when a package fails to build, the window, the tray and
#   the log name it (Portage's wording never matched before); a long list from
#   emerge can no longer hang the window; a PAGER with options works for the news.
# - omarchy-4.6.1-r2: Super+Alt+Shift+F (file manager in the terminal's folder)
#   opens Thunar: Omarchy 4.6 calls its own Folio, which isn't packaged here. A
#   new account's first login works again (it stopped on a folder 4.6 dropped)
#   and starts at 1x on this panel.
# - Removes x11-apps/xsetroot and x11-misc/xbitmaps, which only 4.5 needed.
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase30.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase30.log

set -euo pipefail
trap 'rc=$?; printf "\n\033[1;31m==> Stopped at line %s (exit %s): %s\033[0m\n    The steps after it did not run (exit 130: you answered No). Fix the cause, then run this script again.\n" "$LINENO" "$rc" "$BASH_COMMAND" >&2' ERR

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
user=$(id -nu "${PKEXEC_UID:-${SUDO_UID:-1000}}")
guard=/usr/share/omarchy/bin/omarchy-hyprland-reload-guard
tray='^/usr/bin/python[0-9.]* /usr/bin/gentoo-update tray$'

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 30"

step "2/5 Update the overlay copy"
bash "$here/../sync-to-system.sh"

step "3/5 Install omarchy-4.6.1-r2 and gentoo-update-1.2.4"
# The merge rewrites Omarchy's Hyprland config files: hold auto-reload off.
"$guard" pause
trap '"$guard" resume' EXIT
emerge --ask --verbose --oneshot --update gui-apps/omarchy app-portage/gentoo-update
"$guard" resume
trap - EXIT

step "4/5 Remove xsetroot and xbitmaps (asks first)"
emerge --ask --depclean x11-apps/xsetroot x11-misc/xbitmaps || echo "(left installed)"

step "5/5 Restart the gentoo-update service and the tray icon, then check"
# A running update is left alone by a restart (it only pauses one at shutdown).
if rc-service -q gentoo-update status; then
	rc-service gentoo-update restart
fi
# The session's respawner starts the tray again; the pattern is anchored so it
# can only match the tray itself.
pkill -u "$user" -f "$tray" || true
sleep 4
pgrep -u "$user" -af "$tray" || echo "The tray icon isn't running; log out and back in to start it."
qlist -Iv gui-apps/omarchy app-portage/gentoo-update
/usr/libexec/gentoo-update/gentoo-update-root version
[[ -x /usr/libexec/omarchy-openrc/shims/folio ]] && echo "folio stand-in: installed"

echo
echo "Phase 30 complete. In a terminal, press Super+Alt+Shift+F: Thunar opens in that terminal's folder."
