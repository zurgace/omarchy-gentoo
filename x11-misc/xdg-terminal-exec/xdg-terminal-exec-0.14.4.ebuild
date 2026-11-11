# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

DESCRIPTION="Reference implementation of the proposed XDG default terminal execution spec"
HOMEPAGE="https://github.com/Vladimir-csp/xdg-terminal-exec"
SRC_URI="https://github.com/Vladimir-csp/xdg-terminal-exec/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="~amd64"

# The Makefile only renders the man page with scdoc; the tool is a POSIX sh script.
src_compile() { :; }

src_install() {
	dobin xdg-terminal-exec
	einstalldocs
}
