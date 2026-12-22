#!/bin/bash
# omarchy-gentoo, phase 24 (root): omarchy-4.5.0-r1.
# - 4.5.0 deleted default/hypr/bindings/input-method.lua (Fcitx keys), but
#   default/hypr/omarchy.lua requires it by name, so Hyprland's config stopped
#   loading there (no tiling or menu keys after the reload). r1 keeps the file,
#   empty. Until it is in, ~/.local/state/default/hypr/bindings/input-method.lua
#   stands in for it (Claude removes that afterwards).
# - The 4.5 shell sizes the wallpaper with ImageMagick (not installed); the
#   probe never reports back, so the wallpaper isn't drawn. r1 uses ffprobe
#   (ffmpeg, already installed) and decodes it at screen size.
# Every step is idempotent, so it is safe to re-run after a failure.
#
#   sudo bash ~/src/omarchy-gentoo/tools/t480/root-phase24.sh 2>&1 | tee ~/src/omarchy-gentoo/tools/logs/phase24.log

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() {
	printf '\n\033[1;32m==> %s\033[0m\n' "$*"
}

step "1/3 Snapshot / with snapper (rollback point)"
snapper --config root create --cleanup-algorithm number --print-number \
	--description "before omarchy-gentoo phase 24"

step "2/3 Update the overlay copy (omarchy-4.5.0-r1)"
bash "$here/../sync-to-system.sh"

step "3/3 Install omarchy-4.5.0-r1"
omarchy-hyprland-reload-guard pause
trap 'omarchy-hyprland-reload-guard resume' EXIT
emerge --ask --verbose --oneshot gui-apps/omarchy
omarchy-hyprland-reload-guard resume
trap - EXIT
qlist -Iv gui-apps/omarchy

cat <<'EOF2'

Phase 24 complete. Tell Claude: it removes the stand-in, reloads Hyprland and
carries on with the shell and the 4.5 migrations.
EOF2
