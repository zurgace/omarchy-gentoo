# omarchy-gentoo

Personal Portage overlay that runs [Omarchy](https://omarchy.org) (Hyprland +
Quickshell) on Gentoo with OpenRC and elogind, without systemd.

| Package | What it is |
|---|---|
| `gui-apps/omarchy` | Omarchy's release tree at `/usr/share/omarchy` and `/usr/bin/omarchy-*`, installed the way upstream's Arch packages do, plus the OpenRC compatibility layer in `files/openrc/` |
| `app-misc/gum-bin` | charmbracelet/gum (upstream binary); Omarchy's TUI prompts need it |
| `x11-misc/xdg-terminal-exec` | Default-terminal launcher behind Omarchy's `$TERMINAL` |
| `app-misc/omarchy-screensaver` | omacom/omarchy-screensaver, Omarchy 4.6's native Wayland screensaver (Rust; ttfx effects built in) |
| `x11-themes/omarchy-themes-backgrounds` | The built-in themes' wallpapers, a package of their own since 4.6 |
| `app-misc/ttfx` | omacom-io/ttfx, the Rust port of TerminalTextEffects that drew 4.5's screensaver; nothing needs it since 4.6 |
| `app-portage/gentoo-update` | Updater in the style of CachyOS's cachy-update: tray icon, guided update in a terminal, and updates that can be paused and resumed, also across a shutdown |
| `virtual/notification-daemon` | ::gentoo's virtual plus `gui-apps/omarchy` as a provider (its shell is the notification daemon), so libnotify doesn't keep mako installed |

## OpenRC compatibility layer

- `omarchy-session` starts the session in place of `uwsm start`: it joins the
  OpenRC user D-Bus, runs first-login setup, then execs `start-hyprland`.
