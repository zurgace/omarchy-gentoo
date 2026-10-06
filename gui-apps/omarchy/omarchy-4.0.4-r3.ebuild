# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit xdg

DESCRIPTION="Omarchy desktop (Hyprland + Quickshell) for Gentoo with OpenRC and elogind"
HOMEPAGE="https://omarchy.org https://github.com/basecamp/omarchy"
SRC_URI="https://github.com/basecamp/omarchy/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/omarchy-${PV}"

LICENSE="MIT"
SLOT="0"
KEYWORDS="~amd64"

# Lean core: the desktop, its shell, and what Omarchy's scripts call at runtime.
# Optional apps (nautilus, neovim, btop, screen recorder, OCR, ...) are left out.
# foot >= 1.26: Omarchy's theme templates write [colors-dark] sections.
RDEPEND="
	app-misc/brightnessctl
	app-misc/gum-bin
	app-misc/jq
	dev-lang/perl
	dev-vcs/git
	gnome-base/dconf
	gnome-base/gnome-keyring
	>=gui-apps/foot-1.26
	gui-apps/grim
	gui-apps/hyprpicker
	gui-apps/hyprsunset
	>=gui-apps/quickshell-0.3.1[bluetooth,hyprland,layer-shell,mpris,networkmanager,notifications,pam,pipewire,policykit,screencopy,session-lock,sockets,toplevel-management,tray,upower,wayland]
	gui-apps/slurp
	gui-apps/wl-clipboard
	gui-apps/wtype
	gui-libs/xdg-desktop-portal-hyprland
	>=gui-wm/hyprland-0.56
	media-fonts/liberation-fonts
	media-fonts/nerdfonts[jetbrainsmono]
	media-fonts/symbols-nerd-font
	media-fonts/twemoji
	media-libs/libpulse
	media-video/pipewire
	media-video/wireplumber
	net-misc/networkmanager
	net-misc/socat
	net-wireless/bluez
	net-wireless/bluez-tools
	sys-apps/dbus
	>=sys-apps/openrc-0.60
	sys-apps/util-linux[caps]
	sys-apps/xdg-desktop-portal-gtk
	sys-auth/elogind
	sys-fs/inotify-tools
	sys-power/tlp[ppd]
	sys-power/upower
	x11-libs/libnotify
	x11-libs/libxkbcommon[tools]
	x11-misc/xdg-terminal-exec
	x11-misc/xdg-utils
"

PATCHES=(
	"${FILESDIR}"/${PN}-4.0.4-openrc-autostart.patch
)

src_install() {
	local omarchy=/usr/share/omarchy f

	# Commands live in /usr/bin and are mirrored into $OMARCHY_PATH/bin, as in
	# upstream's own package.
	for f in bin/*; do
		[[ -f ${f} ]] || continue
		dobin "${f}"
		dosym -r "/usr/bin/${f##*/}" "${omarchy}/bin/${f##*/}"
	done

	insinto ${omarchy}
	doins -r config default install migrations shell themes
	doins version logo.txt logo.svg icon.txt icon.png
	insinto ${omarchy}/applications
	doins applications/*.desktop
	# Keep the exec bit on the few helper scripts outside bin/.
	while IFS= read -r -d '' f; do
		fperms 0755 "${omarchy}/${f}"
	done < <(find config default install shell -type f -perm -u+x -print0 || die)

	# Omarchy's glyph font and fontconfig defaults (sans/serif -> Liberation,
	# monospace -> JetBrainsMono Nerd Font).
	insinto /usr/share/fonts/omarchy
	doins default/fonts/omarchy/omarchy.ttf
	insinto /usr/share/fontconfig/conf.avail
	doins default/fontconfig/conf.avail/50-omarchy.conf
	dosym -r /usr/share/fontconfig/conf.avail/50-omarchy.conf /etc/fonts/conf.d/50-omarchy.conf

	insinto /usr/share/xdg-terminal-exec
	doins default/xdg-terminal-exec/hyprland-xdg-terminals.list

	# SDDM greeter theme and compositor config. Activated by copying
	# /usr/share/omarchy-openrc/sddm/10-omarchy.conf into /etc/sddm.conf.d.
	insinto /usr/share/sddm/themes
	doins -r default/sddm/omarchy
	insinto /usr/share/sddm
	doins default/sddm/hyprland.lua
	insinto /usr/share/omarchy-openrc/sddm
	doins "${FILESDIR}"/openrc/sddm/{10-omarchy.conf,hyprland.lua}
	exeinto /usr/libexec/omarchy-openrc
	newexe "${FILESDIR}"/openrc/sddm/compositor sddm-compositor

	insinto /usr/share/icons/hicolor/256x256/apps
	newins icon.png omarchy.png
	insinto /usr/share/pixmaps
	newins icon.png omarchy.png

	# The /etc pieces that apply on Gentoo/OpenRC.
	insinto /etc/profile.d
	doins etc/profile.d/omarchy.sh
	# /etc/profile.env resets PATH in login shells, which the Omarchy shell uses
	# for every command it runs; put the OpenRC stand-ins back in Hyprland.
	newins "${FILESDIR}"/openrc/profile-omarchy-openrc.sh omarchy-openrc.sh
	insinto /etc/sysctl.d
	doins etc/sysctl.d/90-omarchy-file-watchers.conf
	# Lets theme switches recolor Brave/Chromium without a password prompt;
	# the rule only accepts a six-digit hex color argument.
	insinto /etc/sudoers.d
	insopts -m 0440
	doins etc/sudoers.d/omarchy-theme-browser
	insopts -m 0644

	# OpenRC/elogind compatibility layer: replaces uwsm and Omarchy's systemd
	# user units.
	exeinto /usr/libexec/omarchy-openrc/shims
	doexe "${FILESDIR}"/openrc/shims/*
	exeinto /usr/libexec/omarchy-openrc
	doexe "${FILESDIR}"/openrc/omarchy-openrc-{respawn,session-services,setup-user}
	dobin "${FILESDIR}"/openrc/omarchy-session
	insinto /usr/share/wayland-sessions
	doins "${FILESDIR}"/openrc/omarchy.desktop
	insinto /etc/elogind/logind.conf.d
	newins "${FILESDIR}"/openrc/logind-omarchy.conf 10-omarchy.conf
	insinto /etc/pam.d
	newins "${FILESDIR}"/openrc/pam-omarchy-lock-password omarchy-lock-password

	einstalldocs
}

pkg_postinst() {
	xdg_pkg_postinst
	if [[ -z ${ROOT} ]] && type -P fc-cache >/dev/null; then
		fc-cache -s
	fi

	elog "Log out and pick the \"Omarchy\" session in SDDM. The first login moves"
	elog "~/.config/hypr to ~/.config/hypr-legacy, backs up the configs it replaces"
	elog "under ~/.local/state/omarchy-openrc/, and seeds Omarchy's user configs."
	elog "Session log: ~/.local/state/omarchy-openrc/session.log"
	elog
	elog "Omarchy's login screen: copy /usr/share/omarchy-openrc/sddm/10-omarchy.conf"
	elog "into /etc/sddm.conf.d/ (delete it again to return to the X11 greeter)."
}

pkg_postrm() {
	xdg_pkg_postrm
	if [[ -z ${ROOT} ]] && type -P fc-cache >/dev/null; then
		fc-cache -s
	fi
}
