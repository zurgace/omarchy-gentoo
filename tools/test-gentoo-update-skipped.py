#!/usr/bin/python3
"""Tests for gentoo-update's list of updates emerge skips while exiting 0:
skipped_updates() (root helper) and skipped_why()/skipped_text() (window,
tray). The "unsatisfied dependencies" fixture is emerge's real output from
2026-12-10, when Gentoo's move of gui-apps/foot to gui-terms/foot left
omarchy-4.5.0-r1 asking for the old name and emerge dropped the whole update
while reporting nothing to merge.

  tools/test-gentoo-update-skipped.py

Also re-parses the "dependency conflict" lists in /var/log/gentoo-update's
world logs (when any are left) with 1.2.2's parser (from git, commit 9c0efa2) and this
one, and checks they agree. Runs as the user and writes nothing.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
files = here.parent / "app-portage/gentoo-update/files"
# Only read at import, to build paths; nothing here touches them.
os.environ["GENTOO_UPDATE_RUN_DIR"] = os.environ["GENTOO_UPDATE_STATE_DIR"] = "/nonexistent/test-gentoo-update"
sys.dont_write_bytecode = True


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


root = load("root", files / "gentoo-update-root.py")
win = load("win", files / "gentoo-update.py")

failed = 0


def check(what, got, want):
    global failed
    if got == want:
        print(f"ok    {what}")
    else:
        failed += 1
        print(f"FAIL  {what}\n      got:  {got!r}\n      want: {want!r}")


UNSATISFIED = """
These are the packages that would be merged, in order:

Calculating dependencies ... done!
Dependency resolution took 15.52 s (backtrack: 2/20).


!!! The following update has been skipped due to unsatisfied dependencies:

gui-apps/omarchy:0

  selected: (gui-apps/omarchy-4.5.0-r1:0/0::omarchy-gentoo, installed)
  skipped: (gui-apps/omarchy-4.5.0-r1:0/0::omarchy-gentoo, ebuild scheduled for merge) (see unsatisfied dependency below)

emerge: there are no ebuilds to satisfy ">=gui-apps/foot-1.26".
(dependency required by "gui-apps/omarchy-4.5.0-r1::omarchy-gentoo" [ebuild])


!!! Problems have been detected with your world file
!!! Please run emaint --check world


!!! Ebuilds for the following packages are either all
!!! masked or don't exist:
gui-apps/omarchy

"""

# Portage prints one heading per skipped package, its reasons right below it
# (depgraph.py, _show_missed_update_unsatisfied_dep()). Two packages; the
# second reason's "required by" chain also names the first package, which
# must not get it. The second package's reason is the "built with USE flags"
# variant, whose "!!! One of the following" lines close the block first.
UNSATISFIED_TWO = """
!!! The following update has been skipped due to unsatisfied dependencies:

gui-apps/omarchy:0

  selected: (gui-apps/omarchy-4.5.0-r1:0/0::omarchy-gentoo, installed)
  skipped: (gui-apps/omarchy-4.5.0-r2:0/0::omarchy-gentoo, ebuild scheduled for merge) (see unsatisfied dependency below)

emerge: there are no ebuilds to satisfy ">=gui-apps/foot-1.26".
(dependency required by "gui-apps/omarchy-4.5.0-r2::omarchy-gentoo" [ebuild])
(dependency required by "@world" [argument])


!!! The following update has been skipped due to unsatisfied dependencies:

app-portage/gentoo-update:0

  selected: (app-portage/gentoo-update-1.2.2:0/0::omarchy-gentoo, installed)
  skipped: (app-portage/gentoo-update-1.2.3:0/0::omarchy-gentoo, ebuild scheduled for merge) (see unsatisfied dependency below)

