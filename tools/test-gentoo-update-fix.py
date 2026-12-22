#!/usr/bin/python3
"""Tests for gentoo-update's `fix-list` / `fix-apply` (the root helper), and
for how it reads the updates emerge skips over a dependency conflict (also
from the update logs in /var/log/gentoo-update) and the packages that failed.

  tools/test-gentoo-update-fix.py          # parsing and applying, instant
  tools/test-gentoo-update-fix.py --live   # also: break a copy of /etc/portage the way
                                           # package.use/lutris once did, and have
                                           # simulate_fix() find the way out (minutes)

Runs as the user and touches nothing outside a temp dir: emerge only pretends,
against a scratch PORTAGE_CONFIGROOT.
"""
import importlib.machinery
import importlib.util
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="test-gentoo-update-fix-"))
os.environ["GENTOO_UPDATE_RUN_DIR"] = str(tmp / "run")
os.environ["GENTOO_UPDATE_STATE_DIR"] = str(tmp / "state")
os.environ["GENTOO_UPDATE_PORTAGE_ETC"] = str(tmp / "etc-portage")
path = here.parent / "app-portage/gentoo-update/files/gentoo-update-root.py"
loader = importlib.machinery.SourceFileLoader("root", str(path))
root = importlib.util.module_from_spec(importlib.util.spec_from_loader("root", loader))
loader.exec_module(root)

# --- use_changes: text taken from real emerge failures ----------------------

AUTOUNMASK = """\
The following USE changes are necessary to proceed:
 (see "package.use" in the portage(5) man page for more details)
# required by media-libs/libpulse-17.0::gentoo
# required by gui-apps/omarchy-4.0.4-r9::omarchy-gentoo
# required by @selected
# required by @world (argument)
>=media-libs/libwebp-1.6.0 abi_x86_32
# required by x11-libs/gtk+-3.24.52::gentoo
=x11-libs/gtk+-3.24.52 -cups wayland
# required by media-libs/mesa-26.1.8::gentoo
>=dev-lang/rust-bin-1.98.1 abi_x86_32

The following keyword changes are necessary to proceed:
 (see "package.accept_keywords" in the portage(5) man page for more details)
# required by foo
=dev-libs/foo-1.0 ~amd64

 * In order to avoid wasting time, backtracking has terminated early
!!! The following binary packages have been ignored due to non matching USE:

    =media-libs/fontconfig-2.18.3 -abi_x86_32
"""
assert root.use_changes(AUTOUNMASK) == [
    ">=media-libs/libwebp-1.6.0 abi_x86_32",
    "=x11-libs/gtk+-3.24.52 -cups wayland",
    ">=dev-lang/rust-bin-1.98.1 abi_x86_32",
], root.use_changes(AUTOUNMASK)

CHANGE_USE = """\
emerge: there are no ebuilds built with USE flags to satisfy ">=dev-libs/wayland-1.2.0[abi_x86_32(-)?]".
!!! One of the following packages is required to complete your request:
- x11-libs/libxkbcommon-1.13.2::gentoo (Change USE: -abi_x86_32)
- dev-libs/wayland-1.25.0-r1::gentoo (Change USE: +abi_x86_32)
(dependency required by "x11-libs/libxkbcommon-1.13.2::gentoo" [ebuild])
(dependency required by "@world" [argument])
"""
assert root.use_changes(CHANGE_USE) == ["dev-libs/wayland abi_x86_32"], root.use_changes(CHANGE_USE)
ONLY_OFF = CHANGE_USE.replace("+abi_x86_32", "-abi_x86_32")
assert root.use_changes(ONLY_OFF) == ["x11-libs/libxkbcommon -abi_x86_32"], root.use_changes(ONLY_OFF)
assert root.use_changes("emerge: there are no ebuilds to satisfy \"foo/bar\".\n") == []
assert root.use_changes("The following mask changes are necessary to proceed:\n=a/b-1 foo\n") == []

# --- fix-apply: the hash guards what is written; applying twice adds nothing ---

use_dir = tmp / "etc-portage" / "package.use"
use_dir.mkdir(parents=True)
(use_dir / "lutris").write_text("media-libs/libsdl2 abi_x86_32\n")
lines = ["dev-libs/wayland abi_x86_32", ">=dev-libs/glib-2.88 abi_x86_32"]
root.write_json(root.FIX, {"lines": lines, "hash": "0123456789abcdef", "time": root.now()})

class Args:  # noqa: D101
    hash = "ffffffffffffffff"

