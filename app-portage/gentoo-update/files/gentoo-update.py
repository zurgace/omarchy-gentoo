#!/usr/bin/env python3
# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

"""gentoo-update: keep this Gentoo system up to date.

A tray icon in the style of CachyOS's cachy-update (Arch-Update), and a guided
update in a terminal: sync, Gentoo news, the package list (binary or compile,
with rough build times), emerge, then the post-update chores. The update runs
in the background and can be paused, also by shutting down, and resumed later
with the compile carrying on where it stopped. The update window asks for your
password (sudo) once; the gentoo-update service checks for updates in the
background, and the tray icon's "check now" and "pause" go through it, so
those need none.

    gentoo-update              run the guided update in this terminal
    gentoo-update --open       open (or focus) the update window
    gentoo-update tray         the tray icon (started with the Omarchy session)
    gentoo-update check        look for updates now
    gentoo-update pause | resume | discard
    gentoo-update status       print what the updater is doing
    gentoo-update log          page through the last update log
"""

import argparse
import contextlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
from pathlib import Path

VERSION = "1.2.4"

STATE_DIR = Path(os.environ.get("GENTOO_UPDATE_STATE_DIR") or "/var/lib/gentoo-update")
RUN_DIR = Path(os.environ.get("GENTOO_UPDATE_RUN_DIR") or "/run/gentoo-update")
LOG_DIR = Path(os.environ.get("GENTOO_UPDATE_LOG_DIR") or "/var/log/gentoo-update")
STATE = STATE_DIR / "state.json"
PENDING = STATE_DIR / "pending.json"
PROGRESS = RUN_DIR / "progress.json"
JOB_PID = RUN_DIR / "job.pid"
CHECK_PID = RUN_DIR / "check.pid"
REQUESTS = RUN_DIR / "requests"  # the service's FIFO, for "check" and "pause"
HELPER = os.environ.get("GENTOO_UPDATE_HELPER") or "/usr/libexec/gentoo-update/gentoo-update-root"
ICON_DIR = os.environ.get("GENTOO_UPDATE_ICON_DIR") or "/usr/share/gentoo-update/icons"
APP_ICON = os.environ.get("GENTOO_UPDATE_APP_ICON") or "/usr/share/icons/hicolor/scalable/apps/gentoo-update.svg"
USER_STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "gentoo-update"
WINDOW_TITLE = "Gentoo Update"
WINDOW_APP_ID = "org.omarchy.terminal"  # Omarchy floats and centres these
TRAY_ID = "gentoo-update"
SUDO_RENEW = 60  # sudo trusts a terminal for 5 minutes after the password

BOLD, RESET = "\x1b[1m", "\x1b[0m"
BLUE, GREEN, YELLOW, RED, PURPLE = "\x1b[1;34m", "\x1b[1;32m", "\x1b[1;33m", "\x1b[1;31m", "\x1b[1;35m"
DIM = "\x1b[2m"


# --- shared bits -----------------------------------------------------------

def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (ValueError, OSError):
        return False
    return True


def fmt_duration(seconds):
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds}s"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def fmt_size(kib):
    if kib is None:
        return ""
    if kib < 1024:
        return f"{kib} KiB"
    if kib < 1024 * 1024:
        return f"{kib / 1024:.1f} MiB"
    return f"{kib / 1024 / 1024:.1f} GiB"


