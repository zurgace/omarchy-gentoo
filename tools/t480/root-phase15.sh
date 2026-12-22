#!/bin/bash
# T480, phase 15 (root): get more out of 16 GB.
# - zswap: memory nothing has touched in a while is compressed with zstd and
#   kept in RAM (typically 3:1), and the coldest of it moves on to the 16 GB
#   swap partition. Until now the kernel could only free RAM by dropping file
#   cache or by writing pages to that partition uncompressed.
# - vm.swappiness 60 -> 100: with compression, swapping idle memory out costs
#   about as much as re-reading dropped file cache, so weigh the two equally.
# - MGLRU min_ttl_ms 0 -> 1000: when the memory used in the last second no
#   longer fits, the kernel's OOM killer ends one process (Brave marks its
#   tabs first in line) instead of the desktop freezing for minutes.
# Takes effect now and on every boot (OpenRC's local and sysctl services).
# Nothing is compiled or installed. To undo: delete the two files written
# below and reboot.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase15.sh

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/3 zswap (zstd) and MGLRU thrashing protection, at every boot"
cat >/etc/local.d/ram.start <<'EOF'
#!/bin/sh
# tools/t480/root-phase15.sh in omarchy-gentoo: compress cold memory before it
# reaches swap, and OOM-kill one process instead of thrashing.
# The compressor goes first: enabling zswap loads it (zstd is a module).
echo zstd >/sys/module/zswap/parameters/compressor
echo 1 >/sys/module/zswap/parameters/enabled
echo 1000 >/sys/kernel/mm/lru_gen/min_ttl_ms
EOF
chmod 755 /etc/local.d/ram.start
/etc/local.d/ram.start

step "2/3 vm.swappiness"
cat >/etc/sysctl.d/70-ram.conf <<'EOF'
# tools/t480/root-phase15.sh in omarchy-gentoo: zswap makes swapping idle memory
# cheap, so weigh it equally with dropping file cache.
vm.swappiness=100
EOF
sysctl -q -p /etc/sysctl.d/70-ram.conf

step "3/3 Check"
fail=0
check() { # name, file, expected
	local got
	got=$(<"$2")
	if [[ $got == "$3" ]]; then
		echo "ok   $1 = $got"
	else
		echo "WRONG $1 = $got (wanted $3)" >&2
		fail=1
	fi
}
check "zswap enabled" /sys/module/zswap/parameters/enabled Y
check "zswap compressor" /sys/module/zswap/parameters/compressor zstd
check "MGLRU min_ttl_ms" /sys/kernel/mm/lru_gen/min_ttl_ms 1000
check "vm.swappiness" /proc/sys/vm/swappiness 100
((fail == 0)) || exit 1

cat <<'EOF'

Phase 15 complete; no reboot needed. To see it work after a few hours of use
(Zswapped = memory held compressed, Zswap = the RAM it takes):
  grep -E '^(Zswap|Zswapped|SwapTotal|SwapFree)' /proc/meminfo
EOF
