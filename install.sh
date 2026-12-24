#!/bin/bash
# Install Omarchy on Gentoo with OpenRC. Run it as root from the synced overlay:
#
#   bash /var/db/repos/omarchy-gentoo/install.sh [your-username]
#
# It says what it will do and asks first, emerge shows its list before it builds
# anything, and nothing takes over the running system until you reboot. If it
# stops halfway, fix the cause and run it again: finished steps are skipped.

set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
note() { printf '    %s\n' "$*"; }
die() {
	printf '\n\033[1;31m!!! %s\033[0m\n' "$1" >&2
	shift
	(($# == 0)) || printf '    %s\n' "$@" >&2
	exit 1
}
ask() { # Enter means yes
	local reply
	read -rp "    $1 [Y/n] " reply || die "No answer, so nothing more was done."
	[[ ${reply:-y} == [Yy]* ]]
}
in_runlevel() { compgen -G "/etc/runlevels/*/$1" >/dev/null; }

# --- Can this system run it? ---------------------------------------------------

((EUID == 0)) || die "Run this as root:" "su -c 'bash $here/install.sh $USER'"
[[ $(uname -m) == x86_64 ]] || die "This overlay is for amd64 only."
use=" $(portageq envvar USE) "
if [[ -d /run/systemd/system || $use == *" systemd "* ]]; then
	die "This is a systemd system. This port is for OpenRC; on systemd, its session won't work."
fi
for flag in dbus elogind wayland; do
	[[ $use == *" $flag "* ]] || die "The '$flag' USE flag is off, so this isn't a desktop profile." \
		"Switch to one, then run this again:" \
		"  eselect profile set default/linux/amd64/23.0/desktop"
done

user=${1:-${SUDO_USER:-}}
[[ -n $user ]] || read -rp "Your username (who will use the desktop): " user
uid=$(id -u -- "$user" 2>/dev/null) || die "There is no user '$user'. Create one first:" \
	"  useradd -m -G wheel,audio,video -s /bin/bash $user && passwd $user"
((uid >= 1000)) || die "'$user' is a system account. Name the user who will use the desktop:" \
	"  bash $here/install.sh your-username"

# The login manager in use, if any.
login_manager=
if in_runlevel display-manager; then
	login_manager=$(. /etc/conf.d/display-manager && echo "${DISPLAYMANAGER:-}")
elif in_runlevel greetd; then
	login_manager=greetd
fi

# --- Say what will happen, and ask ---------------------------------------------

cat <<EOF

Omarchy for Gentoo, for the user '$user'. This will:

  1. add the GURU and hyproverlay repositories (Hyprland and friends)
  2. write /etc/portage/package.{accept_keywords,use}/omarchy-gentoo
  3. build and install Omarchy, after showing you emerge's list
  4. start its services at boot: NetworkManager, Bluetooth, TLP, the updater
  5. set up the login screen, the keyboard layout and '$user'
EOF
echo
ask "Go ahead?" || exit 0

emerge_opts=(--ask --verbose)
binaries=1
if [[ " $(portageq envvar FEATURES) " != *" getbinpkg "* ]]; then
	if ask "Use Gentoo's signed binary packages where they fit? Much faster."; then
		emerge_opts+=(--getbinpkg)
		export FEATURES="${FEATURES:-} binpkg-request-signature"
	else
		binaries=0
	fi
fi

login_screen=1
case $login_manager in
'' | xdm | sddm) ask "Use Omarchy's login screen (SDDM)? It only logs in '$user'." || login_screen=0 ;;
*) login_screen=0 ;; # someone else's login manager stays
esac

trap 'printf "\n\033[1;31m!!! Stopped at: %s\033[0m\n    Nothing is lost. Once the cause above is fixed, run this script again.\n" "$BASH_COMMAND" >&2' ERR

# --- 1. Repositories -------------------------------------------------------------

step "1/5 Repositories"
missing=()
for repo in guru hyproverlay; do
	[[ -n $(portageq get_repo_path / "$repo") ]] || missing+=("$repo")
