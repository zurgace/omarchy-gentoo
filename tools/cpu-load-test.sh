#!/bin/bash
# All-core CPU load for N seconds (default 120), sampling every 2 s: clocks,
# package temperature, both copies of the sustained power limit (PL1 in the
# MSR and in MCHBAR/MMIO; the lower one wins), the TCC offset (throttling
# starts at 100 C minus this) and the kernel's thermal-throttle counters.
# Needs no root.
#   bash ~/src/omarchy-gentoo/tools/cpu-load-test.sh [seconds]

dur=${1:-120}
zone=$(for z in /sys/class/thermal/thermal_zone*; do [[ $(<"$z/type") == x86_pkg_temp ]] && echo "$z"; done)
tcc=$(for c in /sys/class/thermal/cooling_device*; do [[ $(<"$c/type") == "TCC Offset" ]] && echo "$c"; done)
msr=/sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw
mmio=/sys/class/powercap/intel-rapl-mmio:0/constraint_0_power_limit_uw

core_throttles() { cat /sys/devices/system/cpu/cpu[0-9]*/thermal_throttle/core_throttle_count | paste -sd+ | bc; }
pkg_throttles() { cat /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count; }
freqs() {
	cat /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq |
		awk '{s+=$1; if(min==""||$1<min)min=$1; if($1>max)max=$1} END{printf "%d %d %d", s/NR/1000, min/1000, max/1000}'
}
watts() { [[ -r $1 ]] && echo $(($(<"$1") / 1000000)) || echo -; }

c0=$(core_throttles)
p0=$(pkg_throttles)
echo "idle: $(($(<"$zone/temp") / 1000))C, clocks avg/min/max $(freqs) MHz"
for _ in $(seq "$(nproc)"); do timeout "$dur" sha256sum /dev/zero >/dev/null & done
start=$SECONDS
printf '%4s %6s %6s %6s %5s %6s %7s %4s %8s %7s\n' t avgMHz minMHz maxMHz temp MSRPL1 MMIOPL1 TCC coreThr pkgThr
while ((SECONDS - start < dur)); do
	read -r avg min max < <(freqs)
	printf '%4d %6d %6d %6d %5d %6s %7s %4s %8d %7d\n' $((SECONDS - start)) "$avg" "$min" "$max" \
		$(($(<"$zone/temp") / 1000)) "$(watts $msr)" "$(watts $mmio)" "$(<"$tcc/cur_state")" \
		$(($(core_throttles) - c0)) $(($(pkg_throttles) - p0))
	sleep 2
done
wait
sleep 8
echo "8 s after the load: $(($(<"$zone/temp") / 1000))C, clocks avg/min/max $(freqs) MHz"
