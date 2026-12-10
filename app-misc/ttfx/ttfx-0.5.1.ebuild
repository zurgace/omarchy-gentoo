# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

# From Cargo.lock (every registry crate, the Windows ones included: cargo
# resolves the whole lockfile offline).
CRATES="
	anstream@1.0.0
	anstyle@1.0.14
	anstyle-parse@1.0.0
	anstyle-query@1.1.5
	anstyle-wincon@3.0.11
	bitflags@2.13.1
	clap@4.6.6
	clap_builder@4.6.6
	clap_complete@4.6.9
	clap_derive@4.6.4
	clap_lex@1.1.0
	colorchoice@1.0.5
	errno@0.3.14
	heck@0.5.0
	is_terminal_polyfill@1.70.2
	libc@0.2.189
	linux-raw-sys@0.12.1
	once_cell_polyfill@1.70.2
	proc-macro2@1.0.107
	quote@1.0.47
	rustix@1.1.4
	strsim@0.11.1
	syn@3.0.3
	terminal_size@0.4.4
	unicode-ident@1.0.24
	unicode-width@0.2.2
	utf8parse@0.2.2
	windows-link@0.2.1
	windows-sys@0.61.2
"

inherit cargo shell-completion

DESCRIPTION="Terminal text effects, a Rust port of TerminalTextEffects (Omarchy's screensaver)"
HOMEPAGE="https://github.com/omacom-io/ttfx"
SRC_URI="
	https://github.com/omacom-io/ttfx/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz
	${CARGO_CRATE_URIS}
"

LICENSE="MIT"
# Dependent crate licenses
LICENSE+=" Apache-2.0 Apache-2.0-with-LLVM-exceptions MIT Unicode-3.0"
SLOT="0"
KEYWORDS="~amd64"

QA_FLAGS_IGNORED="usr/bin/ttfx"

src_prepare() {
	default
	# Portage strips (and splits debug info) itself.
	sed -i '/^strip = true$/d' Cargo.toml || die
}

src_install() {
	cargo_src_install

	local ttfx
	ttfx="$(cargo_target_dir)/ttfx"
	"${ttfx}" --print-completion bash > ttfx.bash || die
	"${ttfx}" --print-completion zsh > _ttfx || die
	newbashcomp ttfx.bash ttfx
	dozshcomp _ttfx

	dodoc README.md NOTICE
}
