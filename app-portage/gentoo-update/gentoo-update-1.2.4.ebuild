# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

PYTHON_COMPAT=( python3_{12..14} )

inherit desktop python-single-r1 xdg

DESCRIPTION="Updater for Gentoo in the style of cachy-update, with pausable, resumable compiles"
HOMEPAGE="https://wiki.gentoo.org/wiki/Handbook:AMD64/Working/Portage"
S="${WORKDIR}"

# Icons: the Gentoo logo (CC-BY-SA-2.5), from Symbols Nerd Font's glyph.
LICENSE="GPL-2 CC-BY-SA-2.5"
SLOT="0"
KEYWORDS="~amd64"
REQUIRED_USE="${PYTHON_REQUIRED_USE}"

RDEPEND="
	${PYTHON_DEPS}
	$(python_gen_cond_dep '
		dev-python/pygobject:3[${PYTHON_USEDEP}]
		sys-apps/portage[${PYTHON_USEDEP}]
	')
	app-admin/eselect
	app-admin/sudo
	gui-terms/foot
	sys-apps/openrc
"

src_install() {
	# Plain scripts with the shebang pointed at ${EPYTHON}, not python-exec
	# wrappers, which would drop the -I on the root helper's shebang (so that
	# no user's site-packages or .pth files are read by a process run as root).
	cp "${FILESDIR}"/gentoo-update.py gentoo-update || die
	cp "${FILESDIR}"/gentoo-update-root.py gentoo-update-root || die
	python_fix_shebang gentoo-update gentoo-update-root
	dobin gentoo-update
	exeinto /usr/libexec/gentoo-update
	doexe gentoo-update-root

	# Checks for updates in the background and takes the tray icon's
	# requests; pauses a running update at shutdown, marks a cut-off one at
	# boot. The update window runs the helper through sudo, with a password.
	newinitd "${FILESDIR}"/gentoo-update.initd gentoo-update

	# Tray icons: flat for the item's IconThemePath (Quickshell hands it to Qt
	# as a fallback search path), and in the icon theme for other hosts.
	insinto /usr/share/gentoo-update/icons
	doins "${FILESDIR}"/icons/*-symbolic.svg
	insinto /usr/share/icons/hicolor/scalable/apps
	doins "${FILESDIR}"/icons/*.svg

	domenu "${FILESDIR}"/gentoo-update.desktop

	# The tray icon, started with each Omarchy session.
	exeinto /usr/libexec/omarchy-openrc/session.d
	newexe "${FILESDIR}"/gentoo-update-tray.session gentoo-update-tray

	keepdir /var/lib/gentoo-update /var/log/gentoo-update
}

pkg_postinst() {
	xdg_pkg_postinst
	if [[ -z ${REPLACING_VERSIONS} ]]; then
		elog "To check for updates in the background, and to pause a running update"
		elog "at shutdown so it carries on after boot:"
		elog "  rc-update add gentoo-update default"
		elog "  rc-service gentoo-update start"
		elog "The tray icon starts with your next Omarchy session; to start it"
		elog "now, run as yourself: setsid -f gentoo-update tray"
	else
		elog "The service and the tray icon keep running the old version until you"
		elog "run \`rc-service gentoo-update restart\` and log out and back in."
	fi
}