assert root.cmd_fix_apply(Args) == 1 and not (use_dir / root.FIX_FILE).exists()  # wrong hash
Args.hash = "0123456789abcdef"
assert root.cmd_fix_apply(Args) == 0
written = (use_dir / root.FIX_FILE).read_text().splitlines()
assert written[0].startswith("#") and set(lines) <= set(written), written
assert root.cmd_fix_apply(Args) == 0 and (use_dir / root.FIX_FILE).read_text().splitlines() == written
assert not [p for p in use_dir.iterdir() if p.name.startswith(".")]  # no temp file left behind
root.write_json(root.FIX, {"lines": lines, "hash": "0123456789abcdef", "time": root.now() - 7200})
assert root.cmd_fix_apply(Args) == 1  # too old

# --- config_fingerprint: any edit in /etc/portage shows, gnupg doesn't ---------

(tmp / "etc-portage" / "gnupg").mkdir()
before = root.config_fingerprint()
(tmp / "etc-portage" / "gnupg" / "trustdb").write_text("x")
assert root.config_fingerprint() == before
(use_dir / "lutris").write_text("media-libs/libsdl2 abi_x86_32 wayland\n")
assert root.config_fingerprint() != before
print("ok: parsing, applying, fingerprint")

# --- skipped_updates: emerge leaves updates out yet exits 0 (from 2026-11-11) ---

SKIPPED = """\
Total: 29 packages (21 upgrades, 1 in new slot, 7 reinstalls, 15 binaries, 1 uninstall), Size of downloads: 363563 KiB

WARNING: One or more updates/rebuilds have been skipped due to a dependency conflict:

media-libs/harfbuzz:0

  (media-libs/harfbuzz-12.3.2-6:0/6.0.0::gentoo, binary scheduled for merge) USE="cairo glib graphite icu introspection truetype -debug -doc -experimental -test" ABI_X86="(64) -32 (-x32)" conflicts with
    >=media-libs/harfbuzz-1.3.0[truetype,abi_x86_32(-),abi_x86_64(-)] required by (media-libs/freetype-2.15.0:2/2::gentoo, ebuild scheduled for merge) USE="X adobe-cff -brotli" ABI_X86="32 (64) (-x32)"

    >=media-libs/harfbuzz-11.0.0:=[glib(+),introspection,truetype(+),abi_x86_32(-),abi_x86_64(-)] required by (x11-libs/pango-1.58.2:0/0::gentoo, ebuild scheduled for merge) USE="X introspection -debug" ABI_X86="32 (64) (-x32)"


media-libs/opus:0

  (media-libs/opus-1.5.2-12:0/0::gentoo, binary scheduled for merge) USE="-custom-modes -debug" ABI_X86="(64) -32 (-x32)" CPU_FLAGS_X86="sse" conflicts with
    media-libs/opus:0/0=[abi_x86_32(-),abi_x86_64(-)] required by (media-libs/libsndfile-1.2.2-r2-22:0/0::gentoo, installed) USE="alsa -minimal -sqlite -test" ABI_X86="32 (64) (-x32)"

    media-libs/opus:=[abi_x86_32(-),abi_x86_64(-),custom-modes?] required by (media-libs/libsndfile-1.2.2-r2-22:0/0::gentoo, installed) USE="alsa -minimal -sqlite -test" ABI_X86="32 (64) (-x32)"



The following packages are causing rebuilds:

  (dev-qt/qtsvg-6.11.3-1:6/6.11.3::gentoo, binary scheduled for merge) causes rebuilds for:
    (gui-apps/quickshell-0.3.2:0/0::guru, ebuild scheduled for merge)
"""
assert root.skipped_updates(SKIPPED) == [
    {"package": "media-libs/harfbuzz:0", "kind": "conflict", "use": ["abi_x86_32"],
     "by": ["media-libs/freetype", "x11-libs/pango"], "missing": []},
    {"package": "media-libs/opus:0", "kind": "conflict", "use": ["abi_x86_32"],
     "by": ["media-libs/libsndfile"], "missing": []},
], root.skipped_updates(SKIPPED)
assert root.skipped_updates(SKIPPED.split("WARNING")[0] + SKIPPED.split("The following")[1]) == []
# a slot conflict, not a flag: still listed, with no flags to name
SLOT_ONLY = SKIPPED.replace("[truetype,abi_x86_32(-),abi_x86_64(-)]", "").replace(
    ":=[glib(+),introspection,truetype(+),abi_x86_32(-),abi_x86_64(-)]", ":0/7=")
assert root.skipped_updates(SLOT_ONLY)[0]["use"] == [], root.skipped_updates(SLOT_ONLY)

