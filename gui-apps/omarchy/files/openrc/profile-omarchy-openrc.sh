# omarchy-gentoo: /etc/profile.env resets PATH in every login shell, and the
# Omarchy shell runs its commands through `bash -lc`. Inside a Hyprland session,
# put the OpenRC stand-ins for uwsm/systemd tools back on PATH.
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] && [ -d /usr/libexec/omarchy-openrc/shims ]; then
	case ":${PATH}:" in
		*:/usr/libexec/omarchy-openrc/shims:*) ;;
		*) PATH="/usr/libexec/omarchy-openrc/shims:${PATH}" ;;
	esac
	export PATH
fi
