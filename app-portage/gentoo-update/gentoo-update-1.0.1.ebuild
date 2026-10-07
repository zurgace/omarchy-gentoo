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
	gui-apps/foot
	sys-apps/openrc
"

src_install() {
	# Plain scripts with the shebang pointed at ${EPYTHON}, not python-exec
	# wrappers: the sudo rule names the helper's path, and that should be the
	# script itself.
	cp "${FILESDIR}"/gentoo-update.py gentoo-update || die
	cp "${FILESDIR}"/gentoo-update-root.py gentoo-update-root || die
	python_fix_shebang gentoo-update gentoo-update-root
	dobin gentoo-update
	exeinto /usr/libexec/gentoo-update
	doexe gentoo-update-root

	# Pauses a running update at shutdown; marks a cut-off one at boot.
	newinitd "${FILESDIR}"/gentoo-update.initd gentoo-update

	# Lets the tray icon and the update window run the helper's fixed verbs.
	insinto /etc/sudoers.d
	insopts -m 0440
	newins "${FILESDIR}"/gentoo-update.sudoers gentoo-update
	insopts -m 0644

	# Tray icons: flat for the item's IconThemePath (Quickshell hands it to Qt
	# as a fallback search path), and in the icon theme for other hosts.
	insinto /usr/share/gentoo-update/icons
	doins "${FILESDIR}"/icons/*.svg
	insinto /usr/share/icons/hicolor/scalable/apps
	doins "${FILESDIR}"/icons/hicolor/scalable/apps/*.svg

	domenu "${FILESDIR}"/gentoo-update.desktop

	# The tray icon, started with each Omarchy session.
	exeinto /usr/libexec/omarchy-openrc/session.d
	newexe "${FILESDIR}"/gentoo-update-tray.session gentoo-update-tray

	keepdir /var/lib/gentoo-update /var/log/gentoo-update
}

pkg_postinst() {
	xdg_pkg_postinst
	if [[ -z ${REPLACING_VERSIONS} ]]; then
		elog "To pause a running update at shutdown and keep it for after boot:"
		elog "  rc-update add gentoo-update default"
		elog "  rc-service gentoo-update start"
		elog "The tray icon starts with your next Omarchy session; to start it"
		elog "now, run as yourself: setsid -f gentoo-update tray"
	fi
}