emerge: there are no ebuilds built with USE flags to satisfy "gui-terms/foot[utempter]".
!!! One of the following packages is required to complete your request:
- gui-terms/foot-1.28.0::gentoo (Change USE: +utempter)
(dependency required by "app-portage/gentoo-update-1.2.3::omarchy-gentoo" [ebuild])
(dependency required by "gui-apps/omarchy-4.5.0-r2::omarchy-gentoo" [ebuild])
(dependency required by "@world" [argument])

"""

# Two slots of one package skipped, each over its own dependency: the second
# reason belongs to the second slot only.
UNSATISFIED_SLOTS = """
!!! The following update has been skipped due to unsatisfied dependencies:

dev-lang/foo:1

  selected: (dev-lang/foo-1.4:1/1::gentoo, installed)
  skipped: (dev-lang/foo-1.5:1/1::gentoo, ebuild scheduled for merge) (see unsatisfied dependency below)

emerge: there are no ebuilds to satisfy "dev-libs/a".
(dependency required by "dev-lang/foo-1.5::gentoo" [ebuild])


!!! The following update has been skipped due to unsatisfied dependencies:

dev-lang/foo:2

  selected: (dev-lang/foo-2.2:2/2::gentoo, installed)
  skipped: (dev-lang/foo-2.3:2/2::gentoo, ebuild scheduled for merge) (see unsatisfied dependency below)

emerge: there are no ebuilds to satisfy "dev-libs/b".
(dependency required by "dev-lang/foo-2.3::gentoo" [ebuild])

"""

# Packages whose dependency backtracking masked: a two-line heading, then a
# bare list without reasons.
BACKTRACK = """
!!! The following update(s) have been skipped due to unsatisfied dependencies
!!! triggered by backtracking:

media-libs/foo:0
dev-libs/bar:2

!!! Problems have been detected with your world file
"""

# The 1.2.1 case (Lutris' 32-bit libraries), trimmed to one package.
CONFLICT = """
!!! One or more updates/rebuilds have been skipped due to a dependency conflict:

media-libs/harfbuzz:0

  (media-libs/harfbuzz-11.4.5:0/6.0.0::gentoo, ebuild scheduled for merge) USE="cairo glib introspection truetype -debug -doc -experimental -graphite -icu -test" ABI_X86="(64) -32 (-x32)" conflicts with
    media-libs/harfbuzz[abi_x86_32(-)] required by (x11-libs/pango-1.56.4:0/0::gentoo, installed) USE="introspection -debug -sysprof -test -X" ABI_X86="32 (64) (-x32)"

