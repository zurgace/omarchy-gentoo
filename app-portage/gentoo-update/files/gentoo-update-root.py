#!/usr/bin/python3 -I
# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

"""Root side of gentoo-update.

Syncs and checks for updates, runs the update itself as a background job that
can be paused and resumed (also across a shutdown), and answers the
post-update questions: configuration files, depclean, old kernels, services
that need a restart, a newly installed kernel.

The update window runs it through sudo, which asks for the user's password.
The OpenRC service runs `daemon`, `boot` and `shutdown`. The daemon checks for
updates in the background and takes two requests from the tray icon, "check"
(now) and "pause"; those are all anyone gets done as root without a password.
They come through a FIFO that only the wheel group can write to, and nothing
else written there is acted on.

Resuming a compile. Pausing interrupts emerge the way Ctrl+C does, after any
merge in progress has finished. That leaves the package's build directory
under PORTAGE_TMPDIR: unpacked sources, the objects built so far, the saved
ebuild environment and the phase markers. Resuming finishes that one package
with `ebuild <ebuild> merge`, which reloads the saved environment, skips the
phases that completed, and lets make or ninja carry on from the objects
already built; emerge then carries on with the rest of the update. emerge
can't finish that package itself: its setup phase re-sources the ebuild and
overwrites the saved environment, which loses what pkg_setup and src_configure
set (cargo's feature flags, for one).
"""

import argparse
import contextlib
import ctypes
import fcntl
import grp
import hashlib
import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

VERSION = "1.2.4"


def _path(var, default):
    # Overrides for the test harness. sudo resets the environment, so these
    # never reach a run started through sudo.
    value = None if "SUDO_USER" in os.environ else os.environ.get(var)
    return Path(value or default)


STATE_DIR = _path("GENTOO_UPDATE_STATE_DIR", "/var/lib/gentoo-update")
RUN_DIR = _path("GENTOO_UPDATE_RUN_DIR", "/run/gentoo-update")
LOG_DIR = _path("GENTOO_UPDATE_LOG_DIR", "/var/log/gentoo-update")
CGROUP = _path("GENTOO_UPDATE_CGROUP", "/sys/fs/cgroup/gentoo-update")
PORTAGE_RUN = Path("/run/portage")
PORTAGE_ETC = _path("GENTOO_UPDATE_PORTAGE_ETC", "/etc/portage")

STATE = STATE_DIR / "state.json"
PENDING = STATE_DIR / "pending.json"
LAST_SYNC = STATE_DIR / "last-sync"
PROGRESS = RUN_DIR / "progress.json"
JOB_PID = RUN_DIR / "job.pid"
CHECK_PID = RUN_DIR / "check.pid"
DAEMON_PID = RUN_DIR / "daemon.pid"
REQUESTS = RUN_DIR / "requests"  # FIFO: the tray icon's "check" and "pause"
LOCK = RUN_DIR / "lock"
DEPCLEAN = RUN_DIR / "depclean.json"
FIX = RUN_DIR / "fix.json"

UPDATE_ARGS = ["--update", "--deep", "--newuse", "@world"]
AUTO_SYNC_AGE = 24 * 3600  # background checks: at most one sync a day (rsync mirror etiquette)
MANUAL_SYNC_AGE = 3600  # the update window syncs unless the last sync is this recent
RECHECK_AGE = 12 * 3600  # background checks recompute the update list at least this often
CHECK_INTERVAL = 3600  # the service's background check
FIRST_CHECK_DELAY = 300  # after boot: give the network a few minutes
STALE_DELAY = 60  # after an update: let the window's post-update steps go first
DAEMON_POLL = 60
REQUEST_GROUP = "wheel"  # who may ask the service to check now or to pause
MERGE_WAIT = {"user": 1800, "shutdown": 300}  # how long a pause waits for a merge to finish
KEEP_LOGS = 10
GUESS_SECONDS_PER_MB = 20  # build-time guess for packages never compiled on this machine
HASH_RE = re.compile(r"^[0-9a-f]{16}$")
FIX_FILE = "gentoo-update"  # in package.use/: what fix-apply writes, and all of it
FIX_ROUNDS = 12  # emerge reports USE changes in batches; this many tries at most
# "cat/pkg-1.2 flag -flag", the package.use lines in emerge's autounmask output
USE_LINE = re.compile(r"^[<>=~]*\w[\w+.-]*/[\w+.:*-]+( -?\w[\w+@-]*)+$")
# "- cat/pkg-1.2::repo (Change USE: +flag)", an alternative that would satisfy a dependency
CHANGE_USE = re.compile(r"^- (?P<cp>\w[\w+.-]*/[\w+.-]+?)-\d[^\s:]*::\S+ \(Change USE: (?P<flags>[^)]+)\)$")

# Services whose restart would end the desktop session or that only a reboot
# really restarts; listed for the user instead of being restarted.
MANUAL_SERVICES = {
    "agetty", "consolefont", "dbus", "devfs", "display-manager", "elogind",
    "fsck", "gentoo-update", "hwclock", "keymaps", "killprocs", "localmount",
    "modules", "mount-ro", "root", "savecache", "sddm", "swap", "sysctl",
    "sysfs", "termencoding", "udev", "udev-trigger",
}
STALE_PREFIXES = ("/usr/", "/lib", "/bin/", "/sbin/", "/opt/")
STALE_IGNORE = ("/usr/share/", "/usr/lib/locale/", "/usr/lib64/gconv/", "/usr/lib/gconv/")


# --- small helpers ---------------------------------------------------------

def now():
    return time.time()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_state():
    st = read_json(STATE) or {}
    st.setdefault("version", 1)
    st.setdefault("status", "idle")
    st.setdefault("job", None)
    st.setdefault("last", None)
    return st


def save_state(st):
    write_json(STATE, st)


def fmt_duration(seconds):
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds}s"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def our_pid(path, verbs):
    """PID from a pid file, if that process is this helper running one of verbs."""
    try:
        pid = int(path.read_text().split()[0])
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError, IndexError):
        return None
    if any(b"gentoo-update-root" in a for a in argv) and any(v.encode() in argv for v in verbs):
        return pid
    return None


def runner_pid():
    return our_pid(JOB_PID, ("_run",))


def checker_pid():
    return our_pid(CHECK_PID, ("check", "plan", "sync", "fix-list"))


