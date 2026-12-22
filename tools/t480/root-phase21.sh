#!/bin/bash
# omarchy-gentoo, phase 21 (root): get the T480 ready for disk encryption
# while the disk is still plain (Stage 1 of ~/audit-2026-11/s7-plan.md), so
# a boot problem shows up now and not after encryption.
# - Swap gets a new random key every boot: OpenRC's dmcrypt, by PARTUUID
#   (a random-key swap has no UUID), with XTS (dmcrypt's default is CBC).
#   The old swap's plaintext pages are discarded first.
# - The ESP is mounted at /boot instead of /efi and holds the kernel, the
#   initramfs and GRUB's files, so GRUB needs no key after encryption and
#   the passphrase is asked once.
# - A way back without a live USB: the old /boot stays on btrfs (hidden
#   under the new mount, where the old GRUB still reads it), and the old
#   GRUB stays as boot entry "gentoo-old" (F12 at the Lenovo logo). Phase 22
#   removes both. No backup is needed for this phase: it changes no data.
# - dracut adds its crypt module and dm_crypt to the initramfs.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase21.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase21.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

swap=/dev/disk/by-partuuid/b12dfcf3-6e8c-4256-9731-47e3d2bd71b6
esp=/dev/disk/by-partuuid/d03c74bc-8aee-4e6b-8e80-cdbaa9b75515

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/6 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 21"
cp -n /etc/fstab /etc/fstab.before-phase21

step "2/6 Swap with a random key every boot"
if ! grep -q '^swap=cryptswap' /etc/conf.d/dmcrypt; then
	if swapon --noheadings --show=NAME | grep -x "$(readlink -f "$swap")" >/dev/null; then
		swapoff "$swap"
	fi
	blkdiscard -f "$swap"
	cat >>/etc/conf.d/dmcrypt <<'EOF'

# omarchy-gentoo phase 21: swap with a new random key every boot
swap=cryptswap
source='PARTUUID=b12dfcf3-6e8c-4256-9731-47e3d2bd71b6'
options='-c aes-xts-plain64 -s 512 -d /dev/urandom'
EOF
fi
sed -i -E 's|^UUID=04f860c9-10d5-4435-bae7-a4b1361d8bde\s.*|/dev/mapper/cryptswap                     none        swap  sw                                      0 0|' /etc/fstab
rc-update show boot | grep -w dmcrypt >/dev/null || rc-update add dmcrypt boot
rc-service dmcrypt status >/dev/null 2>&1 || rc-service dmcrypt start
swapon -a
swapon --show

step "3/6 dracut: the crypt module and dm_crypt"
mkdir -p /etc/dracut.conf.d
cat >/etc/dracut.conf.d/crypt.conf <<'EOF'
# omarchy-gentoo phase 21: unlock the encrypted root (rd.luks.uuid= on the kernel line)
add_dracutmodules+=" crypt "
add_drivers+=" dm_crypt "
EOF

step "4/6 Mount the ESP at /boot and copy the kernel onto it"
if ! mountpoint -q /boot; then
	mountpoint -q /efi || mount -t vfat -o umask=0077,tz=UTC "$esp" /efi
	cp -r --preserve=timestamps /boot/. /efi/
	if [[ ! -e /efi/EFI/gentoo-old/grubx64.efi ]]; then
		mkdir -p /efi/EFI/gentoo-old
		cp /efi/EFI/gentoo/grubx64.efi /efi/EFI/gentoo-old/
		efibootmgr -q --create --disk /dev/nvme0n1 --part 1 --label gentoo-old --loader '\EFI\gentoo-old\grubx64.efi'
	fi
	umount /efi
	sed -i -E 's|^(UUID=F3E6-1A7D\s+)/efi(\s)|\1/boot\2|' /etc/fstab
	mount /boot
fi

step "5/6 GRUB onto the ESP's new layout, a new initramfs, grub.cfg"
grub-install --target=x86_64-efi --efi-directory=/boot --bootloader-id=gentoo
# dracut itself, not `emerge --config`: installkernel would leave .old copies.
# Every installed kernel: GRUB boots the newest, which may not be the running one.
for image in /boot/vmlinuz-*-dist; do
	kver=${image#/boot/vmlinuz-}
	dracut --force --kver "$kver" "/boot/initramfs-$kver.img"
done
grub-mkconfig -o /boot/grub/grub.cfg

step "6/6 Check"
findmnt /boot
grep -E '/boot|cryptswap' /etc/fstab
for image in /boot/vmlinuz-*-dist; do
	kver=${image#/boot/vmlinuz-}
	echo "initramfs-$kver:"
	lsinitrd "/boot/initramfs-$kver.img" | grep -E 'usr/bin/cryptsetup$|dm-crypt\.ko'
done
grep -E '^\s*linux\s+/vmlinuz-' /boot/grub/grub.cfg # fails unless GRUB loads the kernels from the ESP
efibootmgr | grep -E '^BootOrder|gentoo' # gentoo first, gentoo-old as the way back
cryptsetup status cryptswap | grep -E 'type|cipher|keysize'

cat <<'EOF'

Phase 21 complete. Reboot now; it should boot as before. Then check:
  findmnt /boot          the ESP (vfat)
  swapon --show          /dev/dm-0, 16G
If the new boot fails: F12 at the Lenovo logo, pick gentoo-old.
Next: Stage 2 from the live USB (live-encrypt.sh on the backup disk).
EOF
