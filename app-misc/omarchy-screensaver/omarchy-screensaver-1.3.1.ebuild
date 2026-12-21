# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

# From Cargo.lock (every registry crate: cargo resolves the whole lockfile offline).
CRATES="
	allocator-api2@0.2.21
	anstream@1.0.0
	anstyle-parse@1.0.0
	anstyle-query@1.1.5
	anstyle-wincon@3.0.11
	anstyle@1.0.14
	anyhow@1.0.104
	bitflags@2.13.1
	bytemuck@1.25.2
	bytemuck_derive@1.12.0
	calloop-wayland-source@0.4.1
	calloop@0.14.4
	cc@1.4.2
	cfg-if@1.0.4
	clap@4.6.6
	clap_builder@4.6.6
	clap_complete@4.6.9
	clap_derive@4.6.4
	clap_lex@1.1.0
	colorchoice@1.0.5
	concurrent-queue@2.5.0
	core_maths@0.1.1
	crossbeam-utils@0.8.22
	cursor-icon@1.2.0
	downcast-rs@1.2.1
	equivalent@1.0.2
	errno@0.3.14
	find-msvc-tools@0.1.10
	foldhash@0.1.5
	fontdue@0.9.4
	fs2@0.4.3
	hashbrown@0.15.5
	heck@0.5.0
	hermit-abi@0.5.2
	is_terminal_polyfill@1.70.2
	libc@0.2.189
	libm@0.2.16
	linux-raw-sys@0.12.1
	log@0.4.33
	memchr@2.8.3
	memmap2@0.9.11
	once_cell_polyfill@1.70.2
	pin-project-lite@0.2.17
	pkg-config@0.3.33
	polling@3.11.0
	proc-macro2@1.0.107
	quick-xml@0.41.0
	quote@1.0.47
	rustix@1.1.4
	shlex@2.0.1
	signal-hook-registry@1.4.8
	signal-hook@0.3.18
	slab@0.4.12
	smallvec@1.15.2
	smithay-client-toolkit@0.21.1
	strsim@0.11.1
	syn@3.0.3
	terminal_size@0.4.4
	thiserror-impl@2.0.20
	thiserror@2.0.20
	tracing-core@0.1.36
	tracing@0.1.44
	ttf-parser@0.25.1
	unicode-ident@1.0.24
	unicode-width@0.2.2
	utf8parse@0.2.2
	wayland-backend@0.3.16
	wayland-client@0.31.15
	wayland-csd-frame@0.3.0
	wayland-cursor@0.31.14
	wayland-protocols-experimental@20251230.0.3
	wayland-protocols-misc@0.3.12
	wayland-protocols-wlr@0.3.12
	wayland-protocols@0.32.13
	wayland-scanner@0.31.11
	wayland-sys@0.31.11
	winapi-i686-pc-windows-gnu@0.4.0
	winapi-x86_64-pc-windows-gnu@0.4.0
	winapi@0.3.9
	windows-link@0.2.1
	windows-sys@0.61.2
	xcursor@0.3.11
	xkbcommon@0.8.0
	xkeysym@0.2.1
"

# The ttfx library, pinned by Cargo.lock to tag v0.5.1 (app-misc/ttfx's version).
declare -A GIT_CRATES=(
	[ttfx]='https://github.com/omacom/ttfx;14ed2742596f0056b13e25d14a83ea851adc2294;ttfx-%commit%'
)

inherit cargo

DESCRIPTION="Native Wayland screensaver for Omarchy (omarchy-launch-screensaver runs it)"
HOMEPAGE="https://github.com/omacom/omarchy-screensaver"
SRC_URI="
	https://github.com/omacom/omarchy-screensaver/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz
	${CARGO_CRATE_URIS}
"

LICENSE="MIT"
# Dependent crate licenses
LICENSE+=" Apache-2.0 MIT Unicode-3.0 ZLIB"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	media-libs/fontconfig
	x11-libs/libxkbcommon
"
RDEPEND="${DEPEND}"
BDEPEND="virtual/pkgconfig"

QA_FLAGS_IGNORED="usr/lib/omarchy-screensaver/omarchy-screensaver"

src_prepare() {
	default
	# Portage strips (and splits debug info) itself.
	sed -i '/^strip = true$/d' Cargo.toml || die
}

src_install() {
	# Where Omarchy's omarchy-launch-screensaver looks for it (Arch's path too).
	exeinto /usr/lib/omarchy-screensaver
	newexe "$(cargo_target_dir)/omarchy-launch-screensaver" omarchy-screensaver
	dodoc README.md
}
