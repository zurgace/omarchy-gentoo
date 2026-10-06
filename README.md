# omarchy-gentoo

Personal Portage overlay that runs [Omarchy](https://omarchy.org) (Hyprland +
Quickshell) on Gentoo with OpenRC and elogind, without systemd.

| Package | What it is |
|---|---|
| `gui-apps/omarchy` | Omarchy's release tree at `/usr/share/omarchy` and `/usr/bin/omarchy-*`, installed the way upstream's Arch packages do, plus the OpenRC compatibility layer in `files/openrc/` |
| `app-misc/gum-bin` | charmbracelet/gum (upstream binary); Omarchy's TUI prompts need it |
| `x11-misc/xdg-terminal-exec` | Default-terminal launcher behind Omarchy's `$TERMINAL` |

## OpenRC compatibility layer

- `omarchy-session` starts the session in place of `uwsm start`: it joins the
  OpenRC user D-Bus, runs first-login setup, then execs `start-hyprland`.
- `/usr/libexec/omarchy-openrc/shims`, on the session's PATH only: `uwsm`,
  `uwsm-app`, `systemctl` (subset), `systemd-run`, `systemd-cat`,
  `systemd-inhibit`, `journalctl` (subset), and `powerprofilesctl` (TLP's `tlpctl`).
- `omarchy-openrc-session-services` replaces Omarchy's systemd user units:
  sleep lock, bt-agent, internal-monitor recovery.
- The session bus and audio run as OpenRC user services:
  `dbus pipewire pipewire-pulse wireplumber`.
- `files/omarchy-*-openrc-autostart.patch` is the only change to upstream files.

## Workflow

Edit here, commit, then copy the overlay to the root-owned location Portage
reads (Portage runs ebuild code as root, so it must not be user-writable):

    sudo bash tools/sync-to-system.sh
    sudo emerge -1 gui-apps/omarchy

To move to a new Omarchy release, copy the ebuild to the new version, regenerate
the autostart patch if `default/hypr/autostart.lua` changed, and review the
release's `migrations/` for Arch-only steps.
