# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit shell-completion

MY_P="gum_${PV}_Linux_x86_64"

DESCRIPTION="Tool for glamorous shell scripts (upstream prebuilt binary)"
HOMEPAGE="https://github.com/charmbracelet/gum"
SRC_URI="https://github.com/charmbracelet/gum/releases/download/v${PV}/${MY_P}.tar.gz"
S="${WORKDIR}/${MY_P}"

LICENSE="MIT"
SLOT="0"
KEYWORDS="-* ~amd64"
RESTRICT="strip"

QA_PREBUILT="usr/bin/gum"

src_prepare() {
	default
	# Portage compresses man pages itself.
	gunzip manpages/gum.1.gz || die
}

src_install() {
	dobin gum
	doman manpages/gum.1
	newbashcomp completions/gum.bash gum
	newzshcomp completions/gum.zsh _gum
	dofishcomp completions/gum.fish
	einstalldocs
}
