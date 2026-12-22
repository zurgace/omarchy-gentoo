#!/bin/bash
# T480, phase 10 (root): what the 2026-10-07 software audit found missing or
# redundant.
# Adds:
# - Hardware video decoding: Intel's VA-API driver (iHD) for the UHD 620, and
#   ffmpeg and mpv built with VA-API.
# - Noto fonts (incl. CJK), bash completion (incl. emerge's), btop (Omarchy's
#   Activity key), smartctl, Thunar thumbnails (tumbler: images, PDFs, videos)
#   and its archive plugin, zip and 7-Zip.
# Removes:
# - netifrc and dhcpcd (NetworkManager does networking and DHCP itself),
#   nullmailer (only pulled in by sudo's sendmail flag; never configured),
#   polkit-gnome (Omarchy's shell is the polkit agent), wpa_gui, pinentry's Qt
#   dialog and the KDE libraries it needed, DVD/CD libraries (no optical
#   drive), evtest and wev.
# - All of linux-firmware but what this T480 loads (graphics, Wi-Fi,
#   Bluetooth) and Realtek's Ethernet firmware for USB-C docks and adapters:
#   1.9 GB -> ~7 MB (/lib/firmware keeps intel-microcode's 37 MB). A USB
#   Wi-Fi or Ethernet adapter that needs other firmware needs its files added
#   to the list in step 4.
# - Old source downloads and the logs of the X server removed in phase 5.
# Takes sshd out of the default runlevel and stops it; when you need it:
#   sudo rc-service sshd start      (and: sudo rc-service sshd stop)
#
# Compiles locally: Intel's video driver and ffmpeg (the long ones), then mpv,
# gvfs, tumbler and a few small packages. Plug in the charger.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase10.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase10.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/9 Check that gentoo-update is idle, and keep it from syncing until this finishes"
status=$(jq -r '.status // "idle"' /var/lib/gentoo-update/state.json 2>/dev/null || echo idle)
if [[ $status != idle ]]; then
	echo "gentoo-update has an update $status. Finish or discard it in its window, then run this again." >&2
	exit 1
fi
# gentoo-update's sync, update and depclean all take this lock; its background
# check skips a round while someone else holds it. Released when this exits.
mkdir -p /run/gentoo-update
exec 9>>/run/gentoo-update/lock
if ! flock -n 9; then
	echo "gentoo-update is busy (a check or an update). Try again in a few minutes." >&2
	exit 1
fi
echo "gentoo-update is idle."

step "2/9 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before phase 10 (audit adds and removals)"
df -h / | tail -n 1

step "3/9 USE changes"
cat >/etc/portage/package.use/t480 <<'EOF'
# Hardware video decoding (VA-API) on the UHD 620. No optical drive, so no
# DVD or audio-CD support.
media-video/ffmpeg vaapi -dvd
media-video/mpv vaapi -dvd -cdda
gnome-base/gvfs -cdda -cdr
# NetworkManager does networking and DHCP itself; netifrc and dhcpcd go unused.
sys-apps/openrc -netifrc
# No mail server is configured, so sudo needn't pull one in.
app-admin/sudo -sendmail
# Omarchy's shell is the polkit agent (polkit-gnome went unused).
sys-auth/polkit -gtk
# NetworkManager drives wpa_supplicant; wpa_gui is a second, unused front end.
net-wireless/wpa_supplicant -gui
# pinentry's GTK and curses dialogs are enough; the Qt one pulled in KDE libraries.
app-crypt/pinentry -qt6
# smartctl only: smartd's warnings go out by mail, and there is no mail server.
sys-apps/smartmontools -daemon
# Thunar's video thumbnails through ffmpeg (ffmpegthumbnailer), not GStreamer.
xfce-base/tumbler ffmpeg
# Install only the firmware in /etc/portage/savedconfig/sys-kernel/linux-firmware.
sys-kernel/linux-firmware savedconfig
EOF
cat /etc/portage/package.use/t480

