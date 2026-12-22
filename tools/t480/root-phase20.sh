#!/bin/bash
# omarchy-gentoo, phase 20 (root): back up the T480 before its disk is
# encrypted (Stage 0 of ~/audit-2026-11/s7-plan.md).
# - Makes the USB disk given as the argument an encrypted (LUKS2) btrfs disk,
#   unless an earlier run already did: it will hold the same logins as the
#   laptop.
# - Read-only snapshots of @, @home and @var (a consistent copy while the
#   system runs), sent to it; @snapshots (snapper's history) is not.
# - Copies the ESP, the plan and tools/t480/live-encrypt.sh, which Stage 2 runs
#   from this disk.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   lsblk -o NAME,SIZE,MODEL,TRAN     # the USB disk, e.g. sda
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase20.sh /dev/sdX 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase20.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
p3=/dev/disk/by-partuuid/62e7354a-d265-4398-843b-d42f86510a8c
esp=PARTUUID=d03c74bc-8aee-4e6b-8e80-cdbaa9b75515
dev=${1:-}

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

die() {
	echo "$*" >&2
	exit 1
}

step "1/5 Check the backup disk"
[[ -b $dev && $(lsblk -dno TYPE "$dev") == disk ]] || die "Usage: $0 /dev/sdX (the whole USB disk; see lsblk)"
[[ $(lsblk -dno TRAN "$dev") == usb ]] || die "$dev isn't a USB disk."
used=$(df -B1 --output=used / | tail -n 1)
(($(blockdev --getsize64 "$dev") > used * 5 / 4)) || die "$dev is too small: the laptop's disk holds $((used / 10 ** 9)) GB."
if lsblk -nro MOUNTPOINTS "$dev" | grep -v '^/mnt/backup$' | grep . >/dev/null; then
	die "Something on $dev is mounted; unmount it first."
fi
lsblk -o NAME,SIZE,MODEL,TRAN,FSTYPE "$dev"

step "2/5 Encrypt and format it (skipped if an earlier run did)"
if ! cryptsetup isLuks "$dev"; then
	read -rp "Erase everything on $dev ($(lsblk -dno MODEL "$dev")) for the backup? Type yes: " ok
	[[ $ok == yes ]] || exit 1
	wipefs -a "$dev" # both GPT copies too, so nothing "repairs" a table over the LUKS header
	echo "Choose the backup disk's passphrase (the live USB asks for it in Stage 2):"
	cryptsetup luksFormat --type luks2 --batch-mode --verify-passphrase "$dev"
	cryptsetup open "$dev" t480-backup
	mkfs.btrfs -L t480-backup /dev/mapper/t480-backup
fi
[[ -e /dev/mapper/t480-backup ]] || cryptsetup open "$dev" t480-backup
mkdir -p /mnt/backup /mnt/top
mountpoint -q /mnt/backup || mount -o compress=zstd /dev/mapper/t480-backup /mnt/backup

step "3/5 Snapshot @, @home and @var, and send them"
mountpoint -q /mnt/top || mount -o subvolid=5 "$p3" /mnt/top
for s in @ @home @var; do
	[[ -d /mnt/top/$s.bak ]] || btrfs subvolume snapshot -r "/mnt/top/$s" "/mnt/top/$s.bak"
	# A receive that was cut off leaves a subvolume without a Received UUID: redo it.
	if [[ -d /mnt/backup/$s.bak ]] && btrfs subvolume show "/mnt/backup/$s.bak" | grep 'Received UUID:\s*-$' >/dev/null; then
		btrfs subvolume delete "/mnt/backup/$s.bak"
	fi
	[[ -d /mnt/backup/$s.bak ]] || btrfs send --proto 2 --compressed-data "/mnt/top/$s.bak" | btrfs receive /mnt/backup
done
umount /mnt/top

step "4/5 Copy the ESP, the plan and the Stage 2 script"
mkdir -p /mnt/backup/efi
cp -r "$(findmnt -nro TARGET --source "$esp")/." /mnt/backup/efi/
cp /home/t480/audit-2026-11/s7-plan.md /mnt/backup/
install -m 0755 "$here/live-encrypt.sh" /mnt/backup/

step "5/5 Check it"
btrfs subvolume list /mnt/backup
ls -d /mnt/backup/@home.bak/t480/src/omarchy-gentoo/.git /mnt/backup/@.bak/etc/fstab /mnt/backup/efi/EFI/gentoo/grubx64.efi
df -h /mnt/backup
sync
umount /mnt/backup
cryptsetup close t480-backup

cat <<'EOF'

Phase 20 complete: the backup disk is closed and can be unplugged. The .bak
snapshots stay on the laptop until the encryption has worked (phase 22 says
how to delete them). Next: phase 21.
EOF