done
if ((${#missing[@]})); then
	emerge "${emerge_opts[@]}" --noreplace app-eselect/eselect-repository dev-vcs/git
	eselect repository enable "${missing[@]}"
	for repo in "${missing[@]}"; do
		emaint sync --repo "$repo"
	done
else
	note "GURU and hyproverlay are already there."
fi

# --- 2. Portage settings -----------------------------------------------------------

step "2/5 Portage settings"
for kind in package.accept_keywords package.use; do
	dir=/etc/portage/$kind
	[[ ! -f $dir ]] || die "$dir is a file; this needs it to be a directory. Turn it into one:" \
		"  mv $dir $dir.old && mkdir $dir && mv $dir.old $dir/local"
	mkdir -p "$dir"
	if [[ -e $dir/omarchy-gentoo ]]; then
		note "Keeping your $dir/omarchy-gentoo"
	else
		install -m 0644 "$here/portage/$kind" "$dir/omarchy-gentoo"
		note "Wrote $dir/omarchy-gentoo"
	fi
done
# This flag would leave an SDDM that keeps its own login page without a compositor.
((login_screen)) || sed -i '/^# Omarchy.s login screen/d; /^gui-apps\/sddm-gentoo-config /d' \
	/etc/portage/package.use/omarchy-gentoo

# --- 3. Omarchy --------------------------------------------------------------------

step "3/5 Build and install (look over the list, then answer emerge)"
packages=(gui-apps/omarchy xfce-base/thunar)
((!login_screen)) || packages+=(gui-apps/sddm gui-libs/display-manager-init)
if ((!binaries)) && ! portageq has_version / dev-python/pillow; then
	# Without a desktop installed yet, docutils > pillow > harfbuzz > glib >
	# docutils is a build loop. This breaks it, for this run only.
	bootstrap=/etc/portage/package.use/zz-omarchy-bootstrap
	trap 'rm -f "$bootstrap"' EXIT
	echo "dev-python/pillow -truetype" >"$bootstrap"
fi
emerge "${emerge_opts[@]}" --noreplace "${packages[@]}"

# --- 4. Services -------------------------------------------------------------------

step "4/5 Services, from the next boot"
start_at_boot() {
	in_runlevel "$1" || rc-update add "$1" "${2:-default}"
}
start_at_boot elogind boot
for service in dbus NetworkManager bluetooth tlp tlp-pd gentoo-update; do
	start_at_boot "$service"
done

# Two network managers would fight over the same interfaces.
others=()
for link in /etc/runlevels/{boot,default}/{dhcpcd,net.*,wpa_supplicant,iwd,connman}; do
	[[ -L $link && $link != */net.lo ]] && others+=("$link")
done
if ((${#others[@]})); then
	note "NetworkManager will run the network after the reboot. Wired connections come up"
	note "by themselves; pick your Wi-Fi again from the bar. Also starting at boot: ${others[*]##*/}"
	if ask "Take ${others[*]##*/} out of startup, so they don't fight?"; then
		for link in "${others[@]}"; do
			rc-update del "${link##*/}" "$(basename "${link%/*}")"
		done
	fi
fi

# --- 5. Login screen, keyboard and user ----------------------------------------------

step "5/5 Login screen, keyboard and user"
if ((login_screen)); then
	sed -i 's/^DISPLAYMANAGER=.*/DISPLAYMANAGER="sddm"/' /etc/conf.d/display-manager
	install -D -m 0644 /usr/share/omarchy-openrc/sddm/10-omarchy.conf /etc/sddm.conf.d/10-omarchy.conf
	# The page has no list of users or sessions: it logs in whoever SDDM remembers,
	# into the session it remembers. On a new system that is nobody, into Hyprland.
	install -o sddm -g sddm -m 0644 /dev/stdin /var/lib/sddm/state.conf <<-EOF
		[Last]
		Session=/usr/share/wayland-sessions/omarchy.desktop
		User=$user
	EOF
	start_at_boot display-manager
	note "SDDM shows Omarchy's login screen, for '$user'."
fi

# Omarchy reads the keyboard layout from here, the login screen included, where
# a wrong one means a password that can't be typed.
known_layout() {
	[[ -n $1 ]] && awk -v layout="$1" '/^!/ { list = $2 == "layout" } list && $1 == layout { found = 1 } END { exit !found }' \
		/usr/share/X11/xkb/rules/base.lst
}
if ! grep -qs '^XKBLAYOUT=' /etc/vconsole.conf; then
	layout=
	until known_layout "$layout"; do
		read -rp "    Keyboard layout (us, gb, de, fr, ...) [us] " layout || die "No answer, so it stopped here."
		layout=${layout:-us}
	done
	echo "XKBLAYOUT=$layout" >>/etc/vconsole.conf
fi

# PipeWire's group may use realtime scheduling, for sound that doesn't crackle.
gpasswd -a "$user" pipewire

if ! id -nG "$user" | grep -qw wheel || ! sudo -l -U "$user" | grep -q '(ALL'; then
	note "Omarchy's menus for updating and installing need admin rights."
	if ask "Let '$user' use sudo, with their own password (group wheel)?"; then
		gpasswd -a "$user" wheel
		echo '%wheel ALL=(ALL:ALL) ALL' | install -m 0440 /dev/stdin /etc/sudoers.d/10-wheel
		visudo -cq || { rm -f /etc/sudoers.d/10-wheel; die "sudo rejected its new rule, so it was removed."; }
	fi
fi

step "Done. Now reboot."
if ((login_screen)); then
	note "Log in as '$user' and Omarchy starts."
elif [[ -n $login_manager ]]; then
	note "At the $login_manager login, pick \"Omarchy\" from the list of sessions."
else
	note "Log in as '$user' on the console and type: omarchy-session"
fi
note "Super+Space opens the menu, Super+Return a terminal, Super+K lists every key."
note "The first login offers the extras: a browser, more apps, the dock. Install > Extras later on."
note "If anything goes wrong: https://github.com/zurgace/omarchy-gentoo#if-something-goes-wrong"