@contextlib.contextmanager
def pidfile(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{os.getpid()}\n")
    try:
        yield
    finally:
        with contextlib.suppress(OSError, IndexError):
            if path.read_text().split()[0] == str(os.getpid()):
                path.unlink()


class Busy(Exception):
    pass


def take_lock(wait=False, message=None):
    """The lock that keeps syncs, the update job and depclean apart."""
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        if not wait:
            os.close(fd)
            raise Busy from None
    if message:
        print(message, flush=True)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def child_env(features=None):
    env = dict(os.environ)
    path = [p for p in env.get("PATH", "").split(":") if p]
    for d in ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"):
        if d not in path:
            path.append(d)
    env["PATH"] = ":".join(path)
    if features:
        env["FEATURES"] = " ".join(x for x in (env.get("FEATURES", ""), features) if x)
    return env


# --- Portage ---------------------------------------------------------------

_portage = None


def portage():
    global _portage
    if _portage is None:
        import portage as p

        _portage = p
    return _portage


def settings():
    return portage().settings


def portdb():
    p = portage()
    return p.db[p.root]["porttree"].dbapi


def eroot():
    return Path(settings()["EROOT"])


def vdb_dir():
    return eroot() / "var" / "db" / "pkg"


def build_root():
    return Path(settings().get("PORTAGE_TMPDIR") or "/var/tmp") / "portage"


def emerge_log():
    return Path(settings().get("EMERGE_LOG_DIR") or "/var/log") / "emerge.log"


def gentoo_repo():
    with contextlib.suppress(Exception):
        return Path(settings().repositories["gentoo"].location)
    return Path("/var/db/repos/gentoo")


def catpkgsplit(cpv):
    return portage().versions.catpkgsplit(cpv)


def cpv_cp(cpv):
    split = catpkgsplit(cpv)
    return f"{split[0]}/{split[1]}" if split else None


def strip_build_id(cpv):
    """app-i18n/unicode-data-17.0.0-1 (a binary package's build id) -> ...-17.0.0"""
    m = re.match(r"^(.*)-(\d+)$", cpv)
    if m and catpkgsplit(m.group(1)):
        return m.group(1)
    return cpv


def vdb_fingerprint():
    """Changes whenever a package is merged or unmerged."""
    vdb = vdb_dir()
    names = sorted(
        f"{p.parent.name}/{p.name}" for p in vdb.glob("*/*") if not p.name.startswith("-MERGING-")
    )
    h = hashlib.sha256("\n".join(names).encode())
    with contextlib.suppress(OSError):
        h.update((eroot() / "var" / "cache" / "edb" / "counter").read_bytes())
    return h.hexdigest()[:16]


def last_sync():
    t = 0.0
    with contextlib.suppress(OSError, ValueError):
        t = float(LAST_SYNC.read_text())
    # A manual `emerge --sync` counts too: rsync keeps the snapshot's time on
    # timestamp.chk, which is within an hour or so of the sync.
    with contextlib.suppress(OSError):
        t = max(t, (gentoo_repo() / "metadata" / "timestamp.chk").stat().st_mtime)
    return t


def run_sync(out):
    rc = subprocess.call(
        ["emaint", "--auto", "sync"], stdin=subprocess.DEVNULL, stdout=out,
        stderr=subprocess.STDOUT, env=child_env(),
    )
    if rc == 0:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        LAST_SYNC.write_text(f"{now():.0f}\n")
    return rc


def preserved_libs():
    p = subprocess.run(
        ["portageq", "list_preserved_libs", str(eroot())], stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, env=child_env(),
    )
    return p.returncode == 0 and bool(p.stdout.strip())


def env_vars(builddir, names):
    """Values of `declare -x NAME="..."` lines in a build's saved environment."""
    out = {}
    with contextlib.suppress(OSError):
        with open(Path(builddir) / "temp" / "environment", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r'declare -x (\w+)="(.*)"$', line.rstrip("\n"))
                if m and m.group(1) in names:
                    out[m.group(1)] = m.group(2)
    return out


def current_use(cpv):
    s = portage().config(clone=settings())
    s.setcpv(cpv, mydb=portdb())
    return s["PORTAGE_USE"].split()


def find_ebuild(builddir, cpv):
    """The repository ebuild a build directory was made from (same content)."""
    copy = Path(builddir) / "build-info" / f"{Path(builddir).name}.ebuild"
    data = copy.read_bytes() if copy.is_file() else None
    pdb = portdb()
    for repo in pdb.getRepositories():
        path = pdb.findname(cpv, myrepo=repo)
        if path and Path(path).is_file() and (data is None or Path(path).read_bytes() == data):
            return Path(path)
    return None


def dir_size(path, timeout=15):
    with contextlib.suppress(Exception):
        p = subprocess.run(
            ["du", "-sb", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=timeout,
        )
        return int(p.stdout.split()[0])
    return None


# --- the update list -------------------------------------------------------

PRETEND_LINE = re.compile(r"^\[(?P<type>ebuild|binary)\s+(?P<flags>[^\]]*)\]\s+(?P<atom>\S+)(?P<rest>.*)$")


def parse_pretend(text):
    pkgs = []
    for line in text.splitlines():
        m = PRETEND_LINE.match(line)
        if not m:
            continue
        atom, repo, slot = m["atom"], None, None
        if "::" in atom:
            atom, repo = atom.split("::", 1)
        if ":" in atom:
            atom, slot = atom.split(":", 1)
        binary = m["type"] == "binary"
        cpv = strip_build_id(atom) if binary else atom
        split = catpkgsplit(cpv)
        if not split:
            continue
        cat, pn, ver, rev = split
        rest = m["rest"]
        old = None
        mo = re.match(r"\s*\[([^\]]+)\]", rest)
        if mo:
            old = mo.group(1).split("::")[0].split(":")[0]
        size = None
        ms = re.search(r"([\d,]+) KiB\s*$", rest)
        if ms:
            size = int(ms.group(1).replace(",", ""))
        pkgs.append({
            "cpv": cpv, "cp": f"{cat}/{pn}", "version": ver if rev == "r0" else f"{ver}-{rev}",
            "old": old, "slot": slot, "repo": repo, "binary": binary,
            "flags": m["flags"].replace(" ", ""), "size_kib": size,
        })
    return pkgs


# "media-libs/harfbuzz:0", a package in emerge's list of skipped updates
SLOT_ATOM = re.compile(r"^\w[\w+.-]*/[\w+.-]+:\S+$")


def build_flags(line):
    """Flags a build has on, from its USE="..." ABI_X86="..." part of a line."""
    on = set()
    for name, values in re.findall(r'\b([A-Z][A-Z0-9_]*)="([^"]*)"', line):
        for v in values.split():
            v = v.strip("()").rstrip("%*")
            if v and not v.startswith("-"):
                on.add(v if name == "USE" else f"{name.lower()}_{v}")
    return on


def skipped_updates(text):
    """The updates emerge leaves out and still exits 0, from two lists:
    - "One or more updates/rebuilds have been skipped due to a dependency
      conflict" (kind "conflict"): per package, the flags that the installed
      packages needing it ask for and its new build doesn't have, and those
      packages.
    - "The following update has been skipped due to unsatisfied dependencies"
      (kind "unsatisfied"): one heading per package, its reasons right below
      it; "missing" = the atoms no repository can satisfy, e.g. a dependency
      Gentoo renamed under an overlay's ebuild. emerge then usually drops the
      rest of the update too. Packages whose dependency backtracking masked
      come after a two-line "The following update(s) have been skipped due to
      unsatisfied dependencies / triggered by backtracking:" heading, as a bare
      list with no reasons ("missing" stays empty). Portage: depgraph.py,
      _show_missed_update_unsatisfied_dep()."""
    found, cur, new, kind, block = {}, None, set(), None, False
    missing = None  # the atom of the last "there are no ebuilds ... to satisfy" line
    for line in text.splitlines():
        line = re.sub(r"\x1b\[[0-9;]*m", "", line)
        if "have been skipped due to a dependency conflict" in line:
            block, kind = True, "conflict"
        elif "been skipped due to unsatisfied dependencies" in line:
            block, kind = True, "unsatisfied"
        elif block and kind == "unsatisfied" and line.startswith("!!! triggered by backtracking"):
            continue  # the backtracking heading's second line; the bare list follows
        elif kind == "unsatisfied" and (m := re.match(r'emerge: there are no ebuilds .*to satisfy "([^"]+)"', line)):
            missing = m[1]
        elif kind == "unsatisfied" and missing and (m := re.match(r'\(dependency required by "([^"]+)"', line)):
            # The package whose ebuild asks for it; the first such line names it.
            # emerge prints each package's reasons right under its heading, so
            # the current entry wins (two slots of one package each keep their
            # own); a name match elsewhere is only a fallback.
            cp = cpv_cp(strip_build_id(m[1].split("::")[0])) or m[1]
            mine = cur is not None and cur.get("kind") == "unsatisfied"
            if mine and cur["package"].split(":")[0] == cp:
                hit = [cur]
            else:
                hit = [s for s in found.values() if s.get("kind") == "unsatisfied" and s["package"].split(":")[0] == cp]
            for s in hit or ([cur] if mine else []):
                if missing not in s["missing"]:
                    s["missing"].append(missing)
            missing = None
        elif not block:
            continue
        elif SLOT_ATOM.match(line):
            cur = found.setdefault(line, {"package": line, "kind": kind, "use": [], "by": [], "missing": []})
        elif line.strip() and not line.startswith(" "):
            block = False
        elif cur and line.rstrip().endswith(" conflicts with"):
            new = build_flags(line)
        elif cur and " required by " in line:
            atom, _, parent = line.strip().partition(" required by ")
            deps = re.search(r"\[([^\]]*)\]", atom)
            for dep in deps[1].split(",") if deps else []:
                dep = re.sub(r"\([+-]\)", "", dep)
                if dep.endswith(("?", "=")):  # conditional on the parent's own flags
                    continue
                want_off = dep.startswith(("-", "!"))
                flag = dep.lstrip("-!")
                if (flag in new) == want_off and (dep if want_off else flag) not in cur["use"]:
                    cur["use"].append(dep if want_off else flag)
            m = re.match(r"\(([^,\s)]+)", parent)
            cpv = m[1].split("::")[0].split(":")[0] if m else ""
            cp = cpv_cp(strip_build_id(cpv)) or cpv
            if cp and cp not in cur["by"]:
                cur["by"].append(cp)
    return list(found.values())


def load_history():
    """{cat/pn: [seconds]} for packages compiled on this machine, from emerge.log."""
    hist, starts, kinds = {}, {}, {}
    try:
        f = open(emerge_log(), encoding="utf-8", errors="replace")
    except OSError:
        return hist
    with f:
        for line in f:
            ts, sep, msg = line.partition(":")
            if not sep or not ts.isdigit():
                continue
            msg = msg.strip()
            if msg.startswith(">>> emerge ("):
                m = re.match(r">>> emerge \(\d+ of \d+\) (\S+) to ", msg)
                if m:
                    starts[m.group(1)] = int(ts)
                    kinds.pop(m.group(1), None)
            elif msg.startswith("=== ("):
                m = re.match(r"=== \(\d+ of \d+\) (Compiling/Merging|Merging Binary) \(([^:)]+)", msg)
                if m:
                    kinds[m.group(2)] = "source" if m.group(1) == "Compiling/Merging" else "binary"
            elif msg.startswith("::: completed emerge ("):
                m = re.match(r"::: completed emerge \(\d+ of \d+\) (\S+) to ", msg)
                if m:
                    cpv = m.group(1)
                    start = starts.pop(cpv, None)
                    if start is not None and kinds.pop(cpv, None) == "source":
                        cp = cpv_cp(cpv)
                        if cp:
                            hist.setdefault(cp, []).append(int(ts) - start)
    return hist


def history_estimate(cp, hist):
    runs = hist.get(cp)
    if not runs:
        return None
    recent = sorted(runs[-3:])
    return recent[len(recent) // 2]


def manifest_sizes(pkgdir):
    sizes = {}
    with contextlib.suppress(OSError):
        for line in (Path(pkgdir) / "Manifest").read_text(errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "DIST" and parts[2].isdigit():
                sizes[parts[1]] = int(parts[2])
    return sizes


def size_estimate(cpv):
    """A rough build time for a package never compiled here, from its source size."""
    with contextlib.suppress(Exception):
        ebuild = portdb().findname(cpv)
        files = portdb().getFetchMap(cpv)
        sizes = manifest_sizes(Path(ebuild).parent)
        mb = sum(sizes.get(f, 0) for f in files) / 1e6
        return max(60, int(mb * GUESS_SECONDS_PER_MB))
    return None


def config_fingerprint():
    """What /etc/portage holds (make.conf, package.use, ...): a change there changes what emerge can do."""
    h = hashlib.sha256(os.path.realpath(PORTAGE_ETC / "make.profile").encode())
    for root, dirs, files in os.walk(PORTAGE_ETC):
        dirs[:] = sorted(d for d in dirs if d != "gnupg")
        for name in sorted(files):
            with contextlib.suppress(OSError):
                st = os.stat(os.path.join(root, name))
                h.update(f"{root}/{name}\0{st.st_mtime_ns}\0{st.st_size}\n".encode())
    return h.hexdigest()[:16]


def compute_pending():
    config = config_fingerprint()  # before emerge looks, so an edit during the run shows up as a change
    p = subprocess.run(
        ["emerge", "--pretend", "--verbose", "--color=n", "--nospinner", "--ask=n", *UPDATE_ARGS],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", env=child_env(),
    )
    ok = p.returncode == 0
    pkgs = parse_pretend(p.stdout) if ok else []
    hist = load_history() if any(not x["binary"] for x in pkgs) else {}
    for pk in pkgs:
        pk["estimate"], pk["estimate_source"] = None, None
        if pk["binary"]:
            continue
        est = history_estimate(pk["cp"], hist)
        if est is not None:
            pk["estimate"], pk["estimate_source"] = est, "history"
        else:
            est = size_estimate(pk["cpv"])
            if est is not None:
                pk["estimate"], pk["estimate_source"] = est, "guess"
    res = {
        "version": 1,
        "checked": now(),
        "ok": ok,
        "error": None if ok else "\n".join(p.stdout.splitlines()[-80:]),
        "packages": pkgs,
        "skipped": skipped_updates(p.stdout) if ok else [],
        "binary": sum(1 for x in pkgs if x["binary"]),
        "source": sum(1 for x in pkgs if not x["binary"]),
        "compile_seconds": sum(x["estimate"] or 0 for x in pkgs),
        "download_kib": sum(x["size_kib"] or 0 for x in pkgs),
        "synced": last_sync(),
        "vdb": vdb_fingerprint(),
        "config": config,
    }
    write_json(PENDING, res)
    return res


def mark_pending_stale():
    pend = read_json(PENDING)
    if pend:
        pend["stale"] = True
        write_json(PENDING, pend)


# --- saved builds ----------------------------------------------------------

def collect_saved(job, since, running=None):
    """Build directories this job can resume: interrupted at or after the
    compile phase (configure had finished), written to by this run, and not a
    package that failed. `running` maps cpv -> seconds built so far, for the
    builds that were running when the job stopped."""
    running = running or {}
    failed = set(job.get("failed", []))
    saved = {}
    for sb in job.get("saved", []):
        d = Path(sb["builddir"])
        if (d / ".configured").exists():
            sb["phase"] = "install" if (d / ".compiled").exists() else "compile"
            saved[sb["cpv"]] = sb
    fingerprint = None
    for log in build_root().glob("*/*/temp/build.log"):
        d = log.parent.parent
        cpv = f"{d.parent.name}/{d.name}"
        if cpv in saved or cpv in failed or not (d / ".configured").exists():
            continue
        try:
            if log.stat().st_mtime < since - 60:
                continue
        except OSError:
            continue
        ebuild = find_ebuild(d, cpv)
        if ebuild is None:
            continue
        if fingerprint is None:
            fingerprint = vdb_fingerprint()
        env = env_vars(d, ("USE", "SLOT"))
        saved[cpv] = {
            "cpv": cpv,
            "builddir": str(d),
            "ebuild": str(ebuild),
            "use": env["USE"].split() if "USE" in env else None,
            "slot": env.get("SLOT", "").split("/")[0] or None,
            "phase": "install" if (d / ".compiled").exists() else "compile",
            "spent": running.get(cpv, 0),
            "saved_at": now(),
            "vdb": fingerprint,
        }
    for sb in saved.values():
        sb["size"] = dir_size(sb["builddir"])
    return list(saved.values())


def why_not_resumable(sb, fingerprint):
    d = Path(sb["builddir"])
    if not (d / ".configured").exists():
        return "its build directory is gone"
    eb = Path(sb["ebuild"])
    if not eb.is_file():
        return "its ebuild is no longer in the repository"
    copy = d / "build-info" / f"{d.name}.ebuild"
    if copy.is_file() and copy.read_bytes() != eb.read_bytes():
        return "its ebuild changed"
    if sb.get("vdb") and sb["vdb"] != fingerprint:
        return "packages were installed or removed while the update was paused"
    try:
        cp = cpv_cp(sb["cpv"])
        atom = f"{cp}:{sb['slot']}" if sb.get("slot") else cp
        best = portdb().xmatch("bestmatch-visible", atom)
        if best and best != sb["cpv"]:
            return f"{best} replaces it"
        if sb.get("use") is not None and set(current_use(sb["cpv"])) != set(sb["use"]):
            return "its USE flags changed"
    except Exception as e:  # don't throw saved work away over a lookup error
        print(f"(could not check {sb['cpv']} against the tree: {e})", file=sys.stderr)
    return None


# --- the update job --------------------------------------------------------

def failures_in(text):
    """cpvs from emerge --keep-going's list of failed packages (Scheduler.py)."""
    out = []
    block = False
    for line in text.splitlines():
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line)
        if re.search(r"The following (package has|\d+ packages have) failed to build", plain):
            block = True
            continue
        if block:
            m = re.match(r"\s*\*\s+\(([^:,\s]+)", plain)
            if m:
                out.append(strip_build_id(m.group(1)))
            elif plain.strip() and not plain.strip().startswith("*"):
                block = False
    return out


class Runner:
    """The detached process that runs one update job (`_run`)."""

    POLL = 2.0

    def __init__(self):
        self.st = load_state()
        self.job = self.st.get("job")
        self.pause_reason = None
        self.pausing_since = None
        self.stage = "starting"
        self.message = ""
        self.current = []
        self.last_tasks = {}
        self.log_fd = None
        self.cgroup_build = None
        self.elog_pos = 0
        self.stale_merging = set()
        self.run_started = now()
        self.active = None
        self.queued = 0

    # -- output

    def say(self, text, color="34"):
        line = f"\n\x1b[1;{color}m==>\x1b[0m\x1b[1m {text}\x1b[0m\n"
        with contextlib.suppress(OSError):
            os.write(self.log_fd, line.encode())

    def write_progress(self, message=None):
        if message is not None:
            self.message = message
        done = len(self.job.get("done_cpvs", []))
        remaining = 1 if self.current else 0
        status = "running"
        if self.pause_reason:
            status = "pausing"
        elif self.stage == "waiting":
            status = "waiting"
        write_json(PROGRESS, {
            "pid": os.getpid(),
            "status": status,
            "stage": self.stage,
            "job": self.job["id"],
            "log": self.job["log"],
            "started": self.job["started"],
            "done": done,
            "total": max(self.job.get("planned", 0), done + remaining + self.queued),
            "failed": len(self.job.get("failed", [])),
            "tasks": self.current,
            "eta": self.eta(),
            "message": self.message,
            "updated": now(),
        })

    def estimate(self, cpv):
        for p in self.job.get("plan") or []:
            if p["cpv"] == cpv:
                return p.get("estimate")
        if not hasattr(self, "_hist"):
            self._hist = load_history()
        return history_estimate(cpv_cp(cpv) or "", self._hist)

    def eta(self):
        plan = self.job.get("plan") or []
        if not plan:
            return None
        done = set(self.job.get("done_cpvs", []))
        elapsed = {t["cpv"]: t.get("elapsed") or 0 for t in self.current}
        total = 0
        for p in plan:
            if p["cpv"] in done:
                continue
            if p.get("binary"):
                total += 20
            else:
                total += max(0, (p.get("estimate") or 0) - elapsed.get(p["cpv"], 0))
        return total

    # -- signals and processes

    def on_signal(self, signum, _frame):
        reason = "shutdown" if signum == signal.SIGTERM else "user"
        if self.pause_reason is None or reason == "shutdown":
            self.pause_reason = reason

    def setup_processes(self):
        # Our own cgroup takes the job out of the login session it was started
        # from and keeps track of every build process, wherever it re-parents.
        try:
            CGROUP.mkdir(exist_ok=True)
            build = CGROUP / "build"
            build.mkdir(exist_ok=True)
            (CGROUP / "cgroup.procs").write_text(str(os.getpid()))
            self.cgroup_build = build
        except OSError:
            self.cgroup_build = None
        # Without cgroups, orphaned build processes (a build whose `ebuild`
        # parent was interrupted keeps running) come back to us, not init.
        with contextlib.suppress(Exception):
            ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER

    def spawn(self, args, features=None):
        build = self.cgroup_build

        def join_cgroup():
            if build:
                with contextlib.suppress(OSError):
                    (build / "cgroup.procs").write_text(str(os.getpid()))

        self.active = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=self.log_fd, stderr=self.log_fd,
            env=child_env(features), cwd="/", start_new_session=True, preexec_fn=join_cgroup,
        )
        return self.active

    def tree_pids(self):
        pids = set()
        if self.cgroup_build:
            with contextlib.suppress(OSError, ValueError):
                pids |= {int(x) for x in (self.cgroup_build / "cgroup.procs").read_text().split()}
        children = {}
        for stat in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError, ValueError, IndexError):
                ppid = int(stat.read_text().rsplit(")", 1)[1].split()[1])
                children.setdefault(ppid, []).append(int(stat.parent.name))
        stack = [os.getpid()]
        while stack:
            for c in children.get(stack.pop(), []):
                if c not in pids:
                    pids.add(c)
                    stack.append(c)
        pids.discard(os.getpid())
        return {p for p in pids if pid_alive(p)}

    def signal_tree(self, sig):
        groups = set()
        for pid in self.tree_pids():
            with contextlib.suppress(OSError):
                groups.add(os.getpgid(pid))
        groups.discard(os.getpgid(0))
        for g in groups:
            with contextlib.suppress(OSError):
                os.killpg(g, sig)
        return bool(groups)

    def reap_zombies(self):
        active = self.active.pid if self.active and self.active.returncode is None else None
        me = str(os.getpid())
        for stat in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError, ValueError, IndexError, ChildProcessError):
                fields = stat.read_text().rsplit(")", 1)[1].split()
                pid = int(stat.parent.name)
                if fields[1] == me and fields[0] == "Z" and pid != active:
                    os.waitpid(pid, os.WNOHANG)

    def wait_quiet(self, p, timeout):
        """Wait for p and every other build process to exit."""
        deadline = now() + timeout
        while now() < deadline:
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=0.5)
            self.reap_zombies()
            if p.returncode is not None and not self.tree_pids():
                return True
        return False

    def stop_everything(self, p):
        """Interrupt the build like Ctrl+C would; escalate if it doesn't stop."""
        for sig, grace in ((signal.SIGINT, 90), (signal.SIGTERM, 30), (signal.SIGKILL, 10)):
            self.signal_tree(sig)
            if self.cgroup_build and sig == signal.SIGKILL:
                with contextlib.suppress(OSError):
                    (self.cgroup_build / "cgroup.kill").write_text("1")
            if self.wait_quiet(p, grace):
                return
            self.say(f"Build processes still running {grace}s after {sig.name}", "33")

    def reap_stragglers(self, p):
        """After the main child exited: anything it left running is a build
        that lost its parent (e.g. an interrupted `ebuild`); stop it."""
        self.reap_zombies()
        if self.tree_pids():
            self.stop_everything(p)

    # -- emerge's live status

    def read_snapshot(self, pid):
        return read_json(PORTAGE_RUN / f"emerge-{pid}.json")

    def fresh_snapshot(self, pid):
        """Ask emerge itself (built at connect time), falling back to its status file."""
        with contextlib.suppress(OSError, ValueError):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(3)
                s.connect(str(PORTAGE_RUN / f"emerge-{pid}.sock"))
                buf = b""
                while b"\n" not in buf:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            return json.loads(buf.split(b"\n", 1)[0])
        return self.read_snapshot(pid)

    def merging(self, emerge_pid):
        """Is a package being merged into (or unmerged from) the live system?"""
        if set(vdb_dir().glob("*/-MERGING-*")) - self.stale_merging:
            return True
        if emerge_pid:
            snap = self.fresh_snapshot(emerge_pid)
            if snap and any(t.get("kind") == "merge" for t in snap.get("tasks", [])):
                return True
        return False

    def read_emerge_log(self):
        """Packages emerge completed since the last look."""
        try:
            with open(emerge_log(), "rb") as f:
                size = os.fstat(f.fileno()).st_size
                if size < self.elog_pos:
                    self.elog_pos = 0
                f.seek(self.elog_pos)
                data = f.read()
        except OSError:
            return
        end = data.rfind(b"\n") + 1
        self.elog_pos += end
        done = self.job.setdefault("done_cpvs", [])
        for line in data[:end].decode("utf-8", "replace").splitlines():
            m = re.search(r"::: completed emerge \(\d+ of \d+\) (\S+) to ", line)
            if m:
                cpv = strip_build_id(m.group(1))
                if cpv not in done:
                    done.append(cpv)

    def update_current(self, snap, saved, started):
        if saved is not None:
            elapsed = saved.get("spent", 0) + now() - started
            self.current = [{
                "cpv": saved["cpv"], "phase": saved.get("phase", "compile"), "binary": False,
                "elapsed": elapsed, "estimate": self.estimate(saved["cpv"]), "resumed": True,
            }]
            self.queued = 0
            return
        if not snap:
            return
        tasks = []
        for t in snap.get("tasks", []):
            elapsed = t.get("build_elapsed") or t.get("elapsed") or 0
            tasks.append({
                "cpv": strip_build_id(t.get("cpv", "?")),
                "phase": t.get("phase") or t.get("kind"),
                "kind": t.get("kind"),
                "binary": bool(t.get("binary")),
                "elapsed": elapsed,
                "estimate": None if t.get("binary") else self.estimate(t.get("cpv", "")),
            })
            if t.get("kind") == "build" and not t.get("binary"):
                self.last_tasks[strip_build_id(t.get("cpv", ""))] = elapsed
        self.current = tasks
        jobs = snap.get("jobs", {})
        self.queued = max(0, (jobs.get("total") or 0) - (jobs.get("completed") or 0) - len(tasks))

    def supervise(self, p, emerge=False, saved=None):
        """Watch a child until it exits or a pause stops it. Returns its exit
        status, or "paused"."""
        started = now()
        self.last_tasks = {}
        while True:
            rc = None
            with contextlib.suppress(subprocess.TimeoutExpired):
                rc = p.wait(timeout=self.POLL)
            self.read_emerge_log()
            self.update_current(self.read_snapshot(p.pid) if emerge else None, saved, started)
            if rc is not None:
                break
            if self.pause_reason:
                if self.pausing_since is None:
                    self.pausing_since = now()
                    self.say("Pausing: letting any merge in progress finish, then stopping the build", "33")
                limit = MERGE_WAIT.get(self.pause_reason, 300)
                if now() - self.pausing_since < limit and self.merging(p.pid if emerge else None):
                    self.write_progress("Pausing: waiting for the current merge to finish")
                    continue
                self.write_progress("Pausing: stopping the build")
                if saved is not None:
                    saved["spent"] = saved.get("spent", 0) + now() - started
                self.stop_everything(p)
                self.read_emerge_log()
                return "paused"
            self.write_progress()
        self.reap_stragglers(p)
        return rc

    # -- steps

    def resume_saved(self):
        fingerprint = vdb_fingerprint()
        for sb in list(self.job.get("saved", [])):
            if self.pause_reason:
                return True
            why = why_not_resumable(sb, fingerprint)
            if why:
                self.say(f"Not resuming {sb['cpv']}: {why}. It will be built from the start.", "33")
                self.drop_saved(sb, remove=True)
                continue
            self.stage = "resume"
            # GNU make's jobserver fifo from the interrupted run; PIDs repeat
            # inside Portage's PID namespace, so the name would collide.
            for fifo in (Path(sb["builddir"]) / "temp").glob("GMfifo*"):
                with contextlib.suppress(OSError):
                    fifo.unlink()
            spent = f" ({fmt_duration(sb['spent'])} done before the pause)" if sb.get("spent", 0) >= 1 else ""
            self.say(f"Resuming {sb['cpv']}: carrying on with its {sb.get('phase', 'compile')}{spent}")
            p = self.spawn(["ebuild", "--color=y", sb["ebuild"], "merge"])
            rc = self.supervise(p, saved=sb)
            if rc == "paused":
                save_state(self.st)
                return True
            if rc == 0:
                done = self.job.setdefault("done_cpvs", [])
                if sb["cpv"] not in done:
                    done.append(sb["cpv"])
                self.drop_saved(sb, remove=True)
            else:
                self.say(f"Resuming {sb['cpv']} failed; emerge will build it from the start.", "33")
                self.drop_saved(sb, remove=True)
            save_state(self.st)
        return False

    def drop_saved(self, sb, remove):
        self.job["saved"] = [x for x in self.job.get("saved", []) if x["cpv"] != sb["cpv"]]
        if remove:
            shutil.rmtree(sb["builddir"], ignore_errors=True)

    def repair_merges(self):
        if not self.stale_merging:
            return
        self.stage = "repair"
        self.say("Repairing merges a crash or power loss interrupted (emaint --fix merges)", "33")
        self.supervise(self.spawn(["emaint", "--fix", "merges"]))
        self.stale_merging = set(vdb_dir().glob("*/-MERGING-*"))

    def run_emerge(self, step):
        args = ["emerge", "--ask=n", "--color=y", "--nospinner", "--quiet-build=y", "--keep-going"]
        if step == "world":
            args += UPDATE_ARGS
            self.say("Updating packages (emerge --update --deep --newuse @world)")
        else:
            args += ["@preserved-rebuild"]
            self.say("Rebuilding packages that use replaced libraries (emerge @preserved-rebuild)")
        self.stage = step
        start = os.lseek(self.log_fd, 0, os.SEEK_END)
        rc = self.supervise(self.spawn(args, features="observability"), emerge=True)
        if rc == "paused":
            return rc
        with contextlib.suppress(OSError):
            with open(self.job["log"], "rb") as f:
                f.seek(start)
                text = f.read().decode("utf-8", "replace")
            for cpv in failures_in(text):
                if cpv not in self.job["failed"]:
                    self.job["failed"].append(cpv)
        if rc != 0 and not self.job["failed"]:
            self.job.setdefault("errors", []).append(
                f"emerge {'@world' if step == 'world' else '@preserved-rebuild'} stopped with status {rc}")
        return rc

    # -- start and finish

    def wait_for_lock(self):
        self.stage = "waiting"
        while True:
            try:
                return take_lock()
            except Busy:
                if self.pause_reason:
                    return None
                self.write_progress("Waiting for the update check to finish")
                time.sleep(1)

    def run(self):
        if not self.job:
            print("gentoo-update: no job to run", file=sys.stderr)
            return 1
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        JOB_PID.write_text(f"{os.getpid()}\n")
        self.log_fd = os.open(self.job["log"], os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o644)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGUSR1):
            signal.signal(sig, self.on_signal)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        self.setup_processes()
        lock = None
        try:
            lock = self.wait_for_lock()
            self.run_started = now()
            self.job["run_started"] = self.run_started
            self.job["runs"] = self.job.get("runs", 0) + 1
            self.job.setdefault("failed", [])
            self.job.setdefault("done_cpvs", [])
            self.st["status"] = "running"
            save_state(self.st)
            with contextlib.suppress(OSError):
                self.elog_pos = emerge_log().stat().st_size
            self.stale_merging = set(vdb_dir().glob("*/-MERGING-*"))
            paused = lock is None
            if not paused and self.job.get("saved"):
                paused = self.resume_saved()
            if not paused and not self.pause_reason:
                self.repair_merges()
            while not paused and self.job["steps"]:
                if self.pause_reason:
                    paused = True
                    break
                if self.run_emerge(self.job["steps"][0]) == "paused":
                    paused = True
                    break
                step = self.job["steps"].pop(0)
                if step == "world" and "preserved-rebuild" not in self.job["steps"] and preserved_libs():
                    self.job["steps"].append("preserved-rebuild")
                save_state(self.st)
            if paused:
                self.finish_paused()
            else:
                self.finish_done()
            return 0
        except Exception:
            self.say("gentoo-update hit an internal error; the update is paused:", "31")
            with contextlib.suppress(OSError):
                os.write(self.log_fd, traceback.format_exc().encode())
            if self.active and self.active.returncode is None:
                self.stop_everything(self.active)
            self.pause_reason = self.pause_reason or "error"
            with contextlib.suppress(Exception):
                self.finish_paused()
            return 1
        finally:
            for f in (PROGRESS, JOB_PID):
                with contextlib.suppress(OSError):
                    f.unlink()
            if lock is not None:
                os.close(lock)

    def finish_paused(self):
        self.job["saved"] = collect_saved(self.job, self.run_started, self.last_tasks)
        self.job["paused_at"] = now()
        self.job["pause_reason"] = self.pause_reason or "user"
        self.st["status"] = "paused"
        save_state(self.st)
        done = len(self.job.get("done_cpvs", []))
        msg = f"Update paused after {done} package{'s' if done != 1 else ''}."
        for sb in self.job["saved"]:
            spent = f" ({fmt_duration(sb['spent'])} done)" if sb.get("spent", 0) >= 1 else ""
            msg += f" {sb['cpv']} keeps its {sb['phase']} progress{spent}."
        self.say(msg + " Resume it from the tray icon or by running gentoo-update; it survives a reboot.", "33")

    def finish_done(self):
        job = self.job
        # A package that failed in an earlier run and built in a later one is fine.
        done = set(job.get("done_cpvs", []))
        job["failed"] = [cpv for cpv in job.get("failed", []) if cpv not in done]
        result = "failed" if job.get("failed") or job.get("errors") else "ok"
        self.st["last"] = {
            "id": job["id"],
            "kind": job.get("kind", "world"),
            "started": job["started"],
            "finished": now(),
            "result": result,
            "merged": len(job.get("done_cpvs", [])),
            "failed": job.get("failed", []),
            "errors": job.get("errors", []),
            "log": job["log"],
        }
        self.st["status"] = "idle"
        self.st["job"] = None
        save_state(self.st)
        mark_pending_stale()
        prune_logs()
        merged = len(job.get("done_cpvs", []))
        if result == "ok":
            self.say(f"Update finished: {merged} package{'s' if merged != 1 else ''} merged.", "32")
        else:
            what = ", ".join(job.get("failed", [])) or "; ".join(job.get("errors", []))
            self.say(f"Update finished with problems ({what}). {merged} package(s) merged.", "31")


