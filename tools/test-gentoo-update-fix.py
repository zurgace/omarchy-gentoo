#!/usr/bin/python3
"""Tests for gentoo-update's `fix-list` / `fix-apply` (the root helper).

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
