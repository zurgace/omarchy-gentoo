#!/usr/bin/env python3
"""Check omarchy-extras' dialog without changing anything: it runs in a pty with
a throwaway HOME, a made-up amount of memory, and stand-ins for sudo and every
command that would switch something. gum, jq and awk are the real ones.

    tools/test-extras.py
"""

import fcntl
import os
import pty
import re
import select
import struct
import tempfile
import termios
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "gui-apps/omarchy/files/openrc/replace/omarchy-extras"
KEYS = {"down": b"\x1b[B", "x": b"x", "enter": b"\r", "esc": b"\x1b"}
STUBS = {
    "sudo": 'echo "$*" >>"$HOME/calls"',
    "nmcli": "echo full",
    "portageq": "echo getbinpkg",
    "qlist": '[[ " $INSTALLED " == *" ${@: -1} "* ]]',
    "omarchy-toggle-enabled": '[[ " $TOGGLES " == *" $1 "* ]]',
} | {
    name: f'echo "{name} $*" >>"$HOME/calls"'
    for name in ("omarchy-toggle", "omarchy-hyprland-toggle", "omarchy-plugin-enable",
                 "omarchy-plugin-disable", "omarchy-dock", "omarchy-bar")
}


def run(keys, args=(), gigabytes=16, installed="", toggles=""):
    """Return (dialog as first drawn, commands it ran, exit status)."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "bin").mkdir()
        for name, body in STUBS.items():
            (home / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
            (home / "bin" / name).chmod(0o755)
        (home / ".config/omarchy").mkdir(parents=True)
        (home / ".config/omarchy/shell.json").write_text('{"disabledPlugins":["omarchy.dock"]}')
        (home / "fcitx/config/fcitx5").mkdir(parents=True)
        (home / "mem").write_text(f"MemTotal: {int(gigabytes * 0.97 * 1048576)} kB\n")
        pid, fd = pty.fork()
        if pid == 0:
            os.environ.update(HOME=tmp, OMARCHY_PATH=f"{tmp}/fcitx", OMARCHY_MEMINFO=f"{tmp}/mem",
                              INSTALLED=installed, TOGGLES=toggles, TERM="xterm-256color",
                              PATH=f"{tmp}/bin:{os.environ['PATH']}")
            os.execv("/bin/bash", ["bash", str(SCRIPT), *args])
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 130, 0, 0))
        output = b""

        def read(seconds):
            nonlocal output
            end = time.time() + seconds
            while time.time() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    try:
                        output += os.read(fd, 65536)
                    except OSError:  # it exited
                        return

        read(2)
        first = re.sub(r"\x1b\[[0-9;?>]*[a-zA-Z]", "", output.decode(errors="replace"))
        for key in keys:
            os.write(fd, KEYS[key])
            read(0.1)
        read(5)
        status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        calls = home / "calls"
        return first, calls.read_text() if calls.exists() else "", status


def ticked(screen):
    return [line.split("✓ ", 1)[1].split(":")[0].split(" [")[0] for line in screen.splitlines() if "✓ " in line]


DOWN = ["down"]

screen, calls, status = run(["esc"], ["--recommended"], 16)
assert status == 130 and not calls, "Esc changes nothing"
assert "Neovim" in ticked(screen), screen
assert not [line for line in screen.splitlines() if "✓" in line and "in memory" in line], "16 GB: nothing resident"

screen, _, _ = run(["esc"], ["--recommended"], 32)
assert {"Hidden browser", "Dock", "Docker"} <= set(ticked(screen)), screen
assert not [name for name in ticked(screen) if "typing" in name or "not free" in name], "left to the user"

screen, calls, status = run(["enter"], [], 32)
assert not ticked(screen) and not calls and status == 0, "without --recommended, the ticks are what is there"

# Korean on: Fcitx comes along, then its toggles.
_, calls, status = run(DOWN * 6 + ["x", "enter"])
assert status == 0 and re.search(r"emerge .*fcitx-hangul app-i18n/fcitx ", calls), calls
assert "omarchy-hyprland-toggle input-methods on" in calls, calls

# Korean off, Japanese stays: Fcitx must stay too.
fcitx = "app-i18n/fcitx app-i18n/fcitx-gtk app-i18n/fcitx-qt app-i18n/fcitx-configtool"
_, calls, status = run(DOWN * 6 + ["x", "enter"], installed=f"{fcitx} app-i18n/mozc app-i18n/fcitx-hangul",
                       toggles="input-methods")
assert calls == "emerge --ask --depclean app-i18n/fcitx-hangul\n", calls

print("ok   extras")
