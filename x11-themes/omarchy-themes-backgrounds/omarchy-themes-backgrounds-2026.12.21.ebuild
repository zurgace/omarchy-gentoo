# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

DESCRIPTION="Background stills for the built-in Omarchy themes (split out of Omarchy in 4.6)"
HOMEPAGE="https://github.com/omacom/omarchy-themes-backgrounds"
SRC_URI="https://github.com/omacom/omarchy-themes-backgrounds/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="MIT"
SLOT="0"
KEYWORDS="~amd64"

# The stills belonged to gui-apps/omarchy before 4.6. A weak blocker lets them
# move here in the same emerge that upgrades it: Portage hands the colliding
# files over instead of refusing the merge.
RDEPEND="!<gui-apps/omarchy-4.6"

src_install() {
	# As Arch's package: /usr/share/omarchy/themes/<theme>/backgrounds/<still>,
	# where omarchy-theme-set looks (OMARCHY_PACKAGED_THEMES_PATH).
	local still
	for still in */*; do
		[[ -f ${still} ]] || continue
		insinto "/usr/share/omarchy/themes/${still%%/*}/backgrounds"
		doins "${still}"
	done
}
