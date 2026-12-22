#!/bin/bash
# Check omarchy-openrc-respawn without touching the session: it starts a program
# again, doesn't poll, and stops with Hyprland. A plain sleep stands in for
# Hyprland, found through a fake pgrep.
#
#   tools/test-respawn.sh

set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
respawn=$here/../gui-apps/omarchy/files/openrc/omarchy-openrc-respawn
tmp=$(mktemp -d "${TMPDIR:-/tmp}/omarchy-respawn.XXXXXX")
export XDG_STATE_HOME=$tmp hypr=
pgrep() { echo "$hypr"; }
export -f pgrep
trap 'kill $hypr 2>/dev/null || true; rm -rf "$tmp"' EXIT

fail() { echo "FAIL $*" >&2; exit 1; }
soon() { # CHECK...: true once the check passes, within 8s
	for _ in {1..80}; do "$@" 2>/dev/null && return; sleep 0.1; done
	return 1
}
gone() { ! kill -0 "$1"; }
starts() { [[ $(wc -l <"$tmp/pids") == "$1" ]]; }
watching() {
	for p in $(ps -o pid= --ppid "$respawner"); do ps -o comm= --ppid "$p" || true; done | grep -qx waitpid
}
start() {
	sleep 300 &
	hypr=$!
	: >"$tmp/pids"
	bash "$respawn" test bash -c 'echo $$ >>"$XDG_STATE_HOME/pids"; exec sleep 300' &
	respawner=$!
	soon starts 1 || fail "the program didn't start"
}

start
soon watching || fail "not waiting with waitpid"
kill "$(tail -n1 "$tmp/pids")"
soon starts 2 || fail "a program that ended wasn't started again"
soon watching || fail "not waiting with waitpid after a restart"
kill "$hypr"
soon gone "$respawner" || fail "the respawner outlived Hyprland"
soon gone "$(tail -n1 "$tmp/pids")" || fail "the program outlived Hyprland"

start
kill "$respawner"
soon gone "$respawner" || fail "the respawner ignored TERM"
soon gone "$(tail -n1 "$tmp/pids")" || fail "the program outlived its respawner"

echo "ok   respawn"
