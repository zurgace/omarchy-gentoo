#!/bin/bash
# The T480's disk encryption, Stage 2 of ~/audit-2026-11/s7-plan.md: run as
# root from a live USB (a current Gentoo minimal ISO) after phases 20 and 21,
# with the backup disk open at /mnt/backup, on AC power with the lid open.
# - Shrinks p3's btrfs by 1 GiB, then encrypts p3 in place (LUKS2,
#   aes-xts-plain64, argon2id). Every block is read and rewritten: 10 to 40
#   minutes. Ctrl-C or a power cut is safe: run it again and it carries on.
# - A second keyslot with a random recovery passphrase, shown once on the
#   screen (never logged), for you to store off the laptop and type back.
# - The header backup onto the backup disk; TRIM stored in the header.
# - rd.luks.uuid= on the kernel line, in /etc/default/grub and grub.cfg.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   cryptsetup open /dev/sdX t480-backup && mkdir -p /mnt/backup && mount /dev/mapper/t480-backup /mnt/backup
#   bash /mnt/backup/live-encrypt.sh

set -euo pipefail

p3=/dev/disk/by-partuuid/62e7354a-d265-4398-843b-d42f86510a8c
esp=/dev/disk/by-partuuid/d03c74bc-8aee-4e6b-8e80-cdbaa9b75515
header=/mnt/backup/t480-luks-header.img

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

die() {
	echo "$*" >&2
	exit 1
}

keyslots() {
	cryptsetup luksDump "$p3" | grep -cE '^\s+[0-9]+: luks2$'
}

step "1/7 Checks"
((EUID == 0)) || die "Run as root."
[[ -b $p3 && -b $esp ]] || die "The T480's partitions aren't here (PARTUUIDs not found)."
mountpoint -q /mnt/backup || die "Open the backup disk and mount it at /mnt/backup first (see the top of this script)."
[[ -d /mnt/backup/@home.bak ]] || die "No backup on /mnt/backup: run phase 20 first."
version=$(cryptsetup --version | awk '{print $2}')
printf '2.4\n%s\n' "$version" | sort -V -C || die "cryptsetup $version is too old; 2.4 or later."
# A re-run after a failure may find this script's own mounts under /mnt/root.
if lsblk -nro MOUNTPOINTS "$p3" | grep -v '^/mnt/root' | grep . >/dev/null; then
	die "p3 is mounted; unmount it first."
fi
mkdir -p /mnt/root /mnt/esp
if ! mountpoint -q /mnt/root/boot; then
	mount -o ro "$esp" /mnt/esp
	[[ -f /mnt/esp/grub/grub.cfg ]] || { umount /mnt/esp; die "No grub/grub.cfg on the ESP: run phase 21 first."; }
	umount /mnt/esp
fi

step "2/7 Shrink btrfs by 1 GiB, then encrypt p3 in place"
if ! cryptsetup isLuks "$p3"; then
	mount -o subvolid=5 "$p3" /mnt/root
	part=$(blockdev --getsize64 "$p3")
	fs=$(btrfs filesystem show --raw /mnt/root | awk '/devid/ {print $4}')
	((part - fs >= 64 * 1024 ** 2)) || btrfs filesystem resize -1G /mnt/root
	fs=$(btrfs filesystem show --raw /mnt/root | awk '/devid/ {print $4}')
	umount /mnt/root
	# --reduce-device-size takes the partition's last 32 MiB; the filesystem must end before them.
	((part - fs >= 64 * 1024 ** 2)) || die "btrfs didn't shrink ($fs of $part bytes)."
	echo "Choose the T480's disk passphrase (ASCII, US layout; for example 5 or 6 random words):"
	cryptsetup reencrypt --encrypt --type luks2 --reduce-device-size 32M "$p3"
elif cryptsetup luksDump "$p3" | grep 'online-reencrypt' >/dev/null; then
	echo "Carrying on with the interrupted encryption:"
	cryptsetup reencrypt --resume-only "$p3"
fi
! cryptsetup luksDump "$p3" | grep 'online-reencrypt' >/dev/null || die "The encryption isn't finished; run this again."

step "3/7 Recovery passphrase (a second keyslot)"
if (($(keyslots) < 2)); then
	alphabet=abcdefghijkmnpqrstuvwxyz23456789 # 32 symbols: no l, o, 0 or 1
	raw=
	for b in $(od -An -N32 -tu1 /dev/urandom); do raw+=${alphabet:b%32:1}; done
	recovery=
	for ((i = 0; i < 32; i += 4)); do recovery+=${raw:i:4}-; done
	recovery=${recovery%-}
	printf '\nRecovery passphrase (160 bits). Store it OFF the laptop now (your phone'"'"'s\npassword manager, or paper at home):\n\n    %s\n\n' "$recovery" >/dev/tty
	(umask 077 && printf %s "$recovery" >/run/t480-recovery)
	echo "Now the disk passphrase you chose, to add the recovery one:"
	cryptsetup luksAddKey "$p3" /run/t480-recovery
	rm -f /run/t480-recovery
	slot=$(cryptsetup luksDump "$p3" | awk '/^ +[0-9]+: luks2$/ {s = $1} END {sub(":", "", s); print s}')
	echo "Type the recovery passphrase back, from where you stored it:"
	until cryptsetup open --test-passphrase --key-slot "$slot" "$p3"; do
		echo "Not that one; try again (it's on the screen above)."
	done
	read -rp "Stored and checked. Press Enter to clear the screen. "
	clear
fi

step "4/7 Header backup onto the backup disk"
[[ -f $header ]] || cryptsetup luksHeaderBackup "$p3" --header-backup-file "$header"
ls -l "$header"

step "5/7 Open it, with TRIM stored in the header"
[[ -e /dev/mapper/root ]] || cryptsetup open --allow-discards --persistent "$p3" root
cryptsetup luksDump "$p3" | grep 'allow-discards' >/dev/null || cryptsetup refresh --allow-discards --persistent root

step "6/7 rd.luks.uuid= on the kernel line"
uuid=$(cryptsetup luksUUID "$p3")
mountpoint -q /mnt/root || mount -o subvol=@ /dev/mapper/root /mnt/root
mountpoint -q /mnt/root/boot || mount "$esp" /mnt/root/boot
grep -q '^GRUB_CMDLINE_LINUX=.*rd\.luks\.uuid' /mnt/root/etc/default/grub ||
	echo "GRUB_CMDLINE_LINUX=\"rd.luks.uuid=$uuid\"" >>/mnt/root/etc/default/grub
grep -q 'rd\.luks\.uuid' /mnt/root/boot/grub/grub.cfg ||
	sed -i -E "/^\s*linux\s/ s/\$/ rd.luks.uuid=$uuid/" /mnt/root/boot/grub/grub.cfg
grep '^GRUB_CMDLINE_LINUX' /mnt/root/etc/default/grub
grep -E '^\s*linux\s' /mnt/root/boot/grub/grub.cfg

step "7/7 Close everything"
umount /mnt/root/boot /mnt/root
cryptsetup close root
cryptsetup luksDump "$p3" >/mnt/backup/t480-luksDump.txt
sync
umount /mnt/backup
cryptsetup close t480-backup

cat <<'EOF'

Stage 2 complete. Unplug both USB disks and reboot. At the prompt, type the
disk passphrase (if the prompt never comes: at GRUB press e, add rd.auto=1
to the linux line, Ctrl-X). Then run phase 22.
EOF
