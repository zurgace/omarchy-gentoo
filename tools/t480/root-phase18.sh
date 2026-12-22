#!/bin/bash
# omarchy-gentoo, phase 18 (root): tidy-up from the 2026-11-11 audit.
# - ufw: port 22 was open to any network (v4 and v6) though sshd is off; now
#   only 192.168.1.0/24 (home LAN, tcp) may reach it.
# - snapper: root's crontab took a timeline snapshot at :00 besides the
#   package's /etc/cron.hourly/suse.de-snapper at :01 (which also cleans up);
#   the crontab's snapper lines go.
# - chronyd: only checked. rc-status --crashed lists it when run as a user,
#   who can't read /run/chrony/chronyd.pid (ntp:ntp 0750); as root it's fine.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase18.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase18.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/4 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 18"

step "2/4 ufw: port 22 from the home LAN only"
# Deleting "allow 22" removes the v4 and the v6 rule.
if ufw show added | grep -qx 'ufw allow 22'; then
	ufw delete allow 22
fi
ufw allow from 192.168.1.0/24 to any port 22 proto tcp comment 'ssh, home LAN only'
ufw status verbose

step "3/4 Drop root's crontab snapper jobs (suse.de-snapper does both)"
hourly=/etc/cron.hourly/suse.de-snapper
if [[ ! -x $hourly ]] || ! grep -q 'cleanup timeline' "$hourly"; then
	echo "$hourly is missing or changed; leaving root's crontab alone." >&2
	exit 1
fi
if crontab -l -u root 2>/dev/null | grep -q '/usr/bin/snapper -c root '; then
	echo "root's crontab before:"
	crontab -l -u root
	crontab -l -u root | { grep -v '/usr/bin/snapper -c root ' || true; } | crontab -u root -
fi
echo "root's crontab now:"
crontab -l -u root 2>/dev/null || true

step "4/4 chronyd, as root"
crashed=$(rc-status --crashed)
echo "rc-status --crashed: ${crashed:-(none)}"
chronyc -n tracking | grep -E '^(Reference ID|Leap status)'

cat <<'EOF'

Phase 18 complete.
- ufw status above: one rule, 22/tcp ALLOW IN from 192.168.1.0/24, no v6 rule.
- The next timeline snapshot comes only at :01. Snapshots made before this
  phase are cleaned up by snapper's usual limits.
- rc-status --crashed above should say (none); as a user it will keep listing
  chronyd.
EOF