step "4/9 linux-firmware: keep only what this T480 uses"
saved=/etc/portage/savedconfig/sys-kernel
mkdir -p "$saved"
# The ebuild matches each of its files against this list (whole paths) and
# adds the targets of listed symlinks.
cat >"$saved/linux-firmware" <<'EOF'
# Firmware kept on this ThinkPad T480 (20L5); see root-phase10.sh.
# Graphics, UHD 620 (Kaby Lake): display (DMC, loaded at boot); GuC/HuC are
# only loaded with i915.enable_guc.
i915/kbl_dmc_ver1.bin
i915/kbl_dmc_ver1_01.bin
i915/kbl_dmc_ver1_04.bin
i915/kbl_guc_ver9_14.bin
i915/kbl_guc_ver9_39.bin
i915/kbl_guc_32.0.3.bin
i915/kbl_guc_33.0.0.bin
i915/kbl_guc_49.0.1.bin
i915/kbl_guc_62.0.0.bin
i915/kbl_guc_69.0.3.bin
i915/kbl_guc_70.1.1.bin
i915/kbl_huc_ver02_00_1810.bin
i915/kbl_huc_4.0.0.bin
# Wi-Fi, Intel 8265 (36 is loaded).
iwlwifi-8265-34.ucode
iwlwifi-8265-36.ucode
intel/iwlwifi/iwlwifi-8265-34.ucode
intel/iwlwifi/iwlwifi-8265-36.ucode
# Bluetooth, Intel 8265.
intel/ibt-12-16.ddc
intel/ibt-12-16.sfi
# Realtek Ethernet: USB-C docks and USB adapters (r8152), PCIe ones (r8169).
rtl_nic/rtl8105e-1.fw
rtl_nic/rtl8106e-1.fw
rtl_nic/rtl8106e-2.fw
rtl_nic/rtl8107e-1.fw
rtl_nic/rtl8107e-2.fw
rtl_nic/rtl8125a-3.fw
rtl_nic/rtl8125b-1.fw
rtl_nic/rtl8125b-2.fw
rtl_nic/rtl8125bp-2.fw
rtl_nic/rtl8125cp-1.fw
rtl_nic/rtl8125d-1.fw
rtl_nic/rtl8125d-2.fw
rtl_nic/rtl8125k-1.fw
rtl_nic/rtl8126a-2.fw
rtl_nic/rtl8126a-3.fw
rtl_nic/rtl8127a-1.fw
rtl_nic/rtl8153a-2.fw
rtl_nic/rtl8153a-3.fw
rtl_nic/rtl8153a-4.fw
rtl_nic/rtl8153b-2.fw
rtl_nic/rtl8153c-1.fw
rtl_nic/rtl8156a-2.fw
rtl_nic/rtl8156b-2.fw
rtl_nic/rtl8168d-1.fw
rtl_nic/rtl8168d-2.fw
rtl_nic/rtl8168e-1.fw
rtl_nic/rtl8168e-2.fw
rtl_nic/rtl8168e-3.fw
rtl_nic/rtl8168f-1.fw
rtl_nic/rtl8168f-2.fw
rtl_nic/rtl8168fp-3.fw
rtl_nic/rtl8168g-1.fw
rtl_nic/rtl8168g-2.fw
rtl_nic/rtl8168g-3.fw
rtl_nic/rtl8168h-1.fw
rtl_nic/rtl8168h-2.fw
rtl_nic/rtl8261c.bin
rtl_nic/rtl8402-1.fw
rtl_nic/rtl8411-1.fw
rtl_nic/rtl8411-2.fw
rtl_nic/rtl9151a-1.fw
EOF
# Each install saves what it installed as linux-firmware-<version>, and that
# file wins over the unversioned list above for that same version; remove it
# so re-emerging the installed version reads the list above.
rm -fv "$saved"/linux-firmware-[0-9]*
grep -vc '^#' "$saved/linux-firmware" | sed 's/$/ firmware files on the list/'

step "5/9 Rebuild with the new USE flags (pulls in VA-API; the firmware rebuild also regenerates the initramfs)"
emerge --ask --verbose --oneshot --changed-use \
	media-video/ffmpeg media-video/mpv gnome-base/gvfs sys-apps/openrc app-admin/sudo \
	sys-auth/polkit net-wireless/wpa_supplicant app-crypt/pinentry sys-kernel/linux-firmware

step "6/9 Install what was missing"
emerge --ask --verbose --noreplace \
	media-libs/libva-intel-media-driver media-fonts/noto media-fonts/noto-cjk \
	app-shells/bash-completion app-shells/gentoo-bashcomp sys-process/btop sys-apps/smartmontools \
	xfce-base/tumbler xfce-extra/thunar-archive-plugin app-arch/7zip app-arch/zip

step "7/9 sshd: out of the default runlevel, and stopped"
if rc-update show default | grep -w sshd >/dev/null; then
	rc-update del sshd default
fi
if rc-service sshd status >/dev/null 2>&1; then
	rc-service sshd stop
fi
rc-service sshd status || true

step "8/9 Remove what nothing needs any more (review the list, then answer)"
emerge --deselect app-misc/evtest gui-apps/wev
emerge --ask --depclean
preserved=$(portageq list_preserved_libs / || true)
if [[ -n $preserved ]]; then
	emerge --ask --verbose @preserved-rebuild
fi
# nullmailer's queue outlives the package; it only ever held mail nothing sent.
if [[ -z $(qlist -IC mail-mta/nullmailer || true) && -d /var/spool/nullmailer ]]; then
	echo "nullmailer is gone; removing its queue ($(find /var/spool/nullmailer -type f | wc -l) files):"
	rm -rfv /var/spool/nullmailer
fi
rm -fv /var/log/Xorg.0.log /var/log/Xorg.0.log.old
eclean-dist --deep

step "9/9 Check the result"
fail=0
for f in i915/kbl_dmc_ver1_04.bin iwlwifi-8265-36.ucode intel/ibt-12-16.sfi intel/ibt-12-16.ddc regulatory.db; do
	if [[ -e /lib/firmware/$f ]]; then
		echo "ok   /lib/firmware/$f"
	else
		echo "MISSING /lib/firmware/$f" >&2
		fail=1
	fi
done
du -sh /lib/firmware
initramfs=/boot/initramfs-$(uname -r).img
if lsinitrd "$initramfs" | grep 'kernel/x86/microcode/GenuineIntel.bin' >/dev/null; then
	echo "ok   CPU microcode is still in $initramfs"
else
	echo "MISSING CPU microcode in $initramfs" >&2
	fail=1
fi
if [[ -e /usr/lib64/va/drivers/iHD_drv_video.so ]]; then
	echo "ok   VA-API driver /usr/lib64/va/drivers/iHD_drv_video.so"
else
	echo "MISSING /usr/lib64/va/drivers/iHD_drv_video.so" >&2
	fail=1
fi
for c in btop smartctl 7z zip; do
	command -v "$c" >/dev/null && echo "ok   $c" || { echo "MISSING $c" >&2; fail=1; }
done
if rc-update show default | grep -w sshd >/dev/null; then
	echo "sshd is still in the default runlevel" >&2
	fail=1
else
	echo "ok   sshd starts only when you start it"
fi
df -h / | tail -n 1
((fail == 0)) || exit 1

cat <<'EOF'

Phase 10 complete. Reboot once so Wi-Fi, Bluetooth and the screen load their
firmware from the trimmed set. Then open brave://gpu and look for "Video
Decode: Hardware accelerated". Tab completion works in new terminals.
EOF
