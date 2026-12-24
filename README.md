# Omarchy on Gentoo

[Omarchy](https://omarchy.org) is a beautiful, keyboard-driven desktop built on
Hyprland. It is made for Arch and systemd. This overlay brings it to **Gentoo
with OpenRC**: no systemd, and Portage does the installing.

![The Omarchy menu open over a sunset wallpaper, on a fresh Gentoo install](docs/desktop.webp)

You get Omarchy 4.6.1 with its bar, menus, 24 themes, lock screen and
screensaver, plus a Gentoo updater in the tray that can pause a long compile and
carry on after a reboot.

**On this page:** [Will it work for you?](#will-it-work-for-you) ·
[Install](#install) · [Your first ten minutes](#your-first-ten-minutes) ·
[Updating](#updating) · [Make it yours](#make-it-yours) ·
[If something goes wrong](#if-something-goes-wrong) · [Uninstall](#uninstall)

## Will it work for you?

| | You need |
|---|---|
| **System** | A working Gentoo install (the [handbook](https://wiki.gentoo.org/wiki/Handbook:AMD64), up to the first boot) with internet and a user of your own |
| **Processor** | 64-bit Intel or AMD (`amd64`) |
| **Init** | OpenRC. It won't work on systemd |
| **Graphics** | Intel is what it runs on every day. AMD should work the same way. NVIDIA is untested: read [Hyprland's NVIDIA page](https://wiki.hypr.land/Nvidia/) first |
| **Space and time** | About 5 GB of disk, and an hour on a 2018 laptop with Gentoo's binary packages |

This is one person's daily desktop, on a ThinkPad T480. The installer is tested
on a clean Gentoo stage3, which is where the picture above comes from. Other
hardware is new ground, so please
[open an issue](https://github.com/zurgace/omarchy-gentoo/issues) to say how it went.

## Install

Everything here runs as root, so start with `su -` (or `sudo -i`).

### 1. Bring Gentoo up to date, on a desktop profile

```sh
eselect profile set default/linux/amd64/23.0/desktop
emerge --sync
emerge --ask --update --deep --newuse @world
```

Already on a desktop profile (`eselect profile show`)? Skip the first line. If
you make snapshots or backups, now is the moment.

### 2. Add this overlay

```sh
emerge --ask --noreplace app-eselect/eselect-repository dev-vcs/git
eselect repository add omarchy-gentoo git https://github.com/zurgace/omarchy-gentoo.git
emaint sync --repo omarchy-gentoo
```

### 3. Run the installer

```sh
bash /var/db/repos/omarchy-gentoo/install.sh
```

It tells you what it is about to do and asks before it starts. Pressing Enter
accepts the suggested answer each time. It is [one readable
script](install.sh), so have a look first if you like:
`less /var/db/repos/omarchy-gentoo/install.sh`.

| It asks | What to answer |
|---|---|
| Your username | The account you'll log in with |
| Use binary packages? | **Yes**, unless you want to compile it all: on a fresh system, some 320 packages come ready-made and 55 are built here. With **no**, all of them are built, which takes many hours |
| Use Omarchy's login screen? | **Yes** for a computer with one user. **No** keeps you on the console. If you already use another login manager, it stays and you aren't asked |
| emerge's list: merge these packages? | **Yes**, then let it build. You can keep using the computer |
| Take dhcpcd (or another network service) out of startup? | **Yes**: NetworkManager takes over, and two of them would fight |
| Keyboard layout | `us`, `gb`, `de`, `fr`, ... The login screen uses it too |
| Let you use sudo? | **Yes**: the update and install menus need it. It always asks for your password |

If it stops halfway, nothing is lost: fix what it shows and run it again.

### 4. Reboot

```sh
reboot
```

Type your password at this screen, and Omarchy starts:

![The login screen: GENTOO in Omarchy's lettering above a password box](docs/login.png)

The first login takes a few seconds longer, while it sets up your account. Then a
window offers [the extras](#extras-and-what-they-cost-in-memory).

<details>
<summary><b>Rather do it by hand?</b> The same steps, without the script</summary>

```sh
# 1. Repositories
eselect repository enable guru hyproverlay
emaint sync --repo guru
emaint sync --repo hyproverlay

# 2. Portage settings: read them, they are short
cd /var/db/repos/omarchy-gentoo/portage
cp package.accept_keywords /etc/portage/package.accept_keywords/omarchy-gentoo
cp package.use /etc/portage/package.use/omarchy-gentoo

# 3. Omarchy, a file manager and the login screen
emerge --ask --getbinpkg gui-apps/omarchy xfce-base/thunar gui-apps/sddm gui-libs/display-manager-init

# 4. Services
rc-update add elogind boot
for s in dbus NetworkManager bluetooth tlp tlp-pd gentoo-update display-manager; do rc-update add $s default; done

# 5. Login screen. It has no list of users, so SDDM must be told who logs in.
sed -i 's/^DISPLAYMANAGER=.*/DISPLAYMANAGER="sddm"/' /etc/conf.d/display-manager
mkdir -p /etc/sddm.conf.d
cp /usr/share/omarchy-openrc/sddm/10-omarchy.conf /etc/sddm.conf.d/
printf '[Last]\nSession=/usr/share/wayland-sessions/omarchy.desktop\nUser=YOU\n' > /var/lib/sddm/state.conf
chown sddm:sddm /var/lib/sddm/state.conf

# 6. You: keyboard layout, sound without crackle, and sudo
echo 'XKBLAYOUT=us' > /etc/vconsole.conf
gpasswd -a YOU pipewire
gpasswd -a YOU wheel
echo '%wheel ALL=(ALL:ALL) ALL' > /etc/sudoers.d/10-wheel && chmod 440 /etc/sudoers.d/10-wheel
```

Take any other network service (`dhcpcd`, `net.eth0`, ...) out of startup with
`rc-update del`. Without the login screen, leave out SDDM and step 5, delete the
`sddm-gentoo-config` line from `package.use`, and start Omarchy from the console
with `omarchy-session`.

Building without binary packages on a system that has no desktop yet? Put
`dev-python/pillow -truetype` in a file in `/etc/portage/package.use/` until it
is done, to break a build loop.

</details>

## Your first ten minutes

**Super** is the Windows key. Three keys get you everywhere:

| Key | What it does |
|---|---|
| **Super + Space** | The Omarchy menu: apps, themes, settings, power |
| **Super + Return** | A terminal |
| **Super + K** | Every other key, searchable |

Then, in this order:

1. **Get online.** Wired just works. For Wi-Fi, press Super + Ctrl + N.
2. **Pick your extras.** Install > Extras in the menu, if you closed the window
   that offered them. Tick a browser at least, since none is installed:
   Super + Shift + B opens it.
3. **Pick a theme**: Super + Ctrl + T. Super + Ctrl + Space changes the wallpaper.

More keys worth knowing:

| Key | What it does |
|---|---|
| Super + Alt + Space | Apps |
| Super + 1, 2, 3 ... | Go to that workspace; with Shift, take the window along |
| Super + arrow keys | Move between windows |
| Super + W | Close the window |
| Super + F / Super + T | Full screen / floating |
| Super + Shift + F | Files |
| Print | Screenshot |
| Super + Ctrl + L | Lock |
| Super + Escape | Suspend, restart, shut down |

### Extras, and what they cost in memory

The install is the desktop itself. **Install > Extras** adds the rest of what
Omarchy has on Arch, or takes it away again. It suggests what suits your
computer: under 20 GB of memory, it leaves out everything that stays in memory
all session. You have the last word on each line.

| Stays in memory all session | Costs about | Suggested |
|---|---|---|
| Hidden browser, so Chrome or Brave opens instantly | 300 MB | 20 GB and up |
| Dock, with minimize (Super + M) and an app grid | 15 to 30 MB | 20 GB and up |
| World clocks in the bar | 6 MB | 20 GB and up |
| Docker; printing | a service each, not measured | 20 GB and up |
| Japanese, Korean or Chinese typing (Fcitx) | 35 MB | if you need it |

| Only takes disk space until you open it | |
|---|---|
| Terminal tools, Neovim, screen recording, copying text off the screen, ImageMagick and yt-dlp, network shares, fonts, LibreOffice, Firefox | always suggested |
| Google Chrome, Obsidian | not free software, so yours to choose |

A program you open costs memory like anywhere else: a browser with a few tabs
usually takes far more than the dock or the clocks.

[Omarchy's manual](https://learn.omacom.io/2/the-omarchy-manual) covers the
desktop itself. Where it says `pacman` or `yay`, use `emerge`, or
Install > Package in the menu, which searches Gentoo's packages.

## Updating

The Gentoo icon in the bar tells you when updates are waiting. Click it, look
over the list, and say yes. It updates all of Gentoo, Omarchy included.

- **Need to go?** Pause it from the icon's right-click menu, or just shut down.
  It picks the compile up where it stopped.
- **Prefer a terminal?** `omarchy update` does the same. So does plain
  `emerge --sync` and `emerge -uDN @world`; the icon is only a convenience.
- **Snapshots:** with [snapper](https://wiki.gentoo.org/wiki/Snapper) set up for
  `/`, each update takes one first.

## Make it yours

Your settings live in `~/.config/hypr` and `~/.config/omarchy`; updates leave
them alone.

- **Everything too big or too small?** Super + Ctrl + D sets the scale of each screen.
- **More of Omarchy, or less:** Install > Extras has the dock, more apps and
  input methods. Update > Time also needs `net-misc/chrony`.
- **Other keyboard variants:** add a line such as `XKBVARIANT=nodeadkeys` to
  `/etc/vconsole.conf`.
- **Your own words on the screensaver:** Appearance > Branding > Screensaver.

What else differs from Omarchy on Arch: menu rows that only make sense on Arch
are hidden, video wallpapers, dictation, Herdr and Omarchy's own small apps are
missing because nobody has packaged them for Gentoo, and Files opens Thunar. [How it works](docs/how-it-works.md) has the full list
and the reasons.

## If something goes wrong

**First: get to a console.** Ctrl + Alt + F3 gives you a plain login, whatever
the desktop is doing.

| What you see | What to do |
|---|---|
| emerge: "The following keyword changes" or "USE changes are necessary" | A dependency moved on since this page was tested. `emaint sync --repo omarchy-gentoo` may bring the fix. Otherwise let emerge write the change (`--autounmask-write`, then `dispatch-conf`), run the installer again, and please open an issue |
| emerge: "circular dependencies" | Run the installer again and say yes to binary packages |
| A package fails to build | Often too little memory: add `MAKEOPTS="-j2"` to `/etc/portage/make.conf` and run the installer again |
| No login screen, or it stays black | On the console, log in and type `omarchy-session`. The reason is in `/var/tmp/omarchy-sddm-greeter.log` |
| The login screen refuses your password | Check that `/var/lib/sddm/state.conf` names your user, and that `XKBLAYOUT` in `/etc/vconsole.conf` is your keyboard |
| The desktop doesn't start | Look in `~/.local/state/omarchy-openrc/session.log`, and `hyprland.log` next to it |
| No sound | `rc-status --user` should show dbus, pipewire, pipewire-pulse and wireplumber started. If not: `rc-service --user pipewire start` |
| No network after the reboot | `nmtui` connects from the console |
| Something broke in your settings | `/usr/libexec/omarchy-openrc/omarchy-openrc-setup-user --force` starts them afresh. The old ones go to `~/.local/state/omarchy-openrc/backup-...` |

Still stuck? [Open an issue](https://github.com/zurgace/omarchy-gentoo/issues)
with what you saw, those logs, and the output of `emerge --info`.

## Uninstall

As root:

```sh
rc-update del display-manager default
rm /etc/sddm.conf.d/10-omarchy.conf
emerge --noreplace net-misc/networkmanager app-admin/sudo   # keep your network and sudo
emerge --deselect gui-apps/omarchy xfce-base/thunar gui-apps/sddm gui-libs/display-manager-init
emerge --ask --depclean
rm /etc/portage/package.accept_keywords/omarchy-gentoo /etc/portage/package.use/omarchy-gentoo
eselect repository remove -f omarchy-gentoo
```

Read depclean's list before you say yes: it is long, about 370 packages if
Omarchy was your first desktop. To keep something on it, answer no and run
`emerge --noreplace` with its name first. The configs you had before Omarchy
are in `~/.local/state/omarchy-openrc/backup-...`.

## What's in the overlay

| Package | What it is |
|---|---|
| `gui-apps/omarchy` | Omarchy itself, with the layer that replaces systemd |
| `app-portage/gentoo-update` | The updater and its tray icon |
| `app-misc/omarchy-screensaver`, `x11-themes/omarchy-themes-backgrounds` | Omarchy's screensaver and wallpapers |
| `app-misc/gum-bin`, `x11-misc/xdg-terminal-exec` | Small tools Omarchy's scripts use |
| `virtual/notification-daemon` | Gentoo's own, plus Omarchy as a provider, so no second one is installed |

[How it works](docs/how-it-works.md) explains the OpenRC layer, every change to
Omarchy, and the updater. [Maintaining](docs/maintaining.md) is for working on
the overlay. Pull requests are welcome.

## License

[MIT](LICENSE), like Omarchy itself, with two exceptions: the ebuilds
(`*.ebuild`) are GPL-2, as is usual for Gentoo, and gentoo-update's icons, drawn
from the Gentoo logo, are [CC BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/).
The programs the ebuilds install have licenses of their own.

This is a community project, not affiliated with Gentoo or Omarchy. The Gentoo
name and logo are trademarks of the Gentoo Foundation. Thanks to
[Omarchy](https://github.com/omacom/omarchy),
[hyproverlay](https://codeberg.org/hyproverlay/hyproverlay) and
[GURU](https://wiki.gentoo.org/wiki/Project:GURU).