# How the window and `gentoo-update status` put it.
loader = importlib.machinery.SourceFileLoader("user", str(here.parent / "app-portage/gentoo-update/files/gentoo-update.py"))
user = importlib.util.module_from_spec(importlib.util.spec_from_loader("user", loader))
loader.exec_module(user)
text = user.skipped_text(root.skipped_updates(SKIPPED))
assert text[:3] == [
    "2 updates skipped over a dependency conflict:",
    "  media-libs/harfbuzz:0: media-libs/freetype, x11-libs/pango need it built with abi_x86_32",
    "  media-libs/opus:0: media-libs/libsndfile needs it built with abi_x86_32",
], text
assert user.skipped_text(root.skipped_updates(SLOT_ONLY))[1] == \
    "  media-libs/harfbuzz:0: the update conflicts with what media-libs/freetype, x11-libs/pango need"

# The update logs this laptop has kept: every @world run from 2026-10-22 until
# package.use covers the 32-bit libraries printed the warning, and only abi_x86_32 was missing.
# The 2026-12-09 run skipped omarchy instead, over gui-apps/foot's move to
# gui-terms/foot (see test-gentoo-update-skipped.py).
logs = sorted(Path("/var/log/gentoo-update").glob("2*-world.log"))
for log in logs:
    data = log.read_text(errors="replace")
    found = root.skipped_updates(data)
    assert bool(found) == ("skipped due to a dependency conflict" in data
                           or "skipped due to unsatisfied dependencies" in data), log
    for s in found:
        assert root.SLOT_ATOM.match(s["package"]), (log, s)
        if s["kind"] == "conflict":
            assert s["by"] and s["use"] == ["abi_x86_32"], (log, s)
        else:
            assert s["missing"] and not s["use"], (log, s)
print(f"ok: skipped updates, {len(logs)} update logs "
      f"({sum('skipped due to' in x.read_text(errors='replace') for x in logs)} with the warning)")

# --- failures_in: the lines Portage 3.0.83's Scheduler.py prints -----------------

FAILED = """\
\x1b[31;01m * \x1b[39;49;00m
\x1b[31;01m * \x1b[39;49;00mThe following 2 packages have failed to build, install, or execute
\x1b[31;01m * \x1b[39;49;00mpostinst:
\x1b[31;01m * \x1b[39;49;00m
\x1b[31;01m * \x1b[39;49;00m (\x1b[32mdev-lang/rust-1.98.1:0/0::gentoo\x1b[39;49;00m, ebuild scheduled for merge), Log file:
\x1b[31;01m * \x1b[39;49;00m  '\x1b[32m/var/tmp/portage/dev-lang/rust-1.98.1/temp/build.log\x1b[39;49;00m'
\x1b[31;01m * \x1b[39;49;00m (\x1b[32mmedia-libs/mesa-26.1.8-r1:0/0::gentoo\x1b[39;49;00m, ebuild scheduled for merge) (postinst failed)
\x1b[31;01m * \x1b[39;49;00m

"""
assert root.failures_in(FAILED) == ["dev-lang/rust-1.98.1", "media-libs/mesa-26.1.8-r1"], root.failures_in(FAILED)
ONE = FAILED.replace("The following 2 packages have", "The following package has").split("\x1b[31;01m * \x1b[39;49;00m (\x1b[32mmedia")[0]
assert root.failures_in(ONE) == ["dev-lang/rust-1.98.1"], root.failures_in(ONE)
assert root.failures_in(SKIPPED) == []

# --- run_with_spinner: more output than a pipe holds must not hang the window ----

signal.alarm(30)
rc, out = user.run_with_spinner("", [sys.executable, "-c", "print('y' * 100_000)"])
signal.alarm(0)
assert (rc, len(out)) == (0, 100_001), (rc, len(out))
print("ok: failed packages, long output")

# --- live: the way lutris once broke the update, found again from scratch --------

if "--live" in sys.argv:
    broken = tmp / "etc-portage"
    shutil.rmtree(broken)
    shutil.copytree("/etc/portage", broken, symlinks=True, ignore=shutil.ignore_patterns("gnupg"))
    (broken / "make.profile").unlink()
    (broken / "make.profile").symlink_to(Path("/etc/portage/make.profile").resolve())
    (broken / "package.use" / "gentoo-update").unlink(missing_ok=True)
    # what the file held when it broke @world: 32-bit libraries, no gui-libs/libdecor -gtk
    original = (broken / "package.use" / "lutris").read_text().split("\n\n")[0]
    (broken / "package.use" / "lutris").write_text(original + "\n")
    res = root.simulate_fix()
    print(res if not res["ok"] else {k: v for k, v in res.items() if k != "lines"})
    assert res["ok"] and res["lines"], res
    assert all(root.USE_LINE.match(x) for x in res["lines"]), res["lines"]
    print(f"ok: live, {len(res['lines'])} lines")
    for x in res["lines"]:
        print("  ", x)

shutil.rmtree(tmp)
