#!/bin/bash
# omarchy-gentoo, phase 17 (root): the 2026-11-11 audit's Portage items.
# - package.use/lutris: abi_x86_32 for the 36 libraries the Lutris stack has
#   installed 32-bit without asking. --newuse wanted them rebuilt 64-bit-only,
#   which conflicts with the 32-bit packages that need them, so every @world
#   run since 2026-10-22 skipped those rebuilds (and would skip any new
#   version of the 36). Simulated: the same 26-package plan, no warning.
#   Also drops two dead lines (dev-libs/libpng: wrong category, the
#   media-libs one is in package.use/gentoo-update; vulkan-layers: not
#   installed).
# - package.accept_keywords/hyprland and /vesktop: covered by
#   */*::hyproverlay and */*::guru, the only repos with those packages.
# - @world: xdg-desktop-portal-wlr is a leftover from before Omarchy
#   (portals.conf picks hyprland;gtk, nothing depends on it, not running).
# - gentoo-update 1.2.2: after an update, the window offers to remove the
#   distribution kernels no package owns any more (depclean leaves their
#   /boot files and modules behind). Used here for 6.18.48/.54/.57 and the
#   .old copies, ~1.9 GiB; 6.18.60 (running, installed) stays.
# - eclean-dist --deep: sources that installed versions no longer need.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase17.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase17.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
helper=/usr/libexec/gentoo-update/gentoo-update-root

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/8 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 17"

step "2/8 package.use/lutris: ask for the 32-bit libraries that are installed 32-bit"
lutris=/etc/portage/package.use/lutris
sed -i -e '\#^dev-libs/libpng abi_x86_32$#d' -e '\#^media-libs/vulkan-layers abi_x86_32$#d' "$lutris"
comment="# Installed 32-bit for the above but never asked for, so --newuse wanted 64-bit-only rebuilds and
# emerge skipped them over the dependency conflict (found 2026-11-11)."
grep -qxF "${comment%%$'\n'*}" "$lutris" || printf '%s\n' "$comment" >>"$lutris"
added=0
for cp in app-arch/bzip2 dev-libs/fribidi dev-libs/icu dev-libs/libffi dev-libs/libtasn1 \
	dev-libs/libxml2 llvm-core/llvm media-gfx/graphite2 media-libs/glu media-libs/harfbuzz \
	media-libs/libdisplay-info media-libs/libglvnd media-libs/libogg media-libs/libsndfile \
	media-libs/libvorbis media-libs/opus media-sound/lame net-dns/libidn2 sys-apps/dbus \
	virtual/glu virtual/libiconv virtual/libintl virtual/opengl virtual/zlib x11-libs/cairo \
	x11-libs/libXau x11-libs/libXcursor x11-libs/libXdmcp x11-libs/libXext x11-libs/libXfixes \
	x11-libs/libXft x11-libs/libXrandr x11-libs/libXxf86vm x11-libs/libxcb \
	x11-libs/libxshmfence x11-libs/xcb-util-keysyms; do
	grep -qxF "$cp abi_x86_32" "$lutris" || { echo "$cp abi_x86_32" >>"$lutris"; added=$((added + 1)); }
done
echo "added $added lines to $lutris"

step "3/8 Remove the keyword files that the repo-wide lines already cover"
rm -fv /etc/portage/package.accept_keywords/hyprland /etc/portage/package.accept_keywords/vesktop

step "4/8 Drop xdg-desktop-portal-wlr from @world, then remove what nothing needs"
emerge --deselect gui-libs/xdg-desktop-portal-wlr
# Expected: xdg-desktop-portal-wlr and dev-build/meson-format-array. On the
# first run depclean refused: mid-upgrade (snapper still linked to boost
# 1.90, qtbase 6.11.2 wants qttranslations 6.11.2), which the pending update
# fixes; the update window offers depclean after it.
emerge --ask --depclean ||
	echo "depclean can't run until the pending update is done; the update window offers it afterwards."

step "5/8 Update the overlay copy and install gentoo-update-1.2.2"
bash "$here/../sync-to-system.sh"
emerge --ask --verbose --oneshot app-portage/gentoo-update
# A running update is left alone by a restart (it only pauses one at shutdown).
if rc-service -q gentoo-update status; then
	rc-service gentoo-update restart
fi

step "6/8 Remove old kernels (gentoo-update's new post-update step)"
hash=$("$helper" post-info | python3 -I -c '
import json, sys
k = json.load(sys.stdin)["old_kernels"]
for p in k["paths"]:
    print("   ", p, file=sys.stderr)
if k["paths"]:
    print(k["hash"])
    print("    %.1f GiB" % (k["size"] / 2**30), file=sys.stderr)')
if [[ -z $hash ]]; then
	echo "No old kernels."
else
	read -rp "Remove these and update grub.cfg? [y/N] " answer
	if [[ $answer == [yY]* ]]; then
		"$helper" remove-kernels "$hash"
	fi
fi
ls /boot /lib/modules

step "7/8 Clear downloaded sources that installed packages no longer need"
# -f keeps fetch-restricted files, which can't be downloaded again.
eclean-dist --deep --fetch-restricted
du -sh /var/cache/distfiles

step "8/8 Look for updates again (about a minute)"
"$helper" plan || echo "emerge could not calculate the update (see gentoo-update status)"
echo
gentoo-update status

cat <<'EOF'

Phase 17 complete.
- `gentoo-update status` should list no skipped updates, and the tray icon
  should drop "skipped over a dependency conflict" within a minute or two.
- No logout or reboot needed. From now on, once a kernel update's depclean
  has removed the old kernel and you've rebooted, the update window offers
  to remove its files.
EOF
