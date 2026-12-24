# How it works

What this port changes, and why. You don't need any of this to use it; the
[README](../README.md) covers that.

## OpenRC compatibility layer

- `omarchy-session` starts the session in place of `uwsm start`: it joins the
  OpenRC user D-Bus, runs first-login setup, then execs `start-hyprland`.
- `/usr/libexec/omarchy-openrc/shims`, on the session's PATH only: `uwsm`,
  `uwsm-app`, `systemctl` (subset), `systemd-run`, `systemd-cat`,
  `systemd-inhibit`, `journalctl` (subset), `powerprofilesctl` (TLP's `tlpctl`),
  and `folio` (Omarchy 4.6's file manager; opens Thunar).
- `omarchy-openrc-session-services` replaces Omarchy's systemd user units:
  sleep lock, bt-agent, internal-monitor recovery. It also starts whatever
  other packages put in `/usr/libexec/omarchy-openrc/session.d/` (gentoo-update's
  tray icon), restarting them if they exit (`tools/test-respawn.sh` checks that).
- The session bus and audio run as OpenRC user services:
  `dbus pipewire pipewire-pulse wireplumber`.
- `files/omarchy-*-openrc-autostart.patch` is the only change to upstream files
  that the compatibility layer needs.
- The first login (`omarchy-openrc-setup-user`) backs up the configs it replaces,
  seeds Omarchy's, and turns on the user services. It also has foot send
  Shift+Return as ESC CR, which Claude Code reads as a new line.
- SDDM's login page has no list of users or sessions: it logs in the user, and
  starts the session, that SDDM remembers. On a new system SDDM remembers
  neither, so `install.sh` writes both to `/var/lib/sddm/state.conf`.
- The keyboard layout comes from `XKBLAYOUT` (and `XKBVARIANT`) in
  `/etc/vconsole.conf`, as on Arch; Gentoo has no such file, so `install.sh`
  writes it.

## Gentoo changes to upstream files

- `files/omarchy-*-gentoo-menu.patch` (from `tools/gen-menu-patch.py`) hides
  Arch-only menu rows; `files/openrc/replace/` swaps in Gentoo versions of the
  update and package scripts, and Omarchy 4.0's grim + slurp screenshot script
  (4.5's needs Omasnap, which pulls in Qt and Tesseract).
- Extras: the package installs the desktop without what is optional or stays in
  memory all session, and `omarchy-extras` (Install > Extras, offered at the
  first login) adds it, so there is one build for every computer. Without them,
  through `files/omarchy-*-lean.patch` and the ebuild:
  - The dock is off (`"disabledPlugins": ["omarchy.dock"]` in `shell.json`). Super+M,
    which only makes sense with it, and Super+Alt+Space for its app grid come
    from a Hyprland toggle, `dock-keys`.
  - The default bar has no Elsewhen clock.
  - 4.6's prewarmed hidden browser and Fcitx run only while the toggles
    `browser-prewarm` and `input-methods` are on
    (`omarchy-openrc-session-services` starts them). `omarchy-session` sets
    Fcitx's environment, which is also what the bar's keyboard widget goes by
    before it starts its watcher; the keys are a Hyprland toggle too.
  - Apps are plain Portage packages. What they need beyond stable keywords goes
    to `/etc/portage/package.*/omarchy-extras`.

  The memory figures it shows were measured on Omarchy 4.6.1 in a hidden
  Hyprland session at 1920x1080 (Pss, 2026-12): the shell took 122 MB, 135 with
  the dock, 151 after its app grid had been opened, and 6 more with the world
  clocks; a hidden Brave with a new profile 294 (upstream says 380 for theirs);
  Fcitx 15 without an engine loaded, plus 19 for the widget's watcher
  (upstream's figure).

  Not on offer, since neither Gentoo nor GURU has them: video wallpapers and
  theme intros (owe), dictation, the herdr server, Folio, Aether and Omarchy's
  small apps. Local AI models are left out too: Ollama is packaged, but a model
  takes gigabytes, and nothing here has been tested with it.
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
- With snapper set up for / (a `root` config), each @world update takes a snapshot first.

`tools/gen-gentoo-update-icons.py` draws the tray icons from the Nerd Font's
Gentoo glyph; `tools/test-gentoo-update-tray.sh` renders the running tray item
offscreen through Quickshell's tray client.
