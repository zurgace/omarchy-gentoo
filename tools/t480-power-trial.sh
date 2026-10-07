#!/bin/bash
# T480 power-limit trial (root), lasting until the next reboot:
#  - raise the firmware's 15 W sustained power limit in MCHBAR (MMIO) to the
#    25 W it puts in the CPU's MSR; the lower of the two is what applies
#  - move the start of thermal throttling from 70 C (TCC offset 30) to 90 C
# then rerun the 2-minute load test to compare with the stock settings.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480-power-trial.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/power-trial.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
msr=/sys/class/powercap/intel-rapl:0
mmio=/sys/class/powercap/intel-rapl-mmio:0
tcc=$(for c in /sys/class/thermal/cooling_device*; do [[ $(<"$c/type") == "TCC Offset" ]] && echo "$c"; done)
[[ -n $tcc && -d $mmio ]] || { echo "TCC offset or MMIO RAPL interface not found" >&2; exit 1; }

show() {
	printf 'MSR PL1 %s W, MMIO PL1 %s W, TCC offset %s (throttling from %s C)\n' \
		$(($(<"$msr/constraint_0_power_limit_uw") / 1000000)) \
		$(($(<"$mmio/constraint_0_power_limit_uw") / 1000000)) \
		"$(<"$tcc/cur_state")" $((100 - $(<"$tcc/cur_state")))
}

echo "Stock:  $(show)"
cat "$msr/constraint_0_power_limit_uw" >"$mmio/constraint_0_power_limit_uw"
echo 10 >"$tcc/cur_state"
echo "Trial:  $(show)"

echo
echo "Checking for 20 s whether the firmware puts its values back..."
for _ in $(seq 10); do
	sleep 2
	echo "        $(show)"
done

echo
echo "Load test with the trial settings (2 minutes, fans will spin up):"
bash "$here/cpu-load-test.sh" 120

echo
echo "Now:    $(show)"
echo "These settings last until the next reboot."
