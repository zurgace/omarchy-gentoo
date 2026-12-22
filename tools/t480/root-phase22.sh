#!/bin/bash
# omarchy-gentoo, phase 22 (root): finish the T480's disk encryption on its
# first encrypted boot (Stage 3 of ~/audit-2026-11/s7-plan.md).
# - grub.cfg regenerated from /etc/default/grub (rd.luks.uuid=), as every
#   kernel update will; live-encrypt.sh had patched it by hand.
# - btrfs grows back over the GiB the live script freed.
# - Phase 21's way back goes (it can't read an encrypted disk): the old
#   /boot files hidden under the ESP's mount, the "gentoo-old" boot entry,
#   and the empty /efi.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase22.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase22.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

p3=/dev/disk/by-partuuid/62e7354a-d265-4398-843b-d42f86510a8c

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/5 Check that / is on LUKS2"
root=$(findmnt -nro SOURCE /)
root=${root%%[*} # btrfs adds [/@]
cryptsetup status "$root" | grep -E 'type:\s+LUKS2' >/dev/null || {
	echo "/ ($root) isn't on LUKS2: run live-encrypt.sh from the live USB first." >&2
	exit 1
}

step "2/5 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 22"

step "3/5 grub.cfg from /etc/default/grub"
grep '^GRUB_CMDLINE_LINUX=.*rd\.luks\.uuid' /etc/default/grub
grub-mkconfig -o /boot/grub/grub.cfg
grep -qE '^\s*linux\s.*rd\.luks\.uuid=' /boot/grub/grub.cfg && echo "grub.cfg has rd.luks.uuid="

step "4/5 Grow btrfs, drop phase 21's way back"
btrfs filesystem resize max /
mkdir -p /mnt/rootbind
mountpoint -q /mnt/rootbind || mount --bind / /mnt/rootbind # @ without the ESP over its /boot
find /mnt/rootbind/boot -mindepth 1 -delete
umount /mnt/rootbind
rmdir /mnt/rootbind
old=$(efibootmgr | sed -n 's/^Boot\([0-9A-F]\{4\}\)\*\{0,1\} gentoo-old\s.*/\1/p')
[[ -z $old ]] || efibootmgr -q --bootnum "$old" --delete-bootnum
rm -rf /boot/EFI/gentoo-old
if [[ -d /efi ]] && ! mountpoint -q /efi; then rmdir /efi; fi

step "5/5 Checks"
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS /dev/nvme0n1
cryptsetup status "$root" | grep -E 'type|cipher|keysize|flags'
cryptsetup luksDump "$p3" | grep -E 'Requirements|Flags|PBKDF|^\s+[0-9]+: luks2$'
swapon --show
efibootmgr | grep -E '^BootOrder|gentoo'

cat <<EOF

Phase 22 complete: the disk is encrypted. Left for you (s7-plan.md, Stage 4):
- Rotate the logins: gh auth login (and revoke the old token on GitHub),
  Claude Code logout/login, tailscale up --force-reauth, a new EXTRACT_TOKEN.
- Once you're happy, delete the backup snapshots on the laptop:
    mount -o subvolid=5 $root /mnt && btrfs subvolume delete /mnt/@.bak /mnt/@home.bak /mnt/@var.bak && umount /mnt
EOF
