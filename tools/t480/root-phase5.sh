#!/bin/bash
# omarchy-gentoo, phase 5 (root): finish up (omarchy-4.0.4-r4: Gentoo menus,
# updates and About) and clean out what this laptop no longer needs.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase5.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase5.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
running=$(uname -r)
fallback=6.18.48-gentoo-dist

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/9 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 5"
df -h / | tail -n 1

step "2/9 Update the overlay copy and install omarchy-4.0.4-r4 (adds fastfetch for About)"
bash "$here/../sync-to-system.sh"
emerge --ask --verbose --oneshot gui-apps/omarchy

step "3/9 USE changes: no X11 login screen, no modem support, Thunar without the XFCE panel plugin"
use_file=/etc/portage/package.use/omarchy
if ! grep -q '^gui-apps/sddm-gentoo-config custom-compositor$' "$use_file"; then
	cat >>"$use_file" <<'EOF'
# The login screen runs on Hyprland (CompositorCommand), so SDDM needs no X server.
gui-apps/sddm-gentoo-config custom-compositor
# The T480 has no cellular modem. NetworkManager's bluetooth flag only covers
# internet tethering through a phone over Bluetooth and requires ModemManager;
# Bluetooth audio and input devices go through bluez and are unaffected.
net-misc/networkmanager -modemmanager -ppp -bluetooth
# Thunar without the XFCE panel's trash plugin, which pulls in xfce4-panel.
xfce-base/thunar -trash-panel-plugin
EOF
fi

step "4/9 Remove Portage config left behind by removed packages"
rm -f /etc/portage/package.use/waybar
sed -i '/^# required by xfce-base\/xfce4-panel/,/^>=dev-libs\/libdbusmenu/d' /etc/portage/package.use/pillow
sed -i -E '/^gui-apps\/(hyprlock|hypridle|hyprpaper) ~amd64$/d' /etc/portage/package.accept_keywords/hyprland
sed -i -E '/^(gui-apps\/kanshi|dev-libs\/libscfg) ~amd64$/d' /etc/portage/package.accept_keywords/hyproverlay

step "5/9 Rebuild with the new USE flags (NetworkManager and Thunar compile; plug in if you can)"
emerge --ask --verbose --oneshot gui-apps/sddm-gentoo-config net-misc/networkmanager xfce-base/thunar

step "6/9 Drop from the world set: leftovers, alacritty, and what gui-apps/omarchy already pulls in"
emerge --deselect sys-auth/hyprpolkitagent app-misc/cliphist sys-firmware/sof-firmware \
	x11-terms/alacritty dev-libs/wayland dev-libs/wayland-protocols dev-util/wayland-scanner \
	gui-apps/grim gui-apps/slurp gui-apps/hyprpicker gui-apps/wl-clipboard \
	gui-libs/xdg-desktop-portal-hyprland gui-libs/hyprwire gui-wm/hyprland \
	media-fonts/symbols-nerd-font

step "7/9 Remove everything nothing needs any more (review the list, then answer)"
emerge --ask --depclean

step "8/9 Kernels: keep $running (running) and $fallback (fallback); remove the rest and .old copies"
for image in /boot/vmlinuz-*; do
	[[ $image == *.old ]] && continue
	version=${image#/boot/vmlinuz-}
	[[ $version == "$running" || $version == "$fallback" ]] && continue
	rm -fv "/boot/vmlinuz-$version" "/boot/System.map-$version" "/boot/config-$version" \
		"/boot/initramfs-$version.img"
	# Module trees of removed gentoo-kernel packages are no longer owned by any
	# package; check an actual module, since depmod's files never are.
	if [[ -d /lib/modules/$version ]]; then
		module=$(find "/lib/modules/$version" -name '*.ko*' -print -quit)
		if [[ -z $module || -z $(qfile -q "$module" 2>/dev/null) ]]; then
			rm -rf "/lib/modules/$version"
			echo "removed /lib/modules/$version"
		fi
	fi
done
rm -fv /boot/*.old
grub-mkconfig -o /boot/grub/grub.cfg

step "9/9 Clear downloaded sources that installed packages no longer need"
eclean-dist --deep

df -h / | tail -n 1
cat <<'EOF'

Phase 5 complete. Reboot so the new NetworkManager and login screen are the only
ones running. Gentoo has unread news items; read them with: eselect news read
EOF
