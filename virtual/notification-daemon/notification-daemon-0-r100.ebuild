# Copyright 1999-2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

DESCRIPTION="Virtual for notification daemon dbus service"
SLOT="0"
KEYWORDS="~amd64"
IUSE="gnome kde"

# ::gentoo's virtual plus gui-apps/omarchy, whose Quickshell shell owns
# org.freedesktop.Notifications. Without it, libnotify keeps another daemon
# installed (mako), which D-Bus activates in place of Omarchy's whenever the
# shell restarts.
RDEPEND="
	gnome? ( || ( x11-misc/notification-daemon
		gnome-base/gnome-shell ) )
	kde? ( kde-plasma/plasma-workspace )
	!gnome? ( !kde? ( || (
		gui-apps/omarchy
		x11-misc/notification-daemon
		gnome-extra/cinnamon
		gui-apps/mako
		xfce-extra/xfce4-notifyd
		x11-misc/notify-osd
		x11-misc/dunst
		>=x11-wm/awesome-3.4.4[dbus]
		x11-wm/enlightenment
		x11-misc/mate-notification-daemon
		lxqt-base/lxqt-notificationd
		net-misc/eventd[notification] ) ) )"