"""

print("== skipped_updates(): unsatisfied dependencies")
check("real 2026-12-10 output", root.skipped_updates(UNSATISFIED), [
    {"package": "gui-apps/omarchy:0", "kind": "unsatisfied", "use": [], "by": [],
     "missing": [">=gui-apps/foot-1.26"]},
])
check("two packages, each keeps its own reason", root.skipped_updates(UNSATISFIED_TWO), [
    {"package": "gui-apps/omarchy:0", "kind": "unsatisfied", "use": [], "by": [],
     "missing": [">=gui-apps/foot-1.26"]},
    {"package": "app-portage/gentoo-update:0", "kind": "unsatisfied", "use": [], "by": [],
     "missing": ["gui-terms/foot[utempter]"]},
])
check("two slots of one package, each keeps its own reason", root.skipped_updates(UNSATISFIED_SLOTS), [
    {"package": "dev-lang/foo:1", "kind": "unsatisfied", "use": [], "by": [], "missing": ["dev-libs/a"]},
    {"package": "dev-lang/foo:2", "kind": "unsatisfied", "use": [], "by": [], "missing": ["dev-libs/b"]},
])
check("triggered by backtracking: the bare list", root.skipped_updates(BACKTRACK), [
    {"package": "media-libs/foo:0", "kind": "unsatisfied", "use": [], "by": [], "missing": []},
    {"package": "dev-libs/bar:2", "kind": "unsatisfied", "use": [], "by": [], "missing": []},
])
check("a reasoned list, then the backtracking one", [s["package"] for s in root.skipped_updates(UNSATISFIED + BACKTRACK)],
      ["gui-apps/omarchy:0", "media-libs/foo:0", "dev-libs/bar:2"])
check("ANSI colours are ignored", root.skipped_updates(UNSATISFIED.replace("gui-apps/omarchy:0", "\x1b[1mgui-apps/omarchy:0\x1b[0m")),
      root.skipped_updates(UNSATISFIED))

print("== skipped_updates(): dependency conflict (unchanged apart from the new keys)")
check("harfbuzz needs abi_x86_32", root.skipped_updates(CONFLICT), [
    {"package": "media-libs/harfbuzz:0", "kind": "conflict", "use": ["abi_x86_32"],
     "by": ["x11-libs/pango"], "missing": []},
])
check("both lists in one output", [s["kind"] for s in root.skipped_updates(CONFLICT + UNSATISFIED)],
      ["conflict", "unsatisfied"])
check("nothing skipped", root.skipped_updates("These are the packages that would be merged, in order:\n\n"), [])

logs = sorted(Path("/var/log/gentoo-update").glob("*-world.log"))
logs = [p for p in logs if "dependency conflict" in p.read_text(errors="replace")]
if logs:
    # Pinned: HEAD stops being 1.2.2 once 1.2.3 is committed.
    old_src = subprocess.run(["git", "-C", str(here.parent), "show",
                              "9c0efa2:app-portage/gentoo-update/files/gentoo-update-root.py"],
                             capture_output=True, text=True, check=True).stdout
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(old_src)
        f.flush()
        old = load("old_root", f.name)
    shared = ("package", "use", "by")  # 1.2.3 adds kind and missing

    def common(found):
        return [{k: s[k] for k in shared} for s in found]

    for p in logs:
        text = p.read_text(errors="replace")
        new = root.skipped_updates(text)
        check(f"{p.name}: same list as 1.2.2's parser ({len(new)} skipped)", common(new), common(old.skipped_updates(text)))
        check(f"{p.name}: all of kind conflict", {s["kind"] for s in new} <= {"conflict"}, True)
else:
    print("skip  no world logs with a dependency conflict left in /var/log/gentoo-update")

print("== skipped_why() / skipped_text()")
uns = root.skipped_updates(UNSATISFIED)
con = root.skipped_updates(CONFLICT)
legacy = [{"package": "media-libs/harfbuzz:0", "use": ["abi_x86_32"], "by": ["x11-libs/pango"]}]  # a 1.2.2 pending.json
check("unsatisfied", win.skipped_why(uns), "over a missing dependency")
check("conflict", win.skipped_why(con), "over a dependency conflict")
check("1.2.2 list without kind = conflict", win.skipped_why(legacy), "over a dependency conflict")
check("mixed", win.skipped_why(con + uns), "over dependency problems")
check("text, unsatisfied", win.skipped_text(uns), [
    "1 update skipped over a missing dependency:",
    "  gui-apps/omarchy:0: needs >=gui-apps/foot-1.26, which no repository has",
    "  emerge then leaves out the rest of the update too. If Gentoo renamed that "
    "package, the ebuild asking for the old name needs the new one.",
])
check("text, unsatisfied without a reason line", win.skipped_text([dict(uns[0], missing=[])])[1],
      "  gui-apps/omarchy:0: one of its dependencies can't be installed")
check("text, conflict (as in 1.2.2)", win.skipped_text(con), [
    "1 update skipped over a dependency conflict:",
    "  media-libs/harfbuzz:0: x11-libs/pango needs it built with abi_x86_32",
    "  To let them update, add those flags in /etc/portage/package.use, "
    "or remove the packages that need them.",
])
check("text, 1.2.2 list", win.skipped_text(legacy), win.skipped_text(con))

print()
print("FAILED" if failed else "all passed", f"({failed} failed)" if failed else "")
sys.exit(1 if failed else 0)