def prune_logs():
    logs = sorted(LOG_DIR.glob("2*.log"))
    for old in logs[:-KEEP_LOGS]:
        with contextlib.suppress(OSError):
            old.unlink()


def runner_env():
    """The runner and the service's checks are system jobs, not part of the
    sudo call or service that started them: no SUDO_* variables (cmd_run
    refuses to run under sudo), and the paths this process uses, which _path()
    may have taken from the defaults under sudo."""
    env = {k: v for k, v in child_env().items() if not k.startswith("SUDO_")}
    env.update({
        "GENTOO_UPDATE_STATE_DIR": str(STATE_DIR), "GENTOO_UPDATE_RUN_DIR": str(RUN_DIR),
        "GENTOO_UPDATE_LOG_DIR": str(LOG_DIR), "GENTOO_UPDATE_CGROUP": str(CGROUP),
    })
    return env


def spawn_runner():
    """Start the detached job runner and wait until it is up. False if it
    exited or hung first; it writes why to the job's log."""
    log = load_state()["job"]["log"]
    with open(log, "ab") as out:
        p = subprocess.Popen(
            [sys.executable, "-I", os.path.realpath(__file__), "_run"], stdin=subprocess.DEVNULL,
            stdout=out, stderr=out, start_new_session=True, close_fds=True, cwd="/", env=runner_env(),
        )
    deadline = now() + 60
    while now() < deadline:
        if runner_pid():
            return True
        if p.poll() is not None:
            return p.returncode == 0  # 0: it already finished the job
        time.sleep(0.1)
    p.kill()
    p.wait()
    return False


