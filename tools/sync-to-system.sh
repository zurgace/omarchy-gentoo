#!/bin/bash
# Copy this overlay, root-owned, to /var/db/repos/omarchy-gentoo. Portage runs
# ebuild code as root, so the copy it reads must not be writable by a user.
#   sudo bash ~/src/omarchy-gentoo/tools/sync-to-system.sh

set -euo pipefail

if ((EUID != 0)); then
	echo "Run with sudo." >&2
	exit 1
fi

src=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
dst=/var/db/repos/omarchy-gentoo

mkdir -p "$dst"
rsync -a --delete --chown=root:root --chmod=D755,F644 \
	--exclude=.git --exclude=/tools/logs "$src"/ "$dst"/
echo "synced $src -> $dst"
