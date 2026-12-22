#!/bin/bash
# omarchy-gentoo, phase 25 (root): repairs after the 2026-12-09 @world update.
# - sudo: dispatch-conf accepted sudo's stock /etc/sudoers at 18:20 that day.
#   The stock file has the wheel rule commented out, so every sudo since says
#   "command not allowed" (the updater's depclean step failed the same way).
#   The rule goes back as a drop-in, /etc/sudoers.d/10-wheel, which sudo
#   updates never touch. It still asks for your password (no NOPASSWD). The
#   name sorts before "poweroff", so that file's rule still wins for poweroff.
# - Gentoo moved gui-apps/foot to gui-terms/foot. omarchy-4.5.0-r1 still asked
#   for the old name, so emerge skipped it on 12-09 and now drops the whole
#   @world update while reporting nothing to merge (the tray said "up to
#   date"). omarchy-4.5.0-r2 and gentoo-update's ebuild use the new name; that
#   also lets `emerge --depclean` run again. r2's Remove > Package menu
#   protects SDDM under its new name (gui-apps/sddm) again.
# - gentoo-update 1.2.3: the tray and window now report that kind of skip
#   ("skipped over a missing dependency") instead of saying "up to date".
# - Screensaver: Omarchy 4.5 draws it with ttfx, which was never packaged here,
#   so it looped on "ttfx: command not found" and ignored keys. New package
#   app-misc/ttfx (a small Rust build); omarchy-4.5.0-r2 needs it.
# - x11-misc/notification-daemon came in on 12-09 (with omarchy unresolvable,
#   Portage picked it for virtual/notification-daemon) although nothing needs
#   it: Omarchy's shell is the notification server. Its D-Bus activation file
#   could start it whenever the shell isn't holding the name, so it is
#   removed (emerge asks first).
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo (step 2 already ran on 2026-12-10 06:11 via pkexec and
# restored sudo; re-running it is harmless):
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase25.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase25.log

set -euo pipefail
# set -e stops without a word (the first two runs ended that way, after step
# 2); say where, and that the rest didn't run.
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

step "1/7 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 25"

step "2/7 Restore the wheel sudo rule (/etc/sudoers.d/10-wheel)"
rule=$(mktemp)
trap 'rm -f "$rule"' EXIT
cat >"$rule" <<'EOF'
# omarchy-gentoo phase 25 (2026-12-10). This rule used to live in /etc/sudoers,
# which the 2026-12-09 update replaced with the stock file. A drop-in survives
# sudo updates. It asks for the password: no NOPASSWD.
%wheel ALL=(ALL:ALL) ALL
EOF
visudo -c -q -f "$rule"
install -m 0440 -o root -g root "$rule" /etc/sudoers.d/10-wheel
rm -f "$rule"
trap - EXIT
# visudo -c fails the whole check over any file whose mode isn't 0440, and
# your own poweroff rule's isn't (sudo still reads it: poweroff works). Give
# it the standard mode, without changing what it says.
if [[ -f /etc/sudoers.d/poweroff && $(stat -c %a /etc/sudoers.d/poweroff) != 440 ]]; then
	chmod 0440 /etc/sudoers.d/poweroff
	echo "/etc/sudoers.d/poweroff: mode set to 0440"
fi
visudo -c || echo "visudo -c reported a problem above; 10-wheel itself parsed OK."
sudo -l -U "$user" | sed -n '/may run/,$p'
# What else the replaced /etc/sudoers had: dispatch-conf (use-rcs=no) kept the
# old file in its archive. Shown only, so you can tell whether more than the
# wheel rule was lost (e.g. Defaults lines).
old=/etc/config-archive/etc/sudoers
if [[ -f $old ]]; then
	echo "Your pre-2026-12-09 /etc/sudoers vs the current one, rules only (< = lost, > = new):"
	# Drops blank lines and comments, but keeps #include/#includedir, which
	# are directives in sudoers.
	rules='!/^[[:space:]]*$/ && (!/^[[:space:]]*#/ || /^[[:space:]]*#include/)'
	diff <(awk "$rules" "$old") <(awk "$rules" /etc/sudoers) || true
else
	echo "($old isn't there; nothing to compare)"
fi

step "3/7 Update the overlay copy (ttfx-0.5.1, omarchy-4.5.0-r2, gentoo-update-1.2.3)"
bash "$here/../sync-to-system.sh"

step "4/7 Install ttfx, omarchy-4.5.0-r2 and gentoo-update-1.2.3"
"$guard" pause
trap '"$guard" resume' EXIT
# --update: a re-run after a later step failed finds nothing to merge and goes
# on, instead of rebuilding ttfx (not --noreplace: installed r1 would satisfy
# the unversioned omarchy atom and r2 would be skipped).
emerge --ask --verbose --oneshot --update app-misc/ttfx gui-apps/omarchy app-portage/gentoo-update
"$guard" resume
trap - EXIT

step "5/7 Remove x11-misc/notification-daemon"
if qlist -I x11-misc/notification-daemon >/dev/null; then
	# Answering No (emerge exits 130) only skips this; steps 6 and 7 still run.
	emerge --ask --depclean x11-misc/notification-daemon ||
		echo "x11-misc/notification-daemon left installed; 'sudo emerge --ask --depclean x11-misc/notification-daemon' removes it later."
else
	echo "not installed"
fi

step "6/7 Restart the gentoo-update service, look for updates again, restart the tray icon"
# A running update is left alone by a restart (it only pauses one at shutdown).
if rc-service -q gentoo-update status; then
	rc-service gentoo-update restart
else
	echo "gentoo-update service isn't started; rc-service gentoo-update start to use it."
fi
# The saved list says "up to date"; the service would keep it for hours.
/usr/libexec/gentoo-update/gentoo-update-root plan || echo "emerge could not calculate the update (see gentoo-update status)"
# The session's respawner starts the tray again, now 1.2.3; the pattern is
# anchored so it can only match the tray itself.
pkill -u "$user" -f "$tray" || true
sleep 4
pgrep -u "$user" -af "$tray" || echo "The tray icon isn't running; log out and back in to start it."

step "7/7 Checks"
qlist -Iv app-misc/ttfx gui-apps/omarchy app-portage/gentoo-update x11-misc/notification-daemon
command -v ttfx
ttfx --version
ls -l /etc/sudoers.d/10-wheel
echo
gentoo-update status

cat <<'EOF2'

Phase 25 complete.
- In a new terminal, `sudo true` should ask for your password and work.
- The tray should list the updates the foot rename was holding back (Hyprland
  libraries, foot, rust-bin, ...). Install them from the tray as usual; its
  clean-up step then offers to remove the old 6.18.64 kernel.
- Tell Claude: it tests the screensaver.
EOF2
