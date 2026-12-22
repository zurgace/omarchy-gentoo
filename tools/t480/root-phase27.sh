#!/bin/bash
# omarchy-gentoo, phase 27 (root): travel fixes from the 2026-12-21 security check.
# - polkit asks for YOUR password, not root's: Gentoo's polkit makes root the
#   admin identity, so joining a new Wi-Fi network (NetworkManager
#   settings.modify.system) asked for root's password (4 tries on 2026-11-21).
#   Members of wheel now answer with their own password, as sudo already does.
# - Lid close on battery = lock + suspend. On 2026-10-07 the lid was set to
#   "ignore" (/etc/elogind/logind.conf.d/10-elogind.conf, left as is); this
#   overrides it for battery only, so a closed lid on AC still keeps running.
#   Omarchy locks on lid close and holds the lock-before-suspend inhibitor.
#   Stay Awake (bar toggle) keeps a closed lid awake: ~/.local/bin/stay-awake-lid
#   (user-level, from ~/.config/hypr/autostart.lua) holds elogind's
#   handle-lid-switch inhibitor while ~/.local/state/omarchy/indicators/stay-awake exists.
# Every step is idempotent, so it is safe to re-run after a failure.
#
# Run it with sudo:
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase27.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase27.log

set -euo pipefail
trap 'rc=$?; printf "\n\033[1;31m==> Stopped at line %s (exit %s): %s\033[0m\n    The steps after it did not run. Fix the cause, then run this script again.\n" "$LINENO" "$rc" "$BASH_COMMAND" >&2' ERR

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/3 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 27"

step "2/3 polkit: wheel members authenticate as themselves"
# Sorts before /usr/share/polkit-1/rules.d/50-default.rules (unix-user:0); the
# first admin rule that answers wins. polkitd reloads rules.d by itself.
install -m 0644 /dev/stdin /etc/polkit-1/rules.d/49-wheel-admin.rules <<'EOF'
// omarchy-gentoo phase 27: admin prompts take a wheel member's own password.
polkit.addAdminRule(function(action, subject) {
    return ["unix-group:wheel"];
});
EOF
sleep 2
grep "polkitd.*Finished loading" /var/log/auth.log | tail -1 || echo "(no reload line yet; it applies at the next prompt or boot)"

step "3/3 elogind: suspend on lid close when on battery"
install -m 0644 /dev/stdin /etc/elogind/logind.conf.d/20-lid-battery.conf <<'EOF'
# omarchy-gentoo phase 27: overrides 10-elogind.conf's HandleLidSwitch=ignore.
[Login]
HandleLidSwitch=suspend
HandleLidSwitchExternalPower=ignore
EOF
pkill -HUP -x elogind-daemon
sleep 1
for p in HandleLidSwitch HandleLidSwitchExternalPower; do
	printf '%s = %s\n' "$p" "$(busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager "$p")"
done

printf '\n\033[1;32m==> Done.\033[0m Expect HandleLidSwitch = s "suspend" and HandleLidSwitchExternalPower = s "ignore".\n'
echo "Undo: rm /etc/polkit-1/rules.d/49-wheel-admin.rules /etc/elogind/logind.conf.d/20-lid-battery.conf && pkill -HUP -x elogind-daemon"
