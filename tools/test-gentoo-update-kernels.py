#!/usr/bin/python3
"""Tests for gentoo-update's old-kernel step: old_kernels() (in post-info) and
`remove-kernels`, against a fake ROOT with its own /boot, /lib/modules and
package database.

  tools/test-gentoo-update-kernels.py

Runs as the user and touches nothing outside a temp dir.
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="test-gentoo-update-kernels-"))
fake = tmp / "root"
os.environ["ROOT"] = str(fake)
os.environ["GENTOO_UPDATE_RUN_DIR"] = str(tmp / "run")
os.environ["GENTOO_UPDATE_STATE_DIR"] = str(tmp / "state")
path = here.parent / "app-portage/gentoo-update/files/gentoo-update-root.py"
loader = importlib.machinery.SourceFileLoader("root", str(path))
root = importlib.util.module_from_spec(importlib.util.spec_from_loader("root", loader))
loader.exec_module(root)

RUNNING = "6.18.60-gentoo-dist"
real = os.uname()
fake_uname = os.uname_result((real.sysname, real.nodename, RUNNING, real.version, real.machine))
root.os.uname = lambda: fake_uname


def kernel(release, old=False):
    for name in ("vmlinuz", "System.map", "config"):
        (fake / "boot" / f"{name}-{release}").write_text("x")
    (fake / "boot" / f"initramfs-{release}.img").write_text("x")
    if old:
        for name in ("vmlinuz", "System.map", "config"):
            (fake / "boot" / f"{name}-{release}.old").write_text("x")
        (fake / "boot" / f"initramfs-{release}.img.old").write_text("x")
    ko = fake / "lib/modules" / release / "kernel/sound/a.ko"
    ko.parent.mkdir(parents=True)
    ko.write_text("x")
    (fake / "lib/modules" / release / "modules.dep").write_text("")
    return ko


def owned(release, ko):
    vdb = fake / "var/db/pkg/sys-kernel" / f"gentoo-kernel-{release.split('-')[0]}"
    vdb.mkdir(parents=True)
    (vdb / "CONTENTS").write_text(f"dir /lib/modules/{release}\nobj /{ko.relative_to(fake)} 0 0\n")
    for name, value in (("SLOT", release.split("-")[0]), ("EAPI", "8"), ("COUNTER", "1"),
                        ("repository", "gentoo")):
        (vdb / name).write_text(value + "\n")


(fake / "boot").mkdir(parents=True)
(fake / "lib/modules").mkdir(parents=True)
(fake / "etc").mkdir()
owned("6.18.10-gentoo-dist", kernel("6.18.10-gentoo-dist"))   # an installed fallback: kept
kernel("6.18.20-gentoo-dist", old=True)                        # depcleaned: removed, .old too
owned("6.18.30-gentoo-dist", kernel("6.18.30-gentoo-dist", old=True))  # installed: only .old goes
kernel(RUNNING)                                                # running: kept, owned or not
kernel("6.19.1-gentoo-dist")                                   # newer (being merged?): kept
kernel("6.18.5-custom")                                        # built by hand: kept
(fake / "lib/modules/6.18.40-dist").mkdir()                    # vanilla-kernel, no modules left: removed

info = root.old_kernels()
assert info["names"] == ["6.18.20-gentoo-dist", "6.18.40-dist", "6.18.30-gentoo-dist (.old copy)"], info["names"]
expect = sorted(str(fake / p) for p in (
    "boot/vmlinuz-6.18.20-gentoo-dist", "boot/System.map-6.18.20-gentoo-dist",
    "boot/config-6.18.20-gentoo-dist", "boot/initramfs-6.18.20-gentoo-dist.img",
    "lib/modules/6.18.20-gentoo-dist", "lib/modules/6.18.40-dist",
    "boot/vmlinuz-6.18.20-gentoo-dist.old", "boot/System.map-6.18.20-gentoo-dist.old",
    "boot/config-6.18.20-gentoo-dist.old", "boot/initramfs-6.18.20-gentoo-dist.img.old",
    "boot/vmlinuz-6.18.30-gentoo-dist.old", "boot/System.map-6.18.30-gentoo-dist.old",
    "boot/config-6.18.30-gentoo-dist.old", "boot/initramfs-6.18.30-gentoo-dist.img.old",
))
assert info["paths"] == expect, info["paths"]
assert info["size"] > 0

# portageq failing must not make every kernel look unowned.
real_run = root.subprocess.run
root.subprocess.run = lambda *a, **k: SimpleNamespace(returncode=2, stdout="")
assert root.old_kernels()["names"] == ["6.18.20-gentoo-dist (.old copy)", "6.18.30-gentoo-dist (.old copy)"]
root.subprocess.run = real_run

# A stale hash removes nothing; the right one removes exactly the list.
before = sorted(str(p) for p in fake.rglob("*"))
assert root.cmd_remove_kernels(SimpleNamespace(hash="0" * 16)) == 1
assert sorted(str(p) for p in fake.rglob("*")) == before
assert root.cmd_remove_kernels(SimpleNamespace(hash=info["hash"])) == 0
assert not any(Path(p).exists() for p in expect)
assert root.old_kernels()["paths"] == []
for release in ("6.18.10-gentoo-dist", "6.18.30-gentoo-dist", RUNNING, "6.19.1-gentoo-dist", "6.18.5-custom"):
    assert (fake / "lib/modules" / release / "kernel/sound/a.ko").exists(), release
    assert (fake / "boot" / f"vmlinuz-{release}").exists(), release

shutil.rmtree(tmp)
print("ok")
sys.exit(0)
