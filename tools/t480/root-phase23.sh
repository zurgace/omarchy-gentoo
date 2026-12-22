#!/bin/bash
# omarchy-gentoo, phase 23 (root): Omarchy 4.5.0, lean.
# - omarchy-4.5.0 (from 4.0.6): 4.5's rebuilt notifications, per-monitor
#   workspaces, scrolling/floating workspace layouts, Appearance menu, agent
#   accounts and the Quake console, captive-portal sign-in, faster menus, ...
#   with the Gentoo patches carried over. Left out because they would sit in
#   memory all session: the dock, video backgrounds and theme intros (owe),
#   input methods (fcitx5), dictation, the herdr server, the Elsewhen bar clock.
# - New system settings, none of which uses memory: BBR congestion control
#   with fq, upstream's reclaim and writeback tuning (swappiness stays this
#   machine's 100, from 70-ram.conf), per-interface ARP, the kyber I/O
#   scheduler, NetworkManager's connectivity check (ping.omacom.io, for
#   captive portals), Caps Lock back to Caps Lock (Shift+Caps is Compose).
# - New dependency: x11-apps/xsetroot (restores the X cursor after startup).
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase23.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase23.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# Claude's download of the release tarball, if the session's scratch space
# still has it; the Manifest checks it either way.
tarball=/tmp/claude-1000/-home-t480/e49b5fe8-5f54-54cd-8147-8f13107e1932/scratchpad/dl/omarchy-4.5.0.tar.gz

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 23"

step "2/5 Update the overlay copy (omarchy-4.5.0)"
bash "$here/../sync-to-system.sh"
distdir=$(portageq distdir)
if [[ -f $tarball && ! -f $distdir/omarchy-4.5.0.tar.gz ]]; then
	install -m 0664 -o portage -g portage "$tarball" "$distdir/"
	echo "reused the downloaded tarball (no 180 MB fetch)"
fi

step "3/5 Install omarchy-4.5.0 (+ x11-apps/xsetroot)"
# Hyprland reloads its config as files change; hold that until the whole
# 4.5 config is in place, then reload once (also if emerge fails).
omarchy-hyprland-reload-guard pause
trap 'omarchy-hyprland-reload-guard resume' EXIT
emerge --ask --verbose --oneshot gui-apps/omarchy
omarchy-hyprland-reload-guard resume
trap - EXIT

step "4/5 Apply the new system settings now"
sysctl -q --system
udevadm control --reload
udevadm trigger --subsystem-match=block --property-match=DEVTYPE=disk --action=change
udevadm settle
nmcli general reload conf

step "5/5 Check"
qlist -Iv gui-apps/omarchy
sysctl net.ipv4.tcp_congestion_control vm.swappiness vm.page-cluster \
	vm.watermark_scale_factor vm.dirty_bytes vm.vfs_cache_pressure
printf 'nvme0n1 scheduler: %s\n' "$(</sys/block/nvme0n1/queue/scheduler)"
nmcli -f CONNECTIVITY general

cat <<'EOF'

Phase 23 complete. No logout needed: Claude next turns the dock off in your
shell.json, restarts the shell (omarchy-restart-shell), applies the 4.5
migrations that fit this machine, and checks the bar, lock screen, menus,
both battery widgets and the shell's memory. Fully in effect after the next
reboot (the fq qdisc) and login (the new startup sequence).
EOF