def fmt_bytes(n):
    return fmt_size(n // 1024) if n else ""


def short_name(cpv):
    return cpv.split("/", 1)[-1] if cpv else ""


def plural(n, word, words=None):
    return f"{n} {word if n == 1 else (words or word + 's')}"


def our_pid(path, verbs):
    """PID from one of the root helper's pid files, if that process is the
    helper running one of verbs (a stale file can name a reused PID)."""
    with contextlib.suppress(OSError, ValueError, IndexError):
        pid = int(path.read_text().split()[0])
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if any(b"gentoo-update-root" in a for a in argv) and any(v.encode() in argv for v in verbs):
            return pid
    return None


def runner_pid():
    """The update runner, from its pid file."""
    return our_pid(JOB_PID, ("_run",))


def skipped_why(skipped):
    """The reason in a few words, for headings, the tooltip and notifications.
    Lists saved before 1.2.3 have no "kind": they were all conflicts."""
    kinds = {s.get("kind", "conflict") for s in skipped}
    if kinds == {"conflict"}:
        return "over a dependency conflict"
    if kinds == {"unsatisfied"}:
        return "over a missing dependency"
    return "over dependency problems"


def skipped_text(skipped):
    """Why emerge leaves these updates out: a heading, then a line each."""
    lines = [f"{plural(len(skipped), 'update')} skipped {skipped_why(skipped)}:"]
    for s in skipped:
        if s.get("kind", "conflict") == "unsatisfied":
            if s.get("missing"):
                lines.append(f"  {s['package']}: needs {', '.join(s['missing'])}, which no repository has")
            else:
                lines.append(f"  {s['package']}: one of its dependencies can't be installed")
            continue
        by = ", ".join(s["by"][:4]) + (f" and {len(s['by']) - 4} more" if len(s["by"]) > 4 else "")
        by, verb = (by, "needs" if len(s["by"]) == 1 else "need") if by else ("other packages", "need")
        if s["use"]:
            lines.append(f"  {s['package']}: {by} {verb} it built with {' '.join(s['use'])}")
        else:
            lines.append(f"  {s['package']}: the update conflicts with what {by} {verb}")
    if any(s["use"] for s in skipped):
        lines.append("  To let them update, add those flags in /etc/portage/package.use, "
                     "or remove the packages that need them.")
    if any(s.get("kind") == "unsatisfied" for s in skipped):
        lines.append("  emerge then leaves out the rest of the update too. If Gentoo renamed that "
                     "package, the ebuild asking for the old name needs the new one.")
    return lines


def snapshot():
    """What the updater is doing, from the files the root helper keeps."""
    st = read_json(STATE) or {}
    prog = read_json(PROGRESS)
    pend = read_json(PENDING)
    running = bool(prog) and pid_alive(prog.get("pid"))
    if not running and st.get("status") == "running":
        # A runner that just started writes its first progress report a few
        # seconds after its pid file; until then it isn't paused.
        pid = runner_pid()
        if pid:
            job = st.get("job") or {}
            prog, running = {"pid": pid, "status": "running", "log": job.get("log"), "tasks": [],
                             "done": len(job.get("done_cpvs", [])), "total": job.get("planned", 0)}, True
    checking = bool(our_pid(CHECK_PID, ("check", "plan", "sync", "fix-list")))
    return st, (prog if running else None), pend, checking


def job_counts(st, prog):
    job = st.get("job") or {}
    done = prog["done"] if prog else len(job.get("done_cpvs", []))
    total = prog["total"] if prog else max(job.get("planned", 0), done)
    return done, total


def phase_words(task):
    phase = (task.get("phase") or "").lower()
    if task.get("kind") == "merge" or phase in ("merge", "preinst", "postinst", "prerm", "postrm"):
        return "merging"
    if phase == "merge-wait":
        return "waiting to merge"
    if task.get("binary"):
        return "installing"
    if task.get("resumed") and phase == "compile":
        return "compiling (resumed)"
    return {
        "fetch": "downloading", "pretend": "checking", "setup": "preparing", "unpack": "unpacking",
        "prepare": "preparing", "configure": "configuring", "compile": "compiling",
        "test": "testing", "install": "installing", "package": "packaging",
    }.get(phase, "starting" if phase in ("", "build") else phase)


def task_line(task):
    s = f"{phase_words(task)} {short_name(task['cpv'])} {fmt_duration(task.get('elapsed'))}"
    if task.get("estimate"):
        s += f" of ~{fmt_duration(task['estimate'])}"
    return s


def kernel_reboot_needed():
    running = os.uname().release

    def key(r):
        return tuple(int(x) for x in re.findall(r"\d+", r.split("-")[0]))

    with contextlib.suppress(OSError, ValueError):
        installed = [p.name for p in Path("/lib/modules").iterdir() if (p / "modules.dep").exists()]
        if installed:
            newest = max(installed, key=key)
            if running not in installed or key(newest) > key(running):
                return newest
    return None


def helper_cmd(args):
    """The root helper through sudo; authenticate() has asked for the password."""
    if os.environ.get("GENTOO_UPDATE_HELPER"):
        return [HELPER, *args]
    return ["sudo", HELPER, *args]


_sudo = {"renewing": None, "asked": False}


def sudo_trusts_us():
    """Whether sudo would run something without asking; renews its trust if so."""
    return subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def authenticate(why):
    """Have sudo ask for the password, unless it trusts this terminal already.
    sudo trusts a terminal for a few minutes after the password; a thread
    renews that while this program runs, so a compile of some hours doesn't
    mean typing it again for the steps after it."""
    if os.environ.get("GENTOO_UPDATE_HELPER"):
        return True
    if not sudo_trusts_us():
        main_msg(f"Your password is needed {why}")
        while subprocess.call(["sudo", "-v"]) != 0:
            if not ask("Try again?", default=True):
                return False
        _sudo["asked"] = True
    if _sudo["renewing"] is None:
        _sudo["renewing"] = threading.Event()
        threading.Thread(target=renew_sudo, args=(_sudo["renewing"],), daemon=True).start()
    return True


def renew_sudo(stop):
    while not stop.wait(SUDO_RENEW):
        sudo_trusts_us()


def forget_password(drop):
    """Stop renewing sudo's trust; with drop, end it now if we asked for it."""
    if _sudo["renewing"] is not None:
        _sudo["renewing"].set()
    if drop and _sudo["asked"]:
        subprocess.run(["sudo", "-k"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)


def send_request(word):
    """Ask the gentoo-update service to "check" now or to "pause" the update,
    which need no password. False if the service isn't there to ask."""
    try:
        fd = os.open(REQUESTS, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        os.write(fd, f"{word}\n".encode())
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def service_running():
    try:
        os.close(os.open(REQUESTS, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC))
        return True
    except OSError:
        return False


def helper(*args, capture=False, check=False):
    p = subprocess.run(helper_cmd(args), stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None, text=True)
    if check and p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "").strip() or f"{args[0]} failed")
    return p


def helper_json(*args):
    p = helper(*args, capture=True)
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise RuntimeError((p.stderr or p.stdout or "").strip() or f"{args[0]} failed") from None


# --- terminal output in Arch-Update's style --------------------------------

def main_msg(text):
    print(f"\n{BLUE}==>{RESET}{BOLD} {text}{RESET}", flush=True)


def info_msg(text):
    print(f"{GREEN}==>{RESET}{BOLD} {text}{RESET}", flush=True)


def warn_msg(text):
    print(f"{YELLOW}==> WARNING:{RESET}{BOLD} {text}{RESET}", flush=True)


def error_msg(text):
    print(f"{RED}==> ERROR:{RESET}{BOLD} {text}{RESET}", flush=True)


def ask(question, default=True):
    hint = "[Y/n]" if default else "[y/N]"
    try:
        answer = input(f"{BLUE}->{RESET}{BOLD} {question} {hint}{RESET} ").strip().lower()
    except EOFError:
        print()
        return False
    if not answer:
        return default
    return answer in ("y", "yes")


def header():
    print(f"\n{PURPLE}    Gentoo Update{RESET}  {DIM}{VERSION}{RESET}")


def run_with_spinner(label, cmd):
    """Run cmd quietly, showing a spinner; returns (returncode, output)."""
    # Into a file: a pipe nobody reads until the end blocks cmd once it is full (64 KiB).
    with tempfile.TemporaryFile("w+", errors="replace") as out:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
        i = 0
        tty_out = sys.stdout.isatty()
        while p.poll() is None:
            if tty_out:
                print(f"\r  {frames[i % len(frames)]} {label}", end="", flush=True)
            i += 1
            time.sleep(0.1)
        if tty_out:
            print("\r\x1b[2K", end="", flush=True)
        out.seek(0)
        return p.returncode, out.read()


# --- the progress view ------------------------------------------------------

class StatusBar:
    """A status line on the terminal's last row, with the log scrolling above."""

    def __init__(self):
        self.on = False
        self.rows = self.cols = 0
        self.text = ""

    def _out(self, s):
        os.write(1, s.encode())

    def _cursor_row(self):
        self._out("\x1b[6n")
        buf = b""
        deadline = time.time() + 0.5
        while time.time() < deadline:
            r, _, _ = select.select([0], [], [], 0.05)
            if r:
                buf += os.read(0, 64)
                m = re.search(rb"\x1b\[(\d+);(\d+)R", buf)
                if m:
                    return int(m.group(1))
        return None

    def setup(self):
        try:
            self.cols, self.rows = os.get_terminal_size()
        except OSError:
            return
        if self.rows < 6:
            return
        row = self._cursor_row() or self.rows
        if row >= self.rows:
            self._out("\n")
            row = self.rows - 1
        self._out(f"\x1b[1;{self.rows - 1}r\x1b[{row};1H")
        self.on = True

    def resize(self):
        if not self.on:
            return
        with contextlib.suppress(OSError):
            self.cols, self.rows = os.get_terminal_size()
        self._out(f"\x1b[1;{self.rows - 1}r\x1b[{self.rows - 1};1H\n")
        self.draw(self.text)

    def draw(self, text):
        self.text = text
        if not self.on:
            return
        shown = text if len(text) <= self.cols else text[: self.cols - 1] + "…"
        self._out(f"\x1b7\x1b[{self.rows};1H\x1b[2K\x1b[7m{shown}{' ' * max(0, self.cols - len(shown))}\x1b[0m\x1b8")

    def teardown(self):
        if not self.on:
            return
        self._out(f"\x1b7\x1b[{self.rows};1H\x1b[2K\x1b8\x1b7\x1b[r\x1b8")
        self.on = False


OSC = re.compile(rb"\x1b\][^\x07\x1b]*(\x07|\x1b\\)")


def watch(follow_note=True):
    """Follow the running update. Returns "done", "failed", "paused" or "none"."""
    st, prog, _pend, _checking = snapshot()
    job = st.get("job") or {}
    log = (prog or {}).get("log") or job.get("log")
    if not log or not (prog or st.get("status") == "running"):
        return "none"
    if follow_note:
        print(f"{DIM}  Runs in the background: closing this window leaves it running, and Ctrl+C pauses it.\n"
              f"  A paused update carries on where it stopped, even after a reboot.{RESET}\n", flush=True)
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    old_attrs = termios.tcgetattr(0) if interactive else None
    bar = StatusBar()
    flags = {"int": False, "winch": False}
    prompt = False
    pause_sent = False

    def pause():
        if not send_request("pause"):
            bar.draw(" Pausing needs your password: the gentoo-update service isn't running ")
            helper("pause", capture=True)

    old_int = signal.signal(signal.SIGINT, lambda *_: flags.__setitem__("int", True))
    old_winch = signal.signal(signal.SIGWINCH, lambda *_: flags.__setitem__("winch", True))
    try:
        if interactive:
            tty.setcbreak(0)
            attrs = termios.tcgetattr(0)
            attrs[3] &= ~termios.ECHO
            termios.tcsetattr(0, termios.TCSANOW, attrs)
            bar.setup()
        try:
            f = open(log, "rb")
        except OSError:
            return "none"
        with f:
            # Start at this run's header: a resumed job's log also holds the
            # runs before it.
            data = f.read()
            start = data.rfind(b"\x1b[1;35m==>")
            f.seek(start if start > 0 else 0)
            gone_since = None
            last_draw = 0
            pending = b""
            while True:
                chunk = f.read(65536)
                if chunk:
                    data = OSC.sub(b"", pending + chunk)
                    # Hold back an escape sequence cut in half by the read.
                    cut = data.rfind(b"\x1b")
                    if cut != -1 and not re.match(rb"\x1b(\[[0-9;?]*[@-~]|[^\[\]])", data[cut:]):
                        data, pending = data[:cut], data[cut:]
                    else:
                        pending = b""
                    os.write(1, data)
                    continue
                if flags["winch"]:
                    flags["winch"] = False
                    bar.resize()
                if flags["int"]:
                    flags["int"] = False
                    if prompt or not interactive:
                        prompt = False
                        if not pause_sent:
                            pause_sent = True
                            pause()
                    else:
                        prompt = True
                        bar.draw(" Pause the update? It keeps its progress and resumes later, even after a reboot. [Y/n] ")
                if interactive:
                    r, _, _ = select.select([0], [], [], 0.25)
                    if r:
                        key = os.read(0, 16)
                        if prompt:
                            prompt = False
                            if key[:1] in (b"y", b"Y", b"\r", b"\n"):
                                pause_sent = True
                                pause()
                            last_draw = 0
                else:
                    time.sleep(0.5)
                st, prog, _pend, _checking = snapshot()
                if prog:
                    gone_since = None
                    if not prompt and time.time() - last_draw >= 1:
                        bar.draw(status_text(prog, pause_sent))
                        last_draw = time.time()
                    continue
                if st.get("status") == "running":
                    # Between steps, or the runner died; give it a moment.
                    gone_since = gone_since or time.time()
                    if time.time() - gone_since < 8:
                        continue
                tail = f.read()
                if tail:
                    os.write(1, OSC.sub(b"", pending + tail))
                break
    finally:
        bar.teardown()
        if old_attrs is not None:
            termios.tcsetattr(0, termios.TCSANOW, old_attrs)
        signal.signal(signal.SIGINT, old_int)
        signal.signal(signal.SIGWINCH, old_winch)
    print(flush=True)
    st = read_json(STATE) or {}
    if st.get("status") in ("paused", "running"):
        return "paused"
    last = st.get("last") or {}
    return "done" if last.get("result") == "ok" else "failed"


def status_text(prog, pause_sent=False):
    if prog.get("status") == "pausing" or pause_sent:
        message = re.sub(r"^Pausing:\s*", "", prog.get("message") or "") or "stopping the build"
        return f" Pausing… {message} "
    if prog.get("status") == "waiting":
        return " Waiting for the update check to finish… "
    s = f" {prog.get('done', 0)}/{prog.get('total', 0)}"
    tasks = prog.get("tasks") or []
    if tasks:
        s += " · " + task_line(tasks[0])
        if len(tasks) > 1:
            s += f" (+{len(tasks) - 1} more)"
    elif prog.get("stage") == "repair":
        s += " · repairing interrupted merges"
    if prog.get("eta"):
        s += f" · about {fmt_duration(prog['eta'])} left"
    return s + " · Ctrl+C pauses "


# --- the guided update ------------------------------------------------------

def news_step():
    main_msg("Looking for Gentoo news...")
    try:
        count = int(subprocess.run(["eselect", "news", "count", "new"], capture_output=True, text=True).stdout.strip() or 0)
    except (OSError, ValueError):
        count = 0
    if count == 0:
        info_msg("No unread Gentoo news")
        return
    items = []
    out = subprocess.run(["eselect", "--colour=no", "news", "list"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        m = re.match(r"\s*\[\d+\]\s+N\s+(\d{4}-\d{2}-\d{2})\s+(.*)", line)
        if m:
            items.append((m.group(1), m.group(2).strip()))
    items.reverse()
    main_msg(f"Gentoo news ({count} unread):")
    for date, title in items[:6]:
        print(f"  {DIM}{date}{RESET}  {title}")
    if len(items) > 6:
        print(f"  {DIM}... and {len(items) - 6} older{RESET}")
    if ask("Read them now? (they are marked as read)", default=False):
        cmd = helper_cmd(["news-read"])
        reader = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        subprocess.call(shlex.split(os.environ.get("PAGER") or "less -R"), stdin=reader.stdout)
        reader.wait()


def show_packages(pend):
    pkgs = pend["packages"]
    parts = []
    if pend.get("binary"):
        parts.append(f"{pend['binary']} binary")
    if pend.get("source"):
        part = f"{pend['source']} to compile"
        if pend.get("compile_seconds"):
            part += f" (about {fmt_duration(pend['compile_seconds'])})"
        parts.append(part)
    main_msg(f"Packages ({len(pkgs)}): " + ", ".join(parts))
    width = max(len(p["cp"]) for p in pkgs)
    vwidth = max(len(f"{p['old']} -> {p['version']}" if p.get("old") else p["version"]) for p in pkgs)
    for p in pkgs:
        kind = f"{GREEN}binary {RESET}" if p["binary"] else f"{YELLOW}compile{RESET}"
        ver = f"{p['old']} -> {p['version']}" if p.get("old") else p["version"]
        flags = p.get("flags", "")
        note = "new" if "N" in flags else "downgrade" if "D" in flags else "rebuild" if "R" in flags or "r" in flags else ""
        if p["binary"]:
            right = fmt_size(p.get("size_kib")) if p.get("size_kib") else ""
        elif p.get("estimate"):
            right = f"~{fmt_duration(p['estimate'])}" + ("?" if p.get("estimate_source") == "guess" else "")
        else:
            right = "?"
        print(f"  {kind}  {p['cp']:<{width}}  {ver:<{vwidth}}  {DIM}{note:<9}{RESET} {right:>9}")
    if any(p.get("estimate_source") == "guess" for p in pkgs):
        print(f"  {DIM}~? is a guess from the source size: never compiled on this machine before.{RESET}")


def show_skipped(pend):
    if pend.get("skipped"):
        head, *lines = skipped_text(pend["skipped"])
        warn_msg(head)
        print("\n".join(lines))


def fix_step():
    """Offer the package.use lines that would let emerge calculate the update.
    True if they were added."""
    main_msg("Looking for a fix...")
    _rc, out = run_with_spinner("Trying USE changes", helper_cmd(["fix-list"]))
    try:
        fix = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        fix = {"ok": False, "error": out}
    if not fix.get("ok"):
        warn_msg("No fix to offer: it takes more than USE changes (a keyword, a mask, a blocker). The error above says what.")
        return False
    if not fix["lines"]:
        return True  # settled meanwhile
    print(f"  {plural(len(fix['lines']), 'USE change')} would let emerge calculate the update "
          f"({plural(fix['packages'], 'package')}, {fix['source']} to compile):")
    for line in fix["lines"]:
        print(f"    {line}")
    if not ask("Add them to /etc/portage/package.use/gentoo-update?", default=False):
        return False
    return helper("fix-apply", fix["hash"]).returncode == 0


def plan_step():
    main_msg("Looking for updates...")
    rc, out = run_with_spinner("Calculating dependencies", helper_cmd(["plan"]))
    pend = read_json(PENDING)
    if pend is None or (rc != 0 and pend.get("ok")):
        error_msg("Could not calculate the update:")
        print(out)
        return None
    if not pend.get("ok"):
        error_msg("emerge could not calculate the update:")
        print(pend.get("error") or out)
        return plan_step() if fix_step() else None
    return pend


def show_run_log():
    """This run's part of the job log: why it stopped before it got going."""
    log = ((read_json(STATE) or {}).get("job") or {}).get("log")
    with contextlib.suppress(OSError, TypeError):
        data = Path(log).read_bytes()
        start = data.rfind(b"\x1b[1;35m==>")
        text = OSC.sub(b"", data[max(start, 0):]).decode("utf-8", "replace").rstrip()
        print("\n".join(text.splitlines()[-20:]) + RESET, flush=True)


def run_job(kind):
    """Start an update and follow it. Returns watch()'s outcome, or "notstarted"."""
    p = helper("start", kind, capture=True)
    if p.returncode != 0:
        error_msg((p.stdout or p.stderr).strip() or "The update did not start.")
        show_run_log()
        return "notstarted"
    return watch()


def report_job(outcome):
    st = read_json(STATE) or {}
    if outcome == "paused":
        job = st.get("job") or {}
        done = len(job.get("done_cpvs", []))
        info_msg(f"Update paused after {plural(done, 'package')}.")
        for sb in job.get("saved", []):
            print(f"  {sb['cpv']}: {sb.get('phase', 'compile')} progress saved"
                  + (f" ({fmt_bytes(sb['size'])})" if sb.get("size") else ""))
        print("  Resume it from the tray icon or by running gentoo-update; it survives a reboot.")
        return
    last = st.get("last") or {}
    if last.get("failed"):
        error_msg(f"{plural(len(last['failed']), 'package')} failed: {', '.join(last['failed'])}")
        print(f"  Log: {last.get('log')}")
    for err in last.get("errors", []):
        error_msg(err)


def post_info():
    try:
        return helper_json("post-info")
    except RuntimeError as e:
        warn_msg(f"Skipping the post-update checks: {e}")
        return None


def post_update_steps(updated):
    if not authenticate("for the post-update steps"):
        warn_msg("Skipped the post-update steps: they need root.")
        return
    info = post_info()
    if info is None:
        return
    main_msg("Looking for configuration files to update...")
    cfgs = info.get("config_files") or []
    if cfgs:
        print(f"  {plural(len(cfgs), 'file')} with updates waiting:")
        for c in cfgs:
            print(f"    {c}")
        if ask("Merge them now with dispatch-conf?", default=True):
            subprocess.call(["sudo", "dispatch-conf"])
    else:
        info_msg("No configuration files to update")

    if updated:
        main_msg("Looking for packages that are no longer needed...")
        _rc, out = run_with_spinner("Calculating dependencies", helper_cmd(["depclean-list"]))
        try:
            dc = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            dc = {"ok": False, "error": out}
        if not dc.get("ok"):
            warn_msg("emerge --depclean could not work out what is unneeded:")
            print(dc.get("error") or out)
        elif dc["packages"]:
            print(f"  {plural(len(dc['packages']), 'package')} nothing needs any more:")
            for atom in dc["packages"]:
                print(f"    {atom.lstrip('=')}")
            if ask("Remove them (emerge --depclean)?", default=False):
                helper("depclean", dc["hash"])
                info = post_info() or info
        else:
            info_msg("No unneeded packages")

    main_msg("Looking for old kernels...")
    old = info.get("old_kernels") or {}
    if old.get("paths"):
        print(f"  No package owns these any more ({fmt_bytes(old.get('size'))}):")
        for name in old["names"]:
            print(f"    Linux {name}")
        if ask("Remove them from /boot and /lib/modules?", default=True):
            helper("remove-kernels", old["hash"])
    else:
        info_msg("No old kernels")

    if info.get("preserved_libs"):
        main_msg("Rebuilding packages that use replaced libraries (@preserved-rebuild)...")
        outcome = run_job("preserved-rebuild")
        if outcome != "notstarted":
            report_job(outcome)
        if outcome == "paused":
            return
        info = post_info() or info

    main_msg("Looking for services that need a restart...")
    svc = info.get("services") or {}
    if svc.get("restart"):
        print(f"  Using replaced files: {', '.join(svc['restart'])}")
        if ask("Restart them now?", default=True):
            helper("restart-services", svc["hash"])
    if svc.get("manual"):
        warn_msg(f"These pick up the update after a reboot: {', '.join(svc['manual'])}")
    if svc.get("session"):
        names = ", ".join(svc["session"][:6]) + (", ..." if len(svc["session"]) > 6 else "")
        print(f"  Programs in your session still use replaced files ({names}); "
              "log out and back in to restart them.")
    if not (svc.get("restart") or svc.get("manual") or svc.get("session")):
        info_msg("No services need a restart")

    kernel = info.get("kernel") or {}
    if kernel.get("reboot") or svc.get("reboot"):
        if kernel.get("reboot"):
            main_msg(f"Reboot required: Linux {kernel.get('newest')} is installed, {kernel.get('running')} is running")
        else:
            main_msg("Reboot required: the init process still uses replaced files")
        if ask("Reboot now?", default=False):
            subprocess.call(["loginctl", "reboot"])


def paused_step(discard_first=False):
    """A paused update exists. Returns "resumed", "discarded" or "kept"."""
    st = read_json(STATE) or {}
    job = st.get("job") or {}
    done = len(job.get("done_cpvs", []))
    total = max(job.get("planned", 0), done)
    why = {"shutdown": "at shutdown", "interrupted": "by a power loss or crash",
           "error": "by an error"}.get(job.get("pause_reason"), "")
    main_msg(f"A paused update is waiting{' (stopped ' + why + ')' if why else ''}:")
    print(f"  {done}{f' of {total}' if total else ''} packages done, started {time.strftime('%a %d %b %H:%M', time.localtime(job.get('started', 0)))}")
    for sb in job.get("saved", []):
        spent = f", {fmt_duration(sb['spent'])} in" if sb.get("spent", 0) >= 1 else ""
        print(f"  {sb['cpv']}: {sb.get('phase', 'compile')} saved{spent}"
              + (f" ({fmt_bytes(sb['size'])} on disk)" if sb.get("size") else ""))
    if not discard_first and ask("Resume it now?", default=True):
        return "resumed" if authenticate("to resume the update") else "kept"
    if ask("Discard it? Its saved compile progress is deleted.", default=False):
        if not authenticate("to discard it"):
            return "kept"
        p = helper("discard", capture=True)
        if p.returncode != 0:
            error_msg((p.stdout or p.stderr).strip())
            return "kept"
        return "discarded"
    return "kept"


def flow(args):
    header()
    st, prog, _pend, _checking = snapshot()

    if prog or st.get("status") == "running" and prog is None and runner_maybe_starting():
        main_msg("An update is running in the background")
        outcome = watch()
        report_job(outcome)
        if outcome != "paused":
            post_update_steps(updated=True)
            finish(outcome)
        return 0

    if st.get("status") in ("paused", "running"):
        choice = paused_step(discard_first=args.discard)
        if choice == "resumed":
            p = helper("resume", capture=True)
            if p.returncode != 0:
                error_msg((p.stdout or p.stderr).strip())
                show_run_log()
                return 1
            main_msg("Resuming the update")
            outcome = watch()
            report_job(outcome)
            if outcome != "paused":
                post_update_steps(updated=True)
                finish(outcome)
            return 0
        if choice == "kept" or args.discard:
            if choice == "discarded":
                info_msg("Discarded the paused update")
            return 0

    if not authenticate("to update the system"):
        return 1
    if not args.no_sync:
        main_msg("Synchronizing package repositories...")
        if helper(*(["sync", "--force"] if args.sync else ["sync"])).returncode != 0:
            warn_msg("Syncing failed; looking for updates in the repositories as they are.")

    news_step()

    pend = plan_step()
    if pend is None:
        return 1
    if not pend["packages"]:
        show_skipped(pend)
        info_msg("Nothing else to update" if pend.get("skipped") else "The system is up to date")
        post_update_steps(updated=False)
        finish("done", updated=False)
        return 0

    show_packages(pend)
    show_skipped(pend)
    if not ask("Proceed with update?", default=True):
        return 0

    main_msg("Updating packages...")
    outcome = run_job("world")
    if outcome == "notstarted":
        return 1
    report_job(outcome)
    if outcome == "paused":
        return 0
    post_update_steps(updated=True)
    finish(outcome)
    return 0


def runner_maybe_starting():
    # state says running but no progress yet: a runner between steps or starting
    time.sleep(1.5)
    return snapshot()[1] is not None


def finish(outcome, updated=True):
    if outcome == "done":
        info_msg("The update has been applied" if updated else "Done")
    else:
        warn_msg("The update finished with problems; see above")
    # The bar's own update icon, where the tray icon isn't running.
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        subprocess.run(["omarchy-shell", "-q", "omarchy.system-update", "refresh"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)


# --- launching the window ---------------------------------------------------

def hyprland_window():
    with contextlib.suppress(Exception):
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=3).stdout
        for c in json.loads(out):
            if c.get("title") == WINDOW_TITLE:
                return c.get("address")
    return None


def open_window(extra=()):
    """Open the update window, or focus it if it is open. Returns the
    terminal's Popen when it started one."""
    addr = hyprland_window()
    if addr:
        r = subprocess.run(["hyprctl", "dispatch", f'hl.dsp.focus({{ window = "address:{addr}" }})'],
                           capture_output=True, text=True)
        if r.returncode != 0 or "error" in (r.stdout + r.stderr).lower():
            subprocess.run(["hyprctl", "dispatch", "focuswindow", f"address:{addr}"], capture_output=True)
        return None
    me = shutil.which("gentoo-update") or os.path.realpath(sys.argv[0])
    inner = [me, "--window", *extra]
    if shutil.which("foot"):
        cmd = ["foot", f"--app-id={WINDOW_APP_ID}", f"--title={WINDOW_TITLE}", *inner]
    else:
        cmd = ["xdg-terminal-exec", f"--app-id={WINDOW_APP_ID}", f"--title={WINDOW_TITLE}", "-e", *inner]
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def open_log_window(path):
    cmd = ["foot", f"--app-id={WINDOW_APP_ID}", f"--title={WINDOW_TITLE} log", "less", "-R", "+G", path]
    if not shutil.which("foot"):
        cmd = ["xdg-terminal-exec", f"--app-id={WINDOW_APP_ID}", "-e", "less", "-R", "+G", path]
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def last_log():
    st, prog, _pend, _checking = snapshot()
    return (prog or {}).get("log") or (st.get("job") or {}).get("log") or (st.get("last") or {}).get("log")


# --- small commands ---------------------------------------------------------

def cmd_status(args):
    st, prog, pend, checking = snapshot()
    fresh = pend and pend.get("ok") and not pend.get("stale")
    pending = pend.get("packages") if fresh else []
    skipped = pend.get("skipped") or [] if fresh else []
    paused = st.get("status") in ("paused", "running") and not prog
    if args.quiet:
        return 0 if (prog or paused or pending) else 1
    if args.json:
        json.dump({"state": st, "progress": prog, "pending": pend, "checking": checking}, sys.stdout, indent=1)
        print()
        return 0
    if prog:
        print("Updating:" + status_text(prog).replace(" · Ctrl+C pauses ", ""))
    elif paused:
        job = st.get("job") or {}
        print(f"Paused: {len(job.get('done_cpvs', []))} packages done; resume with: gentoo-update resume")
    elif checking:
        print("Checking for updates")
    elif pend and not pend.get("ok"):
        print("emerge can't calculate the update; run gentoo-update to see why")
    elif pend and pend.get("stale"):
        print("Not checked since the last update; run: gentoo-update check")
    elif pending:
        print(f"{plural(len(pending), 'update')} available")
    elif not skipped:
        print("Up to date" if pend else "Not checked yet")
    if skipped:
        print("\n".join(skipped_text(skipped)))
    return 0


def wait_for_check(before):
    """Until the check the service was asked for has been and gone."""
    start = time.time()
    seen = False
    while True:
        checking = snapshot()[3]
        seen = seen or checking
        checked = (read_json(PENDING) or {}).get("checked", 0)
        if not checking and (seen or checked != before or time.time() - start > 10):
            return
        time.sleep(0.5)


def cmd_check(_args):
    before = (read_json(PENDING) or {}).get("checked", 0)
    if send_request("check"):
        print("Checking for updates...", flush=True)
        wait_for_check(before)
        rc = 0
    else:
        if not authenticate("to check for updates (the gentoo-update service isn't running)"):
            return 1
        rc = helper("check").returncode
    cmd_status(argparse.Namespace(quiet=False, json=False))
    return rc


def cmd_pause(_args):
    if not snapshot()[1]:
        print("No update is running.")
        return 1
    if send_request("pause"):
        print("Pausing the update (a merge in progress finishes first).")
        return 0
    if not authenticate("to pause the update (the gentoo-update service isn't running)"):
        return 1
    return helper("pause").returncode


def cmd_root(verb, why):
    def run(_args):
        if not authenticate(why):
            return 1
        return helper(verb).returncode
    return run


def cmd_log(_args):
    path = last_log()
    if not path:
        print("No update log yet.")
        return 1
    return subprocess.call(["less", "-R", "+G", path])


# --- the tray icon ----------------------------------------------------------

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="ContextMenu"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Activate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Scroll"><arg name="delta" type="i" direction="in"/><arg name="orientation" type="s" direction="in"/></method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg name="status" type="s"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
    <signal name="ItemActivationRequested">
      <arg type="i" name="id"/>
      <arg type="u" name="timestamp"/>
    </signal>
  </interface>
</node>
"""


class MenuItem:
    def __init__(self, label="", action=None, enabled=True, separator=False, children=None):
        self.id = 0
        self.label = label
        self.action = action
        self.enabled = enabled
        self.separator = separator
        self.children = children or []

    def props(self, GLib, names=()):
        p = {}
        if self.separator:
            p["type"] = GLib.Variant("s", "separator")
        else:
            p["label"] = GLib.Variant("s", self.label.replace("_", "__"))
            p["enabled"] = GLib.Variant("b", self.enabled)
        p["visible"] = GLib.Variant("b", True)
        if self.children:
            p["children-display"] = GLib.Variant("s", "submenu")
        if names:
            p = {k: v for k, v in p.items() if k in names}
        return p


class Tray:
    ITEM_PATH = "/StatusNotifierItem"
    MENU_PATH = "/MenuBar"

    def __init__(self):
        import gi

        gi.require_version("Gio", "2.0")
        gi.require_version("GLib", "2.0")
        from gi.repository import Gio, GLib

        self.Gio, self.GLib = Gio, GLib
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as e:
            # At logout the bus goes first: GLib ends the running tray with
            # SIGTERM, and the respawner starts it once more, too late.
            sys.exit(f"gentoo-update tray: no session bus ({e.message})")
        self.started = time.time()
        self.memory = read_json(USER_STATE / "tray.json") or {}
        self.view = {}
        self.icon = "gentoo-update-symbolic"
        self.tooltip = ("Gentoo Update", "")
        self.revision = 1
        self.items = {}
        self.root = MenuItem()
        self.notifications = {}
        self.notifier_up = False
        self.service_warned = False
        self.notify_queue = []
        self.check_asked = 0
        self.fast_until = 0
        self.children = []  # terminals the tray opened, reaped in tick()
        self.last_poll = 0

    # -- D-Bus plumbing

    def request_name(self, name):
        GLib = self.GLib
        reply = self.bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
            GLib.Variant("(su)", (name, 4)), GLib.VariantType("(u)"), self.Gio.DBusCallFlags.NONE, -1, None)
        return reply.unpack()[0] in (1, 4)

    def start(self):
        Gio, GLib = self.Gio, self.GLib
        if not self.request_name("org.omarchy_gentoo.GentooUpdate"):
            print("gentoo-update tray: already running", file=sys.stderr)
            return 0
        self.item_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        self.bus.register_object_with_closures2(self.ITEM_PATH, sni, self.on_item_call, self.on_item_get, None)
        self.bus.register_object_with_closures2(self.MENU_PATH, menu, self.on_menu_call, self.on_menu_get, None)
        self.request_name(self.item_name)
        Gio.bus_watch_name_on_connection(self.bus, "org.kde.StatusNotifierWatcher",
                                         Gio.BusNameWatcherFlags.NONE, self.on_watcher, None)
        # At login the tray can start before the shell's notification server.
        Gio.bus_watch_name_on_connection(self.bus, "org.freedesktop.Notifications",
                                         Gio.BusNameWatcherFlags.NONE, self.on_notifier_up, self.on_notifier_down)
        self.bus.signal_subscribe(None, "org.freedesktop.Notifications", "ActionInvoked",
                                  "/org/freedesktop/Notifications", None, Gio.DBusSignalFlags.NONE,
                                  self.on_notification_action)
        self.refresh(initial=True)
        GLib.timeout_add(1000, self.tick)
        GLib.idle_add(self.first_run_setup)
        # The service starts at boot; give it a minute before saying it didn't.
        GLib.timeout_add_seconds(60, self.check_service)
        GLib.MainLoop().run()
        return 0

    def on_watcher(self, _conn, _name, _owner):
        self.bus.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher",
                      "RegisterStatusNotifierItem", self.GLib.Variant("(s)", (self.item_name,)), None,
                      self.Gio.DBusCallFlags.NONE, -1, None, None)

    def emit(self, path, iface, name, params=None):
        with contextlib.suppress(Exception):
            self.bus.emit_signal(None, path, iface, name, params)

    def on_item_get(self, _conn, _sender, _path, _iface, prop):
        V = self.GLib.Variant
        title, desc = self.tooltip
        values = {
            "Category": V("s", "SystemServices"),
            "Id": V("s", TRAY_ID),
            "Title": V("s", "Gentoo Update"),
            "Status": V("s", "Active"),
            "WindowId": V("i", 0),
            "IconThemePath": V("s", ICON_DIR),
            "IconName": V("s", self.icon),
            "IconPixmap": V("a(iiay)", []),
            "OverlayIconName": V("s", ""),
            "OverlayIconPixmap": V("a(iiay)", []),
            "AttentionIconName": V("s", ""),
            "AttentionIconPixmap": V("a(iiay)", []),
            "AttentionMovieName": V("s", ""),
            "ToolTip": V("(sa(iiay)ss)", (self.icon, [], title, desc)),
            "ItemIsMenu": V("b", False),
            "Menu": V("o", self.MENU_PATH),
        }
        return values.get(prop)

    def on_item_call(self, _conn, _sender, _path, _iface, method, _params, invocation):
        if method == "Activate":
            self.open_window()
        elif method == "SecondaryActivate":
            self.check_now()
        invocation.return_value(None)

    def on_menu_get(self, _conn, _sender, _path, _iface, prop):
        V = self.GLib.Variant
        return {
            "Version": V("u", 3), "TextDirection": V("s", "ltr"), "Status": V("s", "normal"),
            "IconThemePath": V("as", [ICON_DIR]),
        }.get(prop)

    def layout(self, item, depth, names):
        children = []
        if depth != 0:
            children = [self.GLib.Variant("(ia{sv}av)", self.layout(c, depth - 1, names)) for c in item.children]
        return (item.id, item.props(self.GLib, names), children)

    def on_menu_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        V = self.GLib.Variant
        args = params.unpack()
        if method == "GetLayout":
            parent, depth, names = args
            item = self.items.get(parent, self.root)
            invocation.return_value(V("(u(ia{sv}av))", (self.revision, self.layout(item, depth, names))))
        elif method == "GetGroupProperties":
            ids, names = args
            out = [(i, self.items[i].props(self.GLib, names)) for i in (ids or self.items) if i in self.items]
            invocation.return_value(V("(a(ia{sv}))", (out,)))
        elif method == "GetProperty":
            item = self.items.get(args[0])
            value = item.props(self.GLib).get(args[1]) if item else None
            invocation.return_value(V("(v)", (value or V("s", ""),)))
        elif method == "Event":
            item_id, event = args[0], args[1]
            invocation.return_value(None)
            if event == "clicked" and item_id in self.items and self.items[item_id].action:
                self.GLib.idle_add(self.items[item_id].action)
        elif method == "EventGroup":
            for item_id, event, _data, _ts in args[0]:
                if event == "clicked" and item_id in self.items and self.items[item_id].action:
                    self.GLib.idle_add(self.items[item_id].action)
            invocation.return_value(V("(ai)", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(V("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(V("(aiai)", ([], [])))
        else:
            invocation.return_value(None)

    # -- state

    def tick(self):
        self.children = [p for p in self.children if p.poll() is None]
        t = time.time()
        busy = self.view.get("state") in ("updating", "pausing", "checking")
        if busy or t < self.fast_until or t - self.last_poll >= 15:
            self.refresh()
        return True

    def refresh(self, initial=False):
        self.last_poll = time.time()
        st, prog, pend, checking = snapshot()
        # Until the service has picked up a "check" (or decided against it).
        checking = checking or time.time() - self.check_asked < 5
        last = st.get("last") or {}
        pending = pend.get("packages") or [] if pend and pend.get("ok") else []
        stale = bool(pend and pend.get("stale"))
        skipped = pend.get("skipped") or [] if pend and pend.get("ok") and not stale else []
        if prog:
            state = "pausing" if prog.get("status") == "pausing" else "updating"
        elif st.get("status") in ("paused", "running"):
            state = "paused"
        elif checking:
            state = "checking"
        elif pend and not pend.get("ok"):
            state = "error"
        elif last.get("result") == "failed" and last.get("finished", 0) > (pend or {}).get("checked", 0):
            state = "error"
        elif skipped:
            state = "skipped"
        elif pending and not stale:
            state = "available"
        elif pend:
            state = "uptodate"
        else:
            state = "unknown"
        view = {"state": state, "st": st, "prog": prog, "pend": pend, "pending": pending, "skipped": skipped}
        self.apply(view, initial)

    def apply(self, view, initial):
        state, st = view["state"], view["st"]
        pending = view["pending"]
        job = st.get("job") or {}
        icon = {
            "updating": "gentoo-update-updating-symbolic", "pausing": "gentoo-update-updating-symbolic",
            "paused": "gentoo-update-paused-symbolic", "checking": "gentoo-update-checking-symbolic",
            "error": "gentoo-update-error-symbolic", "skipped": "gentoo-update-error-symbolic",
            "available": "gentoo-update-available-symbolic",
        }.get(state, "gentoo-update-symbolic")
        title, desc = self.describe(view)
        old_state = self.view.get("state")
        if icon != self.icon:
            self.icon = icon
            self.emit(self.ITEM_PATH, "org.kde.StatusNotifierItem", "NewIcon")
        if (title, desc) != self.tooltip:
            self.tooltip = (title, desc)
            self.emit(self.ITEM_PATH, "org.kde.StatusNotifierItem", "NewToolTip")
        menu_key = (state, len(pending), tuple(p["cpv"] for p in pending[:40]), title,
                    tuple(s["package"] for s in view["skipped"]),
                    bool(job.get("saved")), bool((st.get("last") or {}).get("log") or job.get("log")))
        if menu_key != self.view.get("menu_key"):
            self.build_menu(view)
        view["menu_key"] = menu_key
        self.view = view
        self.notify_changes(old_state, view, initial)

    def describe(self, view):
        state, prog, pend, st = view["state"], view["prog"], view["pend"], view["st"]
        pending = view["pending"]
        job = st.get("job") or {}
        if state in ("updating", "pausing"):
            done, total = job_counts(st, prog)
            if state == "pausing":
                return "Pausing the update…", prog.get("message") or ""
            tasks = prog.get("tasks") or []
            title = f"Updating Gentoo · {done}/{total}"
            if tasks:
                title += " · " + task_line(tasks[0])
            desc = f"About {fmt_duration(prog['eta'])} left" if prog.get("eta") else ""
            return title, desc
        if state == "paused":
            done, total = job_counts(st, None)
            saved = job.get("saved") or []
            title = f"Update paused · {done}{f'/{total}' if total else ''} done"
            if saved:
                title += " · compile progress saved"
            return title + " · click to resume", ""
        if state == "checking":
            return "Checking for updates…", ""
        if state == "error":
            if pend and not pend.get("ok"):
                return "Updates need attention · emerge can't calculate them", "Click to see why"
            failed = (st.get("last") or {}).get("failed") or []
            return f"Last update had problems{': ' + ', '.join(short_name(f) for f in failed[:3]) if failed else ''}", ""
        if state == "skipped":
            more = f"{plural(len(pending), 'other update')} available · " if pending else ""
            return (f"Updates need attention · {len(view['skipped'])} skipped {skipped_why(view['skipped'])}",
                    more + "Click to see why")
        if state == "available":
            n = len(pending)
            title = f"{plural(n, 'update')} available"
            parts = []
            if pend.get("binary"):
                parts.append(f"{pend['binary']} binary")
            if pend.get("source"):
                parts.append(f"{pend['source']} to compile" + (f" (~{fmt_duration(pend['compile_seconds'])})" if pend.get("compile_seconds") else ""))
            return title + (" · " + ", ".join(parts) if parts else ""), ""
        if state == "uptodate":
            checked = time.strftime("%H:%M", time.localtime(pend.get("checked", 0)))
            return "Gentoo is up to date", f"Checked at {checked}"
        return "Gentoo Update · not checked yet", ""

    def build_menu(self, view):
        state = view["state"]
        pending = view["pending"]
        items = [MenuItem(self.tooltip[0], enabled=False), MenuItem(separator=True)]
        if state in ("updating", "pausing"):
            items.append(MenuItem("Show progress…", self.open_window))
            items.append(MenuItem("Pause update (resume later)", self.pause, enabled=state == "updating"))
        elif state == "paused":
            items.append(MenuItem("Resume update…", self.open_window))
            items.append(MenuItem("Discard paused update…", lambda: self.open_window(["--discard"])))
        elif pending and state in ("available", "skipped"):
            items.append(MenuItem(f"Update now ({len(pending)})…", self.open_window))
        else:
            items.append(MenuItem("Open updater…", self.open_window))
        items.append(MenuItem("Check for updates", self.check_now,
                              enabled=state not in ("updating", "pausing", "checking", "paused")))
        if pending and state in ("available", "error", "skipped"):
            subs = []
            for p in pending[:40]:
                ver = f"{p['old']} → {p['version']}" if p.get("old") else f"{p['version']} (new)"
                subs.append(MenuItem(f"{'binary ' if p['binary'] else 'compile'}  {p['cp']} {ver}", enabled=False))
            if len(pending) > 40:
                subs.append(MenuItem(f"… and {len(pending) - 40} more", enabled=False))
            items.append(MenuItem(separator=True))
            items.append(MenuItem(f"Pending updates ({len(pending)})", children=subs))
        if state == "skipped":
            if not pending:
                items.append(MenuItem(separator=True))
            subs = [MenuItem(line.strip(), enabled=False) for line in skipped_text(view["skipped"])[1:]]
            items.append(MenuItem(f"Skipped updates ({len(view['skipped'])})", children=subs))
        if last_log():
            items.append(MenuItem(separator=True))
            items.append(MenuItem("View update log", lambda: self.launched(open_log_window(last_log()))))
        self.root = MenuItem(children=items)
        self.items = {0: self.root}
        counter = [0]

        def number(item):
            for c in item.children:
                counter[0] += 1
                c.id = counter[0]
                self.items[c.id] = c
                number(c)

        number(self.root)
        self.revision += 1
        self.emit(self.MENU_PATH, "com.canonical.dbusmenu", "LayoutUpdated", self.GLib.Variant("(ui)", (self.revision, 0)))

    # -- notifications

    def remember(self, **kv):
        self.memory.update(kv)
        with contextlib.suppress(OSError):
            USER_STATE.mkdir(parents=True, exist_ok=True)
            tmp = USER_STATE / "tray.json.tmp"
            tmp.write_text(json.dumps(self.memory, indent=1))
            tmp.replace(USER_STATE / "tray.json")

    def on_notifier_up(self, _conn, _name, _owner):
        self.notifier_up = True
        queued, self.notify_queue = self.notify_queue, []
        for args in queued:
            self.notify(*args)

    def on_notifier_down(self, _conn, _name):
        self.notifier_up = False

    def notify(self, summary, body, actions=(("default", "Open"),)):
        if not self.notifier_up:
            self.notify_queue.append((summary, body, actions))
            return
        GLib = self.GLib
        flat = [x for pair in actions for x in pair]
        hints = {"desktop-entry": GLib.Variant("s", "gentoo-update")}
        params = GLib.Variant("(susssasa{sv}i)", ("Gentoo Update", 0, APP_ICON, summary, body, flat, hints, -1))

        def done(conn, res):
            with contextlib.suppress(Exception):
                self.notifications[conn.call_finish(res).unpack()[0]] = True

        self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify", params, GLib.VariantType("(u)"),
                      self.Gio.DBusCallFlags.NONE, -1, None, done)

    def on_notification_action(self, _conn, _sender, _path, _iface, _signal, params):
        nid, _action = params.unpack()
        if nid in self.notifications:
            self.open_window()

    def notify_changes(self, old_state, view, initial):
        state, st, pend = view["state"], view["st"], view["pend"]
        pending = view["pending"]
        job = st.get("job") or {}
        last = st.get("last") or {}
        if state in ("available", "skipped"):
            seen = set(self.memory.get("notified", []))
            current = [p["cpv"] for p in pending]
            if any(c not in seen for c in current):
                title, _ = self.describe({**view, "state": "available"})
                self.notify(title, "Click to review and install them.", (("default", "Update"), ("update", "Update now")))
                self.remember(notified=current)
        if last.get("id") and last.get("id") != self.memory.get("notified_result"):
            self.remember(notified_result=last["id"])
            if time.time() - last.get("finished", 0) < 86400:
                merged = last.get("merged", 0)
                if last.get("result") == "ok":
                    body = f"{plural(merged, 'package')} updated."
                    kernel = kernel_reboot_needed()
                    if kernel:
                        body += f" Reboot to start Linux {kernel}."
                    self.notify("System updated", body)
                elif last.get("result") == "failed":
                    failed = last.get("failed") or []
                    self.notify("Update finished with problems",
                                (f"Failed: {', '.join(failed[:4])}" if failed else "; ".join(last.get("errors", [])))
                                + ". Click for details.")
        if state == "paused":
            key = f"{job.get('id')}@{int(job.get('paused_at') or 0)}"
            if key != self.memory.get("notified_pause"):
                self.remember(notified_pause=key)
                done = len(job.get("done_cpvs", []))
                why = {"shutdown": " at shutdown", "interrupted": " by a power loss or crash",
                       "error": " by an error"}.get(job.get("pause_reason"), "")
                body = f"{plural(done, 'package')} done. " if done else ""
                if job.get("saved"):
                    body += "Compile progress was saved. "
                self.notify(f"Update paused{why}", body + "Click to resume.", (("default", "Resume"), ("resume", "Resume")))
        if pend and not pend.get("ok"):
            key = int(pend.get("checked", 0))
            if key != self.memory.get("notified_error"):
                self.remember(notified_error=key)
                self.notify("Updates need attention", "emerge can't calculate the update. Click to see why.")
        skipped = [s["package"] for s in view["skipped"]]
        if skipped and skipped != self.memory.get("notified_skipped"):
            self.remember(notified_skipped=skipped)
            self.notify("Updates need attention",
                        f"{plural(len(skipped), 'update')} skipped {skipped_why(view['skipped'])}. Click to see why.")

    # -- actions

    def launched(self, proc):
        if proc:
            self.children.append(proc)

    def open_window(self, extra=None):
        self.launched(open_window(extra or []))
        self.fast_until = time.time() + 30
        return False

    # The service (root) does the checking, hourly, and takes "check" and
    # "pause" from us; we only read the files it keeps.

    def service_down(self):
        if not self.service_warned:
            self.service_warned = True
            self.notify("Gentoo Update can't check for updates",
                        "The gentoo-update service isn't running. To start it: "
                        "sudo rc-service gentoo-update start")

    def check_service(self):
        if not service_running():
            self.service_down()
        return False

    def check_now(self):
        if send_request("check"):
            self.check_asked = time.time()
            self.fast_until = time.time() + 60
            self.refresh()
        else:
            self.service_down()
        return False

    def pause(self):
        if send_request("pause"):
            self.fast_until = time.time() + 60
        else:
            # Ctrl+C in the window pauses it, through sudo.
            self.service_down()
            self.open_window()
        return False

    # -- first run: make the icon visible in Omarchy's bar

    def first_run_setup(self):
        if self.memory.get("pinned"):
            return False
        cfg = Path.home() / ".config" / "omarchy" / "shell.json"
        data = read_json(cfg)
        changed = False
        if data:
            for section in (data.get("bar", {}).get("layout") or {}).values():
                for entry in section if isinstance(section, list) else []:
                    if isinstance(entry, dict) and entry.get("id") == "omarchy.tray":
                        pinned = list(entry.get("pinned") or [])
                        if TRAY_ID not in pinned and TRAY_ID not in (entry.get("hidden") or []):
                            entry["pinned"] = pinned + [TRAY_ID]
                            changed = True
        if changed:
            tmp = cfg.with_name(".shell.json.gentoo-update")
            tmp.write_text(json.dumps(data, indent=2) + "\n")
            tmp.replace(cfg)
            subprocess.run(["omarchy-shell", "shell", "reloadConfig"], capture_output=True)
        self.remember(pinned=True)
        return False


def cmd_tray(_args):
    return Tray().start()


# --- entry ------------------------------------------------------------------

def main(argv):
    ap = argparse.ArgumentParser(prog="gentoo-update", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 2)[2])
    ap.add_argument("--open", action="store_true", help="open (or focus) the update window")
    ap.add_argument("--window", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--discard", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--sync", action="store_true", help="sync even if the last sync was recent")
    ap.add_argument("--no-sync", action="store_true", help="don't sync")
    ap.add_argument("--version", action="version", version=f"gentoo-update {VERSION}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("tray")
    sub.add_parser("check")
    sub.add_parser("pause")
    sub.add_parser("resume")
    sub.add_parser("discard")
    sub.add_parser("log")
    p = sub.add_parser("status")
    p.add_argument("--quiet", "-q", action="store_true", help="exit 0 if updates wait or an update is running or paused")
    p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.open:
        open_window(["--discard"] if args.discard else [])
        return 0
    commands = {
        "tray": cmd_tray, "check": cmd_check, "pause": cmd_pause,
        "resume": cmd_root("resume", "to resume the update"),
        "discard": cmd_root("discard", "to discard the paused update"),
        "status": cmd_status, "log": cmd_log,
    }
    if args.cmd:
        return commands[args.cmd](args)
    try:
        rc = flow(args)
    except KeyboardInterrupt:
        print(f"\n{YELLOW}==>{RESET}{BOLD} Stopped{RESET}")
        rc = 130
    finally:
        # The window's terminal goes away with it; until then, sudo
        # shouldn't trust it any longer than the update needed.
        forget_password(drop=args.window)
    if args.window:
        with contextlib.suppress(EOFError, KeyboardInterrupt):
            input(f"\n{GREEN}==>{RESET}{BOLD} Press \"enter\" to quit{RESET} ")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
