# Maintaining this overlay

## Try a change

Portage runs ebuild code as root, so the copy it reads must not be writable by
a user. Edit a clone in your home, then copy it to `/var/db/repos/omarchy-gentoo`:

    sudo bash tools/sync-to-system.sh
    sudo emerge -1 gui-apps/omarchy

The next `emerge --sync` of a git-synced overlay puts the published version back.

## Move to a new Omarchy release

Copy the ebuild to the new version and bring its five patches along (the ebuild
names them by the release they were made for): regenerate the menu patch with
`tools/gen-menu-patch.py`, which fails if a menu row it hides was renamed, and
rebase the autostart, lock-screen, dual-battery and lean patches onto the new
tree. Update the version in the README too.

Run upstream's own tests (`test/shell.d`) against the installed image
(`ebuild ... install`, with `test/` and `etc/` copied in), since `src_prepare`
changes files too. They then differ from a pristine tree only where this port means to: `menu-test`
(the hidden crash-capture rows), `i18n-test` (Install > Extras, which upstream's
translations don't know, and the lock strings the Gentoo lock page doesn't show), `lock-poster-test` (no wallpaper on the lock
page), `lock-fingerprint-indicator-test` (upstream's lock page shrinks long
passwords' dots; the Gentoo page stops them at the box) and
`hyprland-jis-bindings-test` (Fcitx's Ctrl+Space is in a toggle). Don't run the whole suite
with your real HOME: some tests write to it (bar-test rewrites shell.json).

Then review the release's new `migrations/` by hand: nothing here runs them (upstream's `omarchy-update`
does, and stops at the first that fails, as the many that call pacman would).
Run the ones that apply as yourself, after the install, and mark each as done
with `touch ~/.local/state/omarchy/migrations/<name>.sh`.

`tools/test-extras.py` checks the extras dialog: what it suggests at 16 and
32 GB, and what it would run. Its packages can be checked with `emerge -p`.

## Test the installer on a clean system

`install.sh` has to work on a system that has nothing yet, which the machine you
develop on can't show. Unpack a current `stage3-amd64-openrc` tarball, enter it
as the handbook does, select the desktop profile, create a user, and follow the
README from step 2. Check at least that emerge asks for no keyword or USE
changes: when a dependency in GURU or hyproverlay moves on, it is
`portage/package.accept_keywords` or `portage/package.use` that needs the new line.

`tools/t480/` holds the one-time scripts for the author's own laptop. They are a
record, not tools.
