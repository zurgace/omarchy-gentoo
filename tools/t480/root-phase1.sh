#!/bin/bash
# omarchy-gentoo, phase 1 (root): groundwork plus the lean Omarchy core.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase1.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase1.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

user=${SUDO_USER:?run this through sudo so the desktop user is known}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/9 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 1"

step "2/9 Binary packages (getbinpkg, signed) and VIDEO_CARDS cleanup"
if ! grep -q '^# omarchy-gentoo: binhost' /etc/portage/make.conf; then
	cat >>/etc/portage/make.conf <<'EOF'

# omarchy-gentoo: binhost. Use Gentoo's signed binary packages whenever their
# USE flags match; everything else still builds from source.
FEATURES="${FEATURES} getbinpkg binpkg-request-signature"
EOF
fi
# iris and i965 are not VIDEO_CARDS values for current Mesa; no package uses them.
sed -i 's/^VIDEO_CARDS="intel iris i965"$/VIDEO_CARDS="intel"/' /etc/portage/make.conf
[[ -d /etc/portage/gnupg ]] || getuto

step "3/9 Install the overlay (root-owned copy) as repository 'omarchy-gentoo'"
bash "$here/../sync-to-system.sh"
if [[ ! -f /etc/portage/repos.conf/omarchy-gentoo.conf ]]; then
	cat >/etc/portage/repos.conf/omarchy-gentoo.conf <<EOF
[omarchy-gentoo]
location = /var/db/repos/omarchy-gentoo
# Not synced by emerge --sync. Update from /home/$user/src/omarchy-gentoo with:
#   sudo bash /home/$user/src/omarchy-gentoo/tools/sync-to-system.sh
EOF
fi

step "4/9 Keywords and USE flags for the lean core"
cat >/etc/portage/package.accept_keywords/omarchy-gentoo <<'EOF'
*/*::omarchy-gentoo ~amd64
net-wireless/bluez-tools ~amd64
EOF
cat >/etc/portage/package.use/omarchy <<'EOF'
# Omarchy's shell needs no X11, i3 or greetd backends; crash-handler pulls in a masked cpptrace.
gui-apps/quickshell -X -i3 -greetd -crash-handler
# Omarchy's UI font. Symbols already come from media-fonts/symbols-nerd-font.
media-fonts/nerdfonts jetbrainsmono -nerdfontssymbolsonly
EOF

step "5/9 Realtime scheduling for PipeWire: add $user to the pipewire group (next login)"
gpasswd -a "$user" pipewire

step "6/9 Stop core dumps landing in home directories"
cat >/etc/sysctl.d/50-omarchy-openrc-coredump.conf <<'EOF'
# Discard core dumps; Xwayland runs with -core and leaves 50+ MB files in $HOME.
# Delete this file (and reboot) to get core files back for debugging.
kernel.core_pattern=|/bin/false
EOF
sysctl -q -p /etc/sysctl.d/50-omarchy-openrc-coredump.conf

step "7/9 Emerge the lean Omarchy core (review the list, then answer the prompt)"
# Reuse the tarballs downloaded while testing the overlay; Portage still checks
# them against the Manifest.
distdir=$(portageq distdir)
for f in "/home/$user/.cache/omarchy-gentoo/distfiles"/*; do
	if [[ -f $f && ! -e $distdir/${f##*/} ]]; then
		install -m 0664 -o portage -g portage "$f" "$distdir/"
	fi
done
emerge --ask --verbose --noreplace gui-apps/omarchy

step "8/9 Enable TLP's power-profiles daemon (Omarchy's power menu)"
rc-update add tlp-pd default
rc-service tlp-pd status >/dev/null 2>&1 || rc-service tlp-pd start

step "9/9 Done"
cat <<'EOF'

Phase 1 complete. Next:
  1. Save your work, log out, and pick "Omarchy" in SDDM's session list.
     The first login sets up your user (log: ~/.local/state/omarchy-openrc/session.log).
  2. Open a terminal with Super+Return and run:  claude --continue
EOF