def runner_failed(log):
    """The runner didn't get going: leave the job paused, to resume or discard."""
    st = load_state()
    if st["status"] == "running" and st.get("job") and not runner_pid():
        st["status"] = "paused"
        st["job"]["pause_reason"] = "error"
        st["job"]["paused_at"] = now()
        save_state(st)
    print(f"The update did not start; see {log}")
    return 1


def snapshot_root(job_id, log):
    """A snapper snapshot of / to roll back to, as Omarchy's updater takes."""
    if str(eroot()) != "/" or not shutil.which("snapper") or not Path("/etc/snapper/configs/root").exists():
        return
    try:
        p = subprocess.run(
            ["snapper", "--config", "root", "create", "--cleanup-algorithm", "number", "--print-number",
             "--description", f"before gentoo-update {job_id}"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, env=child_env(),
        )
        text = f"Snapshot of / to roll back to: snapper #{p.stdout.strip()}" if p.returncode == 0 \
            else f"No snapshot of / (snapper: {(p.stderr or p.stdout).strip()})"
    except (OSError, subprocess.TimeoutExpired) as e:
        text = f"No snapshot of / (snapper: {e})"
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\x1b[1;34m==>\x1b[0m\x1b[1m {text}\x1b[0m\n")


def log_header(path, text):
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"\x1b[1;35m==>\x1b[0m\x1b[1m {text} ({time.strftime('%Y-%m-%d %H:%M')})\x1b[0m\n")


# --- verbs -----------------------------------------------------------------

def cmd_check(args):
    """Background check (the service's): sync if due, then refresh the update list."""
    if runner_pid():
        return 0
    try:
        lock = take_lock()
    except Busy:
        return 0
    try:
        with pidfile(CHECK_PID):
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            check_log = LOG_DIR / "check.log"
            with contextlib.suppress(OSError):
                if check_log.stat().st_size > 1_000_000:
                    check_log.replace(check_log.with_name("check.log.1"))
            st = load_state()
            synced, sync_failed = False, False
            age = AUTO_SYNC_AGE if args.auto else MANUAL_SYNC_AGE
            with open(check_log, "a", encoding="utf-8") as out:
                out.write(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} check{' --auto' if args.auto else ''}\n")
                out.flush()
                # A paused update keeps the tree it was planned against, so its
                # saved build stays valid.
                if st["status"] != "paused" and now() - last_sync() >= age:
                    rc = run_sync(out)
                    synced, sync_failed = rc == 0, rc != 0
            old = read_json(PENDING)
            if (args.auto and not synced and old and not old.get("stale")
                    and old.get("synced") == last_sync() and old.get("vdb") == vdb_fingerprint()
                    and old.get("config") == config_fingerprint()
                    and now() - old.get("checked", 0) < RECHECK_AGE):
                return 0
            res = compute_pending()
            if sync_failed:
                res["sync_failed"] = True
                write_json(PENDING, res)
    finally:
        os.close(lock)
    return 0


def cmd_sync(args):
    if runner_pid():
        print("An update is running; not syncing under it.")
        return 1
    st = load_state()
    if st["status"] == "paused" and not args.force:
        print("A paused update is waiting; not syncing so it can carry on as planned.")
        return 0
    age = now() - last_sync()
    if age < MANUAL_SYNC_AGE and not args.force:
        print(f"Repositories were synced {fmt_duration(age)} ago; skipping (gentoo-update --sync forces it).")
        return 0
    lock = take_lock(wait=True, message="Waiting for a background check to finish...")
    try:
        with pidfile(CHECK_PID):
            return run_sync(None)
    finally:
        os.close(lock)


def cmd_plan(_args):
    lock = take_lock(wait=True, message="Waiting for a background check to finish...")
    try:
        with pidfile(CHECK_PID):
            res = compute_pending()
    finally:
        os.close(lock)
    return 0 if res["ok"] else 1


def cmd_start(args):
    if runner_pid():
        print("An update is already running.")
        return 0
    st = load_state()
    if st["status"] == "running":
        cmd_boot(None)  # a stale "running" job left by a crash
        st = load_state()
    if st["status"] == "paused":
        print("A paused update is waiting: resume it or discard it first.")
        return 2
    plan = []
    pend = read_json(PENDING) or {}
    if args.kind == "world" and pend.get("ok") and not pend.get("stale"):
        plan = [{k: p.get(k) for k in ("cpv", "cp", "binary", "estimate")} for p in pend.get("packages", [])]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(LOG_DIR, 0o755)
    st["job"] = {
        "id": stamp,
        "kind": args.kind,
        "started": now(),
        "steps": [args.kind],
        "log": str(LOG_DIR / f"{stamp}-{args.kind}.log"),
        "plan": plan,
        "planned": len(plan),
        "done_cpvs": [],
        "failed": [],
        "saved": [],
        "runs": 0,
    }
    st["status"] = "running"
    save_state(st)
    log_header(st["job"]["log"], f"gentoo-update {VERSION}: {'@world update' if args.kind == 'world' else '@preserved-rebuild'}")
    if args.kind == "world":
        snapshot_root(stamp, st["job"]["log"])
    if not spawn_runner():
        return runner_failed(st["job"]["log"])
    print(f"Update started (log: {st['job']['log']})")
    return 0


def cmd_resume(_args):
    if runner_pid():
        print("The update is already running.")
        return 0
    st = load_state()
    if st["status"] == "running":
        cmd_boot(None)
        st = load_state()
    if st["status"] != "paused" or not st.get("job"):
        print("There is no paused update.")
        return 1
    job = st["job"]
    job["pause_reason"] = None
    st["status"] = "running"
    save_state(st)
    log_header(job["log"], "Resuming the update")
    if not spawn_runner():
        return runner_failed(job["log"])
    print("Update resumed.")
    return 0


def cmd_pause(_args):
    pid = runner_pid()
    if not pid:
        print("No update is running.")
        return 1
    os.kill(pid, signal.SIGUSR1)
    print("Pausing the update (a merge in progress finishes first).")
    return 0


def cmd_discard(_args):
    if runner_pid():
        print("Pause the update before discarding it.")
        return 1
    st = load_state()
    job = st.get("job")
    if st["status"] not in ("paused", "running") or not job:
        print("There is no paused update.")
        return 1
    for sb in job.get("saved", []):
        shutil.rmtree(sb["builddir"], ignore_errors=True)
    st["last"] = {
        "id": job["id"], "kind": job.get("kind", "world"), "started": job["started"],
        "finished": now(), "result": "discarded", "merged": len(job.get("done_cpvs", [])),
        "failed": job.get("failed", []), "errors": [], "log": job["log"],
    }
    st["status"] = "idle"
    st["job"] = None
    save_state(st)
    mark_pending_stale()
    print("Discarded the paused update.")
    return 0


def cmd_boot(_args):
    """OpenRC start: a job still marked running was cut off (power loss, crash)."""
    st = load_state()
    if st["status"] == "running" and st.get("job") and not runner_pid():
        job = st["job"]
        job["saved"] = collect_saved(job, job.get("run_started", job["started"]))
        job["pause_reason"] = "interrupted"
        job["paused_at"] = now()
        st["status"] = "paused"
        save_state(st)
        print("An update was cut off (power loss or crash); it is paused and can be resumed.")
    return 0


def cmd_shutdown(_args):
    """OpenRC stop: pause a running update so it can carry on after boot."""
    pid = runner_pid()
    if pid:
        print("Pausing the system update so it can carry on after boot...", flush=True)
        os.kill(pid, signal.SIGTERM)
        deadline = now() + MERGE_WAIT["shutdown"] + 150
        while pid_alive(pid) and now() < deadline:
            time.sleep(0.5)
        if pid_alive(pid):
            print("The update did not stop in time; stopping it hard.", flush=True)
            with contextlib.suppress(OSError):
                (CGROUP / "build" / "cgroup.kill").write_text("1")
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
    cpid = checker_pid()
    if cpid:
        with contextlib.suppress(OSError):
            os.kill(cpid, signal.SIGTERM)
    return 0


def open_requests():
    """The FIFO the tray icon writes its requests to: root:wheel 0620, so
    wheel can write to it and only root can read it."""
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileNotFoundError):
        REQUESTS.unlink()
    os.mkfifo(REQUESTS, 0o600)
    try:
        os.chown(REQUESTS, -1, grp.getgrnam(REQUEST_GROUP).gr_gid)
        os.chmod(REQUESTS, 0o620)
    except (KeyError, OSError) as e:
        print(f"gentoo-update daemon: only root can send requests ({REQUEST_GROUP}: {e})",
              file=sys.stderr, flush=True)
    # Open for writing too, so it never reads as closed between writers.
    return os.open(REQUESTS, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)


def start_check(auto):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / "check.log", "ab") as out:
        return subprocess.Popen(
            [sys.executable, "-I", os.path.realpath(__file__), "check", *(["--auto"] if auto else [])],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, cwd="/", env=runner_env(), close_fds=True,
        )


def serve(fd):
    """Check hourly, and a minute after an update (it marks the update list
    stale) or after a change in /etc/portage, but not while an update runs or
    is paused: a paused update keeps the tree it was planned against. "check"
    starts one now unless one is running; "pause" pauses a running update."""
    checker = None
    next_check = now() + FIRST_CHECK_DELAY
    stale_at = None
    carry = b""
    while True:
        words = []
        if select.select([fd], [], [], DAEMON_POLL)[0]:
            with contextlib.suppress(BlockingIOError):
                *lines, carry = (carry + os.read(fd, 4096)).split(b"\n")
                carry = carry[-16:]  # a word's worth of an unfinished line, at most
                words = [w.strip() for w in lines]
        try:
            if b"pause" in words:
                pid = runner_pid()
                if pid:
                    os.kill(pid, signal.SIGUSR1)
            if checker is not None:
                if checker.poll() is None:
                    continue
                checker = None
                next_check = now() + CHECK_INTERVAL
            if b"check" in words:
                checker = start_check(auto=False)
                continue
            if runner_pid() or load_state()["status"] != "idle":
                stale_at = None
                continue
            pend = read_json(PENDING) or {}
            config = config_fingerprint()
            if pend.get("stale") or pend.get("config", config) != config:
                stale_at = stale_at or now() + STALE_DELAY
            else:
                stale_at = None
            if now() >= next_check or (stale_at and now() >= stale_at):
                stale_at = None
                checker = start_check(auto=True)
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()
            time.sleep(DAEMON_POLL)


def cmd_daemon(_args):
    """The OpenRC service's process, kept running by supervise-daemon."""
    if "SUDO_USER" in os.environ:
        print("daemon is for the OpenRC service: rc-service gentoo-update start", file=sys.stderr)
        return 2
    if our_pid(DAEMON_PID, ("daemon",)):
        print("gentoo-update daemon: already running", file=sys.stderr)
        return 1
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: sys.exit(0))
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    with pidfile(DAEMON_PID):
        fd = open_requests()
        try:
            serve(fd)
        finally:
            os.close(fd)
            with contextlib.suppress(OSError):
                REQUESTS.unlink()
    return 0


def stale_processes():
    """Processes that still map files an update replaced."""
    out = []
    for proc in Path("/proc").glob("[0-9]*"):
        pid = int(proc.name)
        if pid == os.getpid():
            continue
        stale = False
        with contextlib.suppress(OSError):
            if os.readlink(proc / "exe").endswith(" (deleted)"):
                stale = True
        if not stale:
            with contextlib.suppress(OSError):
                for line in (proc / "maps").read_text(errors="replace").splitlines():
                    if line.endswith(" (deleted)"):
                        path = line.split(None, 5)[-1][: -len(" (deleted)")]
                        if path.startswith(STALE_PREFIXES) and not path.startswith(STALE_IGNORE):
                            stale = True
                            break
        if not stale:
            continue
        with contextlib.suppress(OSError):
            cgroup = (proc / "cgroup").read_text().strip().splitlines()[-1].split("::", 1)[-1]
            comm = (proc / "comm").read_text().strip()
            uid = proc.stat().st_uid
            out.append({"pid": pid, "cgroup": cgroup, "comm": comm, "uid": uid})
    return out


def services_info():
    restart, manual, session = set(), set(), set()
    reboot = False
    for p in stale_processes():
        if p["pid"] == 1:
            reboot = True
            continue
        m = re.match(r"^/openrc\.([^/]+)", p["cgroup"])
        svc = m.group(1) if m else None
        if svc and svc.startswith("user."):
            session.add(p["comm"])
        elif svc in MANUAL_SERVICES:
            manual.add(svc)
        elif svc:
            restart.add(svc)
        elif p["uid"] >= 1000:
            session.add(p["comm"])
    restart = sorted(restart)
    return {
        "restart": restart,
        "manual": sorted(manual),
        "session": sorted(session),
        "reboot": reboot,
        "hash": hashlib.sha256(" ".join(restart).encode()).hexdigest()[:16],
    }


def version_key(release):
    return tuple(int(x) for x in re.findall(r"\d+", release.split("-")[0]))


def kernel_info():
    running = os.uname().release
    installed = []
    with contextlib.suppress(OSError):
        installed = [p.name for p in Path("/lib/modules").iterdir() if (p / "modules.dep").exists()]
    newest = max(installed, key=version_key) if installed else running
    gone = bool(installed) and running not in installed
    return {
        "running": running,
        "newest": newest,
        "reboot": gone or version_key(newest) > version_key(running),
    }


def owned_paths(paths):
    """Those of paths that an installed package owns; None if portageq failed."""
    p = subprocess.run(
        ["portageq", "owners", str(eroot()), *paths], stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, errors="replace", env=child_env(),
    )
    if p.returncode not in (0, 1):
        return None
    owned, claimed = set(), False
    for line in p.stdout.splitlines():
        if line.startswith("\t"):
            if claimed:
                owned.add(line[1:])
        else:
            claimed = not line.startswith("None of")
    return owned


def old_kernels():
    """Distribution kernels older than the running one that no package owns any
    more. depclean unmerges an old gentoo-kernel but leaves installkernel's
    copies in /boot, and its modules too (they change after the merge, so
    Portage keeps them). Also installkernel's /boot/*.old copies, made when a
    kernel is reinstalled at the same version. Only *-dist releases: a kernel
    built by hand is never owned by a package either."""
    root = eroot()
    boot, modules = root / "boot", root / "lib" / "modules"
    running = os.uname().release
    releases = {p.name for p in modules.glob("*-dist")}
    releases |= {p.name[len("vmlinuz-"):] for p in boot.glob("vmlinuz-*-dist")}
    # Older only: a kernel being merged right now isn't owned yet either.
    releases = {r for r in releases if version_key(r) < version_key(running)}
    samples = {}
    for r in releases:
        if (modules / r).is_dir():
            ko = next((modules / r).rglob("*.ko*"), None)
            if ko:
                samples[r] = str(ko)
    owned = owned_paths(sorted(samples.values())) if samples else set()
    gone = set() if owned is None else {r for r in releases if samples.get(r) not in owned}
    paths = []
    for r in sorted(gone, key=version_key):
        paths += [boot / f"{name}-{r}" for name in ("vmlinuz", "System.map", "config")]
        paths += [boot / f"initramfs-{r}.img", modules / r]
    copies = [*boot.glob("*-dist.old"), *boot.glob("initramfs-*-dist.img.old")]
    paths = sorted({str(p) for p in paths + copies if p.exists() or p.is_symlink()})
    copied = {re.sub(r"^[^-]+-|(\.img)?\.old$", "", p.name) for p in copies} - gone
    names = sorted(gone, key=version_key) + [f"{r} (.old copy)" for r in sorted(copied, key=version_key)]
    size = sum((dir_size(p) or 0) if Path(p).is_dir() else Path(p).lstat().st_size for p in paths)
    return {
        "names": names,
        "paths": paths,
        "size": size,
        "hash": hashlib.sha256(" ".join(paths).encode()).hexdigest()[:16],
    }


def config_files():
    s = settings()
    root = eroot()
    mask = [str(root / m.lstrip("/")) for m in s.get("CONFIG_PROTECT_MASK", "").split()]
    found = set()
    for base in s.get("CONFIG_PROTECT", "").split():
        top = root / base.lstrip("/")
        tops = [top] if top.is_dir() else [top.parent] if top.exists() else []
        for t in tops:
            for dirpath, _dirs, files in os.walk(t):
                for f in files:
                    if re.match(r"^\._cfg\d{4}_", f):
                        target = os.path.join(dirpath, f[10:])
                        if not any(target == m or target.startswith(m.rstrip("/") + "/") for m in mask):
                            found.add(target)
    return sorted(found)


def cmd_post_info(_args):
    json.dump({
        "config_files": config_files(),
        "preserved_libs": preserved_libs(),
        "kernel": kernel_info(),
        "old_kernels": old_kernels(),
        "services": services_info(),
    }, sys.stdout)
    print()
    return 0


def cmd_depclean_list(_args):
    p = subprocess.run(
        ["emerge", "--pretend", "--depclean", "--color=n", "--nospinner", "--ask=n"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", env=child_env(),
    )
    atoms = []
    for line in p.stdout.splitlines():
        if line.startswith("All selected packages:"):
            atoms = line.split(":", 1)[1].split()
    h = hashlib.sha256(" ".join(sorted(atoms)).encode()).hexdigest()[:16]
    write_json(DEPCLEAN, {"atoms": atoms, "hash": h, "time": now()})
    json.dump({
        "ok": p.returncode == 0,
        "packages": atoms,
        "hash": h,
        "error": None if p.returncode == 0 else "\n".join(p.stdout.splitlines()[-60:]),
    }, sys.stdout)
    print()
    return 0


def cmd_depclean(args):
    data = read_json(DEPCLEAN) or {}
    if data.get("hash") != args.hash or now() - data.get("time", 0) > 3600 or not data.get("atoms"):
        print("The list of packages to remove changed; look again before removing anything.")
        return 1
    if runner_pid():
        print("An update is running; remove packages after it finishes.")
        return 1
    lock = take_lock(wait=True, message="Waiting for a background check to finish...")
    try:
        return subprocess.call(
            ["emerge", "--depclean", "--ask=n", "--color=y", *data["atoms"]], env=child_env(),
        )
    finally:
        os.close(lock)


def use_changes(text):
    """The package.use lines emerge says it needs: those of its autounmask "USE
    changes" section, or else the first alternative of "Change USE" that
    only turns flags on. A keyword, mask or license change is not among them:
    that is the user's decision."""
    lines, in_use = [], False
    for line in text.splitlines():
        if line.startswith("The following "):
            in_use = "USE changes" in line
        elif in_use and USE_LINE.match(line):
            lines.append(line)
    block = re.search(r"^!!! One of the following packages is required.*\n((?:- .*\n)+)", text, re.M)
    alts = [CHANGE_USE.match(x) for x in block[1].splitlines()] if block else []
    alts = [(m["cp"], [f.lstrip("+") for f in m["flags"].split()]) for m in alts if m]
    if not lines and alts:
        cp, flags = next((a for a in alts if not any(f.startswith("-") for f in a[1])), alts[0])
        lines.append(f"{cp} {' '.join(flags)}")
    return lines


def simulate_fix():
    """Find the package.use lines that let emerge calculate the update, by
    trying them in a scratch copy of /etc/portage. emerge names only the
    USE changes it has run into, so this goes round until it succeeds."""
    package_use = PORTAGE_ETC / "package.use"
    if not package_use.is_dir():
        return {"ok": False, "error": f"{package_use} is not a directory; gentoo-update writes its changes there."}
    lines = []
    with tempfile.TemporaryDirectory(prefix="gentoo-update-fix-") as tmp:
        etc = Path(tmp) / "etc" / "portage"
        shutil.copytree(PORTAGE_ETC, etc, symlinks=True, ignore=shutil.ignore_patterns("gnupg"))
        (etc / "gnupg").symlink_to(PORTAGE_ETC / "gnupg")
        profile = etc / "make.profile"
        if profile.is_symlink():  # relative to /etc/portage
            profile.unlink()
            profile.symlink_to((PORTAGE_ETC / "make.profile").resolve())
        env = child_env()
        env["PORTAGE_CONFIGROOT"] = tmp
        for _ in range(FIX_ROUNDS):
            p = subprocess.run(
                ["emerge", "--pretend", "--verbose", "--color=n", "--nospinner", "--ask=n",
                 "--autounmask-backtrack=y", *UPDATE_ARGS],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", env=env,
            )
            if p.returncode == 0:
                pkgs = parse_pretend(p.stdout)
                return {"ok": True, "lines": lines, "packages": len(pkgs),
                        "source": sum(1 for x in pkgs if not x["binary"])}
            new = [x for x in use_changes(p.stdout) if x not in lines]
            if not new:
                break
            lines += new
            with open(etc / "package.use" / FIX_FILE, "a", encoding="utf-8") as f:
                f.write("\n" + "\n".join(new) + "\n")
    return {"ok": False, "error": "\n".join(p.stdout.splitlines()[-40:])}


def cmd_fix_list(_args):
    lock = take_lock(wait=True, message="Waiting for a background check to finish...")
    try:
        with pidfile(CHECK_PID):
            res = simulate_fix()
    finally:
        os.close(lock)
    if res["ok"]:
        res["hash"] = hashlib.sha256("\n".join(res["lines"]).encode()).hexdigest()[:16]
        write_json(FIX, {"lines": res["lines"], "hash": res["hash"], "time": now()})
    json.dump(res, sys.stdout)
    print()
    return 0


def cmd_fix_apply(args):
    data = read_json(FIX) or {}
    if data.get("hash") != args.hash or now() - data.get("time", 0) > 3600 or not data.get("lines"):
        print("The list of changes is out of date; look again before changing anything.")
        return 1
    path = PORTAGE_ETC / "package.use" / FIX_FILE
    old = path.read_text(encoding="utf-8").splitlines() if path.exists() else [
        "# USE changes gentoo-update worked out so that emerge can calculate the update."]
    new = [x for x in data["lines"] if x not in old]
    if not new:
        print(f"{path} has them already.")
        return 0
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text("\n".join([*old, f"# {time.strftime('%Y-%m-%d')}", *new]) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    print(f"Added {len(new)} lines to {path}")
    return 0


def cmd_restart_services(args):
    info = services_info()
    if info["hash"] != args.hash or not info["restart"]:
        print("The list of services changed; look again before restarting anything.")
        return 1
    rc = 0
    for svc in info["restart"]:
        print(f" * Restarting {svc}", flush=True)
        rc |= subprocess.call(["rc-service", svc, "restart"], env=child_env())
    return 1 if rc else 0


def cmd_remove_kernels(args):
    if runner_pid():
        print("An update is running; remove old kernels after it finishes.")
        return 1
    lock = take_lock(wait=True, message="Waiting for a background check to finish...")
    try:
        info = old_kernels()
        if info["hash"] != args.hash or not info["paths"]:
            print("The list of old kernels changed; look again before removing anything.")
            return 1
        for path in map(Path, info["paths"]):
            print(f" * Removing {path}", flush=True)
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        grub = eroot() / "boot" / "grub" / "grub.cfg"
        if grub.exists() and shutil.which("grub-mkconfig", path=child_env()["PATH"]):
            return subprocess.call(["grub-mkconfig", "-o", str(grub)], env=child_env())
        return 0
    finally:
        os.close(lock)


def cmd_news_read(_args):
    return subprocess.call(["eselect", "news", "read", "new"], env=child_env())


def cmd_run(_args):
    if "SUDO_USER" in os.environ:
        print("_run is internal; use start or resume.", file=sys.stderr)
        return 2
    return Runner().run()


def main(argv):
    ap = argparse.ArgumentParser(prog="gentoo-update-root", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("check", help="sync if due and refresh the update list (background)")
    p.add_argument("--auto", action="store_true", help="the service's hourly check: sync at most daily")
    p = sub.add_parser("sync", help="sync the repositories now")
    p.add_argument("--force", action="store_true")
    sub.add_parser("plan", help="refresh the update list")
    p = sub.add_parser("start", help="start an update in the background")
    p.add_argument("kind", choices=("world", "preserved-rebuild"))
    for name in ("version", "pause", "resume", "discard", "boot", "shutdown", "daemon", "news-read",
                 "post-info", "depclean-list", "fix-list", "_run"):
        sub.add_parser(name)
    for name in ("depclean", "restart-services", "fix-apply", "remove-kernels"):
        p = sub.add_parser(name)
        p.add_argument("hash")
    args = ap.parse_args(argv)
    if getattr(args, "hash", None) is not None and not HASH_RE.match(args.hash):
        ap.error("bad hash")
    if os.geteuid() != 0:
        print("gentoo-update-root must run as root.", file=sys.stderr)
        return 1
    os.umask(0o022)
    verbs = {
        "version": lambda _a: print(f"gentoo-update-root {VERSION}") or 0,
        "check": cmd_check, "sync": cmd_sync, "plan": cmd_plan, "start": cmd_start,
        "pause": cmd_pause, "resume": cmd_resume, "discard": cmd_discard, "boot": cmd_boot,
        "shutdown": cmd_shutdown, "daemon": cmd_daemon, "news-read": cmd_news_read, "post-info": cmd_post_info,
        "depclean-list": cmd_depclean_list, "depclean": cmd_depclean,
        "fix-list": cmd_fix_list, "fix-apply": cmd_fix_apply,
        "restart-services": cmd_restart_services, "remove-kernels": cmd_remove_kernels, "_run": cmd_run,
    }
    return verbs[args.verb](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