- `/usr/libexec/omarchy-openrc/shims`, on the session's PATH only: `uwsm`,
  `uwsm-app`, `systemctl` (subset), `systemd-run`, `systemd-cat`,
  `systemd-inhibit`, `journalctl` (subset), and `powerprofilesctl` (TLP's `tlpctl`).
- `omarchy-openrc-session-services` replaces Omarchy's systemd user units:
  sleep lock, bt-agent, internal-monitor recovery. It also starts whatever
  other packages put in `/usr/libexec/omarchy-openrc/session.d/` (gentoo-update's
  tray icon), restarting them if they exit.
- The session bus and audio run as OpenRC user services:
  `dbus pipewire pipewire-pulse wireplumber`.
- `files/omarchy-*-openrc-autostart.patch` is the only change to upstream files
  that the compatibility layer needs.

## Gentoo changes to upstream files

- `files/omarchy-*-gentoo-menu.patch` (from `tools/gen-menu-patch.py`) hides
  Arch-only menu rows; `files/openrc/replace/` swaps in Gentoo versions of the
  update and package scripts, and Omarchy 4.0's grim + slurp screenshot script
  (4.5's needs Omasnap, which pulls in Qt and Tesseract).
- Lean (this laptop has 16 GB): `files/omarchy-*-lean.patch` and the ebuild
  leave out the 4.5/4.6 pieces that would stay in memory all session. The dock is
  off (`"disabledPlugins": ["omarchy.dock"]` in `shell.json`; delete that entry
  to bring it back), and with it Super+M (minimized windows wait for the dock);
  Super+Alt+Space and Apps open the app list instead of the dock's grid. The
  default bar has no Elsewhen clock (it can still be added). The keyboard
  widget doesn't start the Python watcher for Fcitx input methods, Super+I and
  Ctrl+Space (Fcitx) are unbound, the herdr server isn't started, and the theme
  intro videos (which need owe, the video wallpaper engine) aren't installed.
  4.6's prewarmed hidden browser isn't started either.
- System settings from 4.5 that cost no memory: `/etc/sysctl.d/99-omarchy-sysctl.conf`
  (BBR + fq, reclaim and writeback tuning; its zram swappiness is commented out,
  so the machine's own setting stays in charge), `90-omarchy-arp.conf`, the
  kyber I/O scheduler (udev), NetworkManager's connectivity check for captive
  portals (`/etc/NetworkManager/conf.d/omarchy-connectivity.conf`, which asks
  ping.omacom.io), and the `omarchy:shift_caps_compose` XKB option in `/etc/xkb`.
- Login and lock screens, the screensaver and the floating terminals: GENTOO in
  Omarchy's lettering, from `tools/gen-gentoo-wordmark.py`. The SDDM theme shows
  `files/gentoo-wordmark.png`; `files/gentoo-wordmark.txt` replaces Omarchy's
  `logo.txt`, which Omarchy's floating terminals print on top and the first
  login copies to `~/.config/omarchy/branding/screensaver.txt` (Appearance >
  Branding > Screensaver > Restore Default copies it again).
  4.6 replaced SDDM with greetd and dropped its theme; this port keeps SDDM and
  carries 4.5.0's theme in `files/sddm/`.
  `files/omarchy-*-sddm-style-lock.patch` makes the lock screen draw the same
  page with the theme's images (so it doesn't keep the wallpaper decoded
  either). `tools/test-lock-view.sh` checks and renders the installed lock
  screen without locking the session.
- `files/omarchy-*-dual-battery.patch`, for the T480's two batteries: each gets
  its own bar widget, with its own icon, open mark and popup: `omarchy.power`
  for the internal one (BAT0) and a new `omarchy.power-2` for the removable one
  (BAT1), which hides when there is no second battery. `omarchy-battery-status
  --shell BATn` reports one battery for its popup; without a name, two
  batteries are reported together (the Super+Ctrl+Alt+B notification), not
  only the first. A `shell.json` of your own needs `{ "id": "omarchy.power-2" }`
  after `omarchy.power`; the default one has it. The patch updates upstream's
  tests to match; `tools/test-power-icons.sh` renders the widgets and their
  popups offscreen against the live batteries.

## gentoo-update

`app-portage/gentoo-update` replaces Omarchy's updater (`omarchy-update`,
Update > Omarchy, the bar's update icon).

- **Tray icon** (`gentoo-update tray`, a StatusNotifierItem with the Gentoo
  logo): up to date, N updates, checking, updating, paused, or needs attention,
  with a notification when updates turn up. Needs attention also covers the
  updates emerge leaves out while exiting 0: over a flag conflict, or over a
  dependency no repository has (e.g. one Gentoo renamed under an ebuild here,
  which makes emerge drop the rest of the update too). Left click opens the
  update window, middle click checks now, right click has the menu (pending
  list, pause, resume, discard, log). It runs nothing as root itself: the
  `gentoo-update` OpenRC service checks hourly (syncing at most once a day), and
  does its "check now" and "pause".
- **Update window** (`gentoo-update`, in foot): Arch-Update's `==>` steps: sync,
  Gentoo news, the package list (binary or compile, with build times from this
  machine's emerge.log, or a `?` guess from the source size), Proceed? [Y/n],
  emerge, then config files (dispatch-conf), depclean (asks first),
  @preserved-rebuild, services to restart, and a reboot notice for a new kernel.
  It asks for your password (sudo) when it first needs root, and keeps sudo's
  trust in that window fresh until it closes, so a long compile doesn't mean
  typing it again for the steps after it. Watching a running update and
  pausing it need no password.
- **Root helper** (`/usr/libexec/gentoo-update/gentoo-update-root`): the only
  part that runs as root. The update window runs it through sudo, with your
  password; there is no passwordless sudo rule. The `gentoo-update` OpenRC
  service runs it as a daemon (under supervise-daemon) that checks for updates
  and takes the tray's two requests, "check" and "pause", from a FIFO
  (`/run/gentoo-update/requests`, root:wheel 0620); nothing else written there
  is acted on. It runs the update as a background job in its own cgroup
  (`/sys/fs/cgroup/gentoo-update`) and keeps state in `/var/lib/gentoo-update`,
  logs in `/var/log/gentoo-update`.
- **Pause and resume**: pausing (Ctrl+C in the window, the tray menu, or
  shutting down, via the `gentoo-update` OpenRC service) lets a merge in
  progress finish, then interrupts emerge like Ctrl+C. The package being
  compiled keeps its build directory. Resuming finishes that package with
  `ebuild <ebuild> merge`, which reloads its saved environment and lets make or
  ninja carry on from the objects already built, then reruns the
  `emerge -uDN @world`. emerge can't resume it itself: its setup phase
  overwrites the saved environment. A saved build is started over instead if
  packages were merged or unmerged in the meantime, its USE flags or ebuild
  changed, or a newer version replaced it. After a power loss, the service's
  boot hook marks the job paused, and resuming repairs half-done merges first.
- A snapper snapshot of / is taken before each @world update, as before.

`tools/gen-gentoo-update-icons.py` draws the tray icons from the Nerd Font's
Gentoo glyph; `tools/test-gentoo-update-tray.sh` renders the running tray item
offscreen through Quickshell's tray client.

## Workflow

Edit here, commit, then copy the overlay to the root-owned location Portage
reads (Portage runs ebuild code as root, so it must not be user-writable):

    sudo bash tools/sync-to-system.sh
    sudo emerge -1 gui-apps/omarchy

To move to a new Omarchy release, copy the ebuild to the new version and bring
its five patches along (the ebuild names them by the release they were made
for): regenerate the menu patch with `tools/gen-menu-patch.py`, which fails if
a menu row it hides was renamed, and rebase the autostart, lock-screen,
dual-battery and lean patches onto the new tree. Run upstream's own tests
(`test/shell.d`) against the installed image (`ebuild ... install`, with
`test/` and `etc/` copied in), since `src_prepare` changes files too. They
then differ from a pristine tree only where this port means to: `menu-test`
(the hidden dock and crash-capture rows), `i18n-test` (the lock strings the
Gentoo lock page doesn't show), `lock-poster-test` (no wallpaper on the lock
page), `lock-fingerprint-indicator-test` (upstream's lock page shrinks long
passwords' dots; the Gentoo page stops them at the box) and
`hyprland-jis-bindings-test` (no Fcitx Ctrl+Space). Don't run the whole suite
with your real HOME: some tests write to it (bar-test rewrites shell.json). Then review the release's new
`migrations/` by hand: nothing here runs them (upstream's `omarchy-update`
does, and stops at the first that fails, as the many that call pacman would).
Run the ones that apply as yourself, after the install, and mark each as done
with `touch ~/.local/state/omarchy/migrations/<name>.sh`.

`tools/root-phase*.sh` are the one-time scripts each change to this laptop was
installed with (their output is in `tools/logs/`, which git ignores). They are
a record: don't run an old one again, as it would redo that day's cleanup
against today's system (phase 5 removes every kernel but the running one and
the fallback of that day).
