#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Strata-Hetero-Bridge: the official engine source plus the few local patches of patches/, compiled for both cards, so that one model
runs on the pair. Today: NemoChonk.

  shb.py status                    what is installed, what is current, what can be rolled back to
  shb.py check [--json] [--local]  newest official tag, and whether the current build still starts on this system
  shb.py build [TAG]               compile an official tag for gfx1201+gfx1031 into engines/ (nothing is made current); --no-patches: as published
  shb.py validate [ID] [--long]    load it and test it: quality, tools, pictures; --long: the full context (writes engines/ID/validation-*.json)
  shb.py soak [ID] [--minutes N]   a long mixed session: growing chat, side questions, cancelled answers, pauses
  shb.py promote ID | rollback     make a validated build current | go back to the previous one
  shb.py update [TAG]              check + build + validate + promote; on any failure the current build stays. It resumes where it was stopped
  shb.py run                       the model on both cards (API), Ctrl-C ends it

Every model family is an entry of dual.json: its program and where its source is, the options it needs, its launch profile and its limits.
Each has its own validations and its own current/previous. --family NAME chooses one (default: all for check and update, else the first).

local.json (not in Git) overrides dual.json on this computer: where the models, the launch profile and the official engines are.
Nothing outside this folder is written: official engines, Control, profiles and models are only read.
"""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, re, shutil, signal, socket, subprocess, sys, threading, time, urllib.request
from pathlib import Path
sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent; H = Path.home(); SRC = B / "work/src"; ENG = B / "engines"; STATE = B / "state"


def merge(a: dict, b: dict) -> dict: return {**a, **{k: merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v for k, v in b.items()}}


def settings_file(b: Path) -> dict:
    """dual.json (models, dual flags, limits) with this computer's local.json over it."""
    f = b / "local.json"; return merge(json.loads((b / "dual.json").read_text()), json.loads(f.read_text()) if f.exists() else {})


def where(p: str) -> Path: p = Path(os.path.expandvars(os.path.expanduser(p))); return p if p.is_absolute() else B / p


ALL = settings_file(B); OFF = where(ALL["official_components"]); ROCM = ALL["rocm"]; ARCHS = ALL["archs"]
os.environ.setdefault("SHB_MODELS", str(where(ALL["models"])))      # for the ${SHB_MODELS} of the profiles in examples/
FAMILIES = list(ALL["families"]); FAM = FAMILIES[0]; S = {**ALL, **ALL["families"][FAM]}


def family(name: str):
    global S, FAM
    if name not in FAMILIES: die(f"unknown family {name}: {', '.join(FAMILIES)}")
    FAM = name; S.clear(); S.update({**ALL, **ALL["families"][name]})


def exe(i) -> Path: return ENG / i / S["program"]
def fam(name): return f"{name}-{FAM}"       # current, previous, validation...


def sh(cmd, **k): return subprocess.run(cmd, text=True, capture_output=True, **k)
def die(m): raise SystemExit(f"shb: {m}")
def link(name): p = ENG / fam(name); return p.resolve().name if p.is_symlink() and p.exists() else None
def meta(i):
    try: return json.loads((ENG / i / "BUILD.json").read_text())
    except OSError: return {}
def validation(i):
    try: return json.loads((ENG / i / f"{fam('validation')}.json").read_text())
    except (OSError, ValueError): return {}


def settings_id() -> str:
    """A validation holds for the settings it ran with: changing the dual flags asks for a new one."""
    k = {x: S[x] for x in ("base_profile", "dual_args", "replace_args", "env", "memory_high_gib")}; k["base"] = where(S["base_profile"]).read_text()
    k["placement"] = []                                      # (kept so that older validations still match)
    return hashlib.sha256(json.dumps(k, sort_keys=True).encode()).hexdigest()[:12]


def valid(i): v = validation(i); return bool(v.get("passed")) and v.get("settings") == settings_id()


def libs(d: Path) -> dict:
    """The official package's ROCm libraries kept beside this build, and its BLAS table for the 9070 XT (24 % faster prompts than the system's)."""
    l = d / "lib"; t = sorted((l / "tuning").glob("gfx1201-*.txt"))
    return {**({"LD_LIBRARY_PATH": str(l)} if l.is_dir() else {}), **({"STRATA_HIPBLASLT_TUNING": str(t[-1])} if t else {})}


def official_engine() -> Path:
    v = [x.parent for x in (OFF / "engine").glob("*rx9070/libamdhip64.so*")]
    if not v: die("no official rx9070 engine is installed")
    return max(v, key=lambda x: [int(n) for n in re.findall(r"\d+", x.name)[:3]])


def starts(exe: Path) -> str:
    """Up to three tries: ROCm's start-up race makes about 1 in 60 of these short checks fail for no lasting reason."""
    for _ in range(3):
        why = starts_once(exe)
        if not why or not ("cards not usable" in why or "--version failed" in why or "no longer has" in why): break
    return why


def starts_once(exe: Path) -> str:
    """'' if the binary runs here, sees both cards and knows every option the profile needs; else why not."""
    if not exe.exists(): return "no binary"
    base = {**os.environ, **libs(exe.parent)}
    miss = [l.split()[0] for l in sh(["ldd", str(exe)], env=base).stdout.splitlines() if "not found" in l]
    if miss: return f"system libraries changed, rebuild needed: {', '.join(miss)}"
    v = sh([str(exe), "--version"], env=base)
    if v.returncode: return f"--version failed: {v.stderr.strip()[:200]}"
    h = sh([str(exe), "--help"], env=base); text = h.stdout + h.stderr
    gone = [f for f in S["needs_flags"] if f not in text]
    if h.returncode < 0: return "--version failed: --help was killed by a signal"
    if gone: return f"this version no longer has {', '.join(gone)}"
    have = {int(x) for f in Path("/sys/class/kfd/kfd/topology/nodes").glob("*/properties") for x in re.findall(r"gfx_target_version (\d+)", f.read_text())}
    lost = [a for a in ARCHS if int(a[3:-2]) * 10000 + int(a[-2]) * 100 + int(a[-1], 16) not in have]
    return f"cards not usable: {', '.join(lost)}" if lost else ""


def patches() -> list: return sorted((B / "patches" / FAM).glob("*.patch")) if S.get("patches", True) else []


def restore_source(files: list):
    """work/src back to the official tag. Only files the patches name are touched."""
    sh(["git", "reset", "--hard", "-q"], cwd=SRC); sh(["git", "clean", "-fdq", "--", *files], cwd=SRC)


def source():
    """The official repository, cloned the first time (history without file contents: about 100 MB instead of the whole of it)."""
    if (SRC / ".git").exists(): return
    print(f"cloning {S['upstream']} into {SRC}", flush=True); SRC.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", S["upstream"], str(SRC)]).returncode: die("could not clone the official repository")


def newest_tag() -> str:
    source()
    r = sh(["git", "ls-remote", "--tags", "--refs", "origin", "v*"], cwd=SRC, timeout=60)
    t = [x for x in re.findall(r"refs/tags/(v\d+(?:\.\d+)+)$", r.stdout, re.M)]
    if not t: die(f"could not read the official tags: {r.stderr.strip()[:200]}")
    return max(t, key=lambda x: [int(n) for n in re.findall(r"\d+", x)])


def changed(tag: str) -> bool:
    """Does this official version touch what this family is made of? (the version number itself does not count)"""
    have = meta(link("current") or "").get("tag")
    if not have: return True
    sh(["git", "fetch", "--depth", "1", "origin", f"refs/tags/{tag}:refs/tags/{tag}"], cwd=SRC)
    r = sh(["git", "diff", "--shortstat", r"-Iproject\(strata VERSION", have, tag, "--", *S["sources"], ":!*sycl*", ":!*metal*", ":!*.mm", ":!*test*"], cwd=SRC)
    return bool(r.returncode or r.stdout.strip())


def compile_(conf: list, bd: Path, name: str, log: Path):
    with open(log, "w") as f:
        for c in (conf, ["nice", "-n", "19", "ionice", "-c", "3", "cmake", "--build", str(bd), "-j", str(S["build_jobs"]), "--target", name]):
            if subprocess.run(c, stdout=f, stderr=subprocess.STDOUT).returncode: die(f"the build failed: {log}")


def build(tag: str | None) -> str:
    source(); tag = tag or newest_tag()
    if any((SRC / x).exists() for x in ("engine", "app")) and sh(["git", "status", "--porcelain"], cwd=SRC).stdout.strip(): die("work/src has local changes: only the official source plus patches/ is built")
    if sh(["git", "fetch", "--depth", "1", "origin", f"refs/tags/{tag}:refs/tags/{tag}"], cwd=SRC).returncode and \
       sh(["git", "rev-parse", tag], cwd=SRC).returncode: die(f"tag {tag} not found")
    r = sh(["git", "checkout", "--detach", tag], cwd=SRC)
    if r.returncode: die(r.stderr.strip()[:300])
    commit = sh(["git", "rev-parse", "HEAD"], cwd=SRC).stdout.strip(); rocm = (Path(ROCM) / ".info/version")
    rocm = rocm.read_text().strip() if rocm.exists() else "?"
    bid = f"{tag}-{commit[:8]}-rocm{re.split(r'[-+]', rocm)[0]}"; ps = patches()
    if ps: bid += "-p" + hashlib.sha256(b"".join(p.read_bytes() for p in ps)).hexdigest()[:6]      # other patches, another build
    dst = ENG / bid
    if dst.exists() and not starts(exe(bid)): print(f"{bid} is already built"); return bid
    name = S["program"]; bd = B / f"work/build-{FAM}"; log = B / f"work/build-{FAM}.log"; t0 = time.time()
    conf = ["cmake", "-G", "Ninja", "-S", str(SRC / S["cmake"]), "-B", str(bd), "-DCMAKE_BUILD_TYPE=Release", f"-D{S['cmake_arch']}={';'.join(ARCHS)}",
            f"-DCMAKE_HIP_COMPILER={ROCM}/lib/llvm/bin/clang++", f"-DCMAKE_PREFIX_PATH={ROCM}"]
    print(f"building {bid} (log {log})", flush=True)
    touched = [x for p in ps for x in re.findall(r"^\+\+\+ b/(.+)$", p.read_text(), re.M)]
    for p in ps:
        r = sh(["git", "apply", "--whitespace=nowarn", str(p)], cwd=SRC)
        if r.returncode: restore_source(touched); die(f"{p.name} does not fit {tag}; the current build stays. Adapt the patch, or build as published: shb.py build {tag} --no-patches\n{r.stderr.strip()[:400]}")
    try: compile_(conf, bd, name, log)
    finally:
        if ps: restore_source(touched)
    want = re.search(r"project\(strata VERSION ([\d.]+)", (SRC / "engine/CMakeLists.txt").read_text())[1]; got = sh([str(bd / name), "--version"]).stdout.strip()
    if want not in got: die(f"{name} says {got!r}, the source is {want}")      # an old file left in the build folder must never pass for the new one
    tmp = ENG / f".{bid}.tmp"; shutil.rmtree(tmp, ignore_errors=True); shutil.copytree(dst, tmp, symlinks=True) if dst.exists() else tmp.mkdir(parents=True); shutil.copy2(bd / name, tmp / name)
    if not (tmp / "lib").is_dir():                           # a copy-on-write copy: a rollback keeps the libraries it was validated with
        off = official_engine(); (tmp / "lib").mkdir(); names = [x.name for x in off.iterdir() if ".so" in x.name or x.name in ("rocblas", "hipblaslt", "tuning", "licenses", "kpack")]
        if sh(["cp", "-a", "--reflink=auto", *[str(off / n) for n in names], str(tmp / "lib")]).returncode: die("could not copy the official libraries")
        (tmp / "BUILD.json").write_text(json.dumps({"tag": tag, "commit": commit, "archs": ARCHS, "rocm": rocm, "unmodified_source": not ps, "patches": [p.name for p in ps], "signed": False, "libraries_from": off.name, "version": got, "built": time.strftime("%F %T")}, indent=1))
    why = starts(tmp / name)
    if why: shutil.rmtree(tmp); die(f"the new build does not start: {why}")
    if dst.exists(): shutil.rmtree(dst)
    tmp.rename(dst); shutil.rmtree(bd, ignore_errors=True); print(f"built {bid} in {time.time() - t0:.0f} s"); return bid


def command(bid: str, port: int) -> tuple:
    c = json.loads(where(S["base_profile"]).read_text()); a = [str(port) if a == "{port}" else os.path.expandvars(a) for a in c["args"]]; (STATE / "nc").mkdir(parents=True, exist_ok=True)
    prof = STATE / "nc/experts.eprof"; base = Path(a[a.index("--model") + 1] + ".eprof")       # the engine rewrites its profile: it gets a copy, never the model folder's
    if not prof.exists() and base.exists(): shutil.copy(base, prof)
    a += [*S["dual_args"], "--expert-profile", str(prof)]
    for f, v in S["replace_args"].items():
        if f in a: a[a.index(f) + 1] = v
        else: a += [f, v]
    return [str(exe(bid)), *a], where(c["cwd"]), {**os.environ, **c.get("env", {}), **S["env"], **libs(ENG / bid)}


def running() -> bool: return bool(sh(["pgrep", "-f", "^[^ ]*/strata(-nemochonk[a-z-]*|-glimmer|-q4-lite)? -"]).stdout.strip())


def make_room(gib: float, blocks: float = 0):
    """Free RAM before a load, dropping file cache only (cgroup memory.reclaim, swappiness=0), and `blocks` GiB of it in 2 MiB blocks
    (probes/compact.py). Without this the load pushes the desktop's programs to swap, which is what makes it stutter."""
    def free(): return next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemFree")) / 1048576
    def large(): return sum((int(l.split()[13]) * 2 + int(l.split()[14]) * 4) / 1024 for l in open("/proc/buddyinfo") if "Normal" in l)
    u = os.getuid()
    if free() < gib:
        try: Path(f"/sys/fs/cgroup/user.slice/user-{u}.slice/user@{u}.service/memory.reclaim").write_text(f"{int((gib - free()) * 1024)}M swappiness=0")
        except OSError: pass                                 # less cache than asked, or an old kernel: the load goes on as before
    if large() < blocks and free() > 24 and shutil.which("systemd-run"):
        print("joining the free RAM into large blocks (about 20 s)", file=sys.stderr, flush=True)
        subprocess.run(["systemd-run", "--user", "--scope", "-q", "-p", "MemorySwapMax=0", "timeout", "60", sys.executable, str(B / "probes/compact.py"), str(int(free() - 12))], stderr=subprocess.DEVNULL)


def tidy_load(p: subprocess.Popen, port: int):
    """While the model loads, drop what it has already read, and the rest once it listens (the engine keeps its weights in its own memory).
    That cache breaks up the free RAM, and the kernel then swaps the desktop out with 15 GiB free (measured 2026-12-24)."""
    try: scope = Path("/sys/fs/cgroup" + open(f"/proc/{p.pid}/cgroup").read().strip().split("::")[1])
    except OSError: return
    if not (scope.name.startswith("run-") and scope.name.endswith(".scope")): return
    t0 = time.time(); up = False
    while p.poll() is None and time.time() - t0 < 900 and not up:
        with socket.socket() as c: up = c.connect_ex(("127.0.0.1", port)) == 0
        try:
            f = next(int(l.split()[1]) for l in open(scope / "memory.stat") if l.startswith("file ")) >> 20
            if (f > 6144 and not up) or up: (scope / "memory.reclaim").write_text(f"{max(1, f - (256 if up else 2048))}M swappiness=0")
        except OSError: pass
        time.sleep(1)
    if up: keep_moving(p, scope)


def keep_moving(p: subprocess.Popen, scope: Path):
    """An engine at its MemoryHigh, with no swap allowed, does not fail: the kernel slows it until it seems dead (the incident of 2026-12-25;
    docs/ESTADO.md). While the PC has RAM to spare, raise the limit a little and say so; when it has not, only say so."""
    top = S["memory_high_gib"] + 6; told = 0.0
    while p.poll() is None:
        time.sleep(5)
        try:
            high = (scope / "memory.high").read_text().strip(); use = int((scope / "memory.current").read_text()) / 2**30
            if high == "max" or use < int(high) / 2**30 - 0.5: continue
            spare = next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemAvailable")) / 2**20; now = int(high) / 2**30
            if spare > S["min_available_gib"] - 2 and now + 1 <= top: (scope / "memory.high").write_text(str(int((now + 1) * 2**30))); print(f"[bridge] {time.strftime('%F %T')} the engine uses {use:.1f} GiB: limit raised to {now + 1:.0f} GiB ({spare:.0f} GiB still available)", flush=True)
            elif time.time() - told > 60: told = time.time(); print(f"[bridge] {time.strftime('%F %T')} WARNING: the engine is at its memory limit ({use:.1f} GiB, {spare:.0f} GiB available) and may slow down or stop: restart the model when it is idle", flush=True)
        except (OSError, ValueError): return


def session(bid: str) -> dict:
    """A log per start (state/engine.log points to the newest), so that starting again does not destroy the evidence of what happened before."""
    d = STATE / "logs"; d.mkdir(exist_ok=True); base = d / time.strftime("%Y%m%d-%H%M%S"); cur = STATE / "engine.log"
    if cur.exists() and not cur.is_symlink() and cur.stat().st_size: cur.rename(d / (time.strftime("%Y%m%d-%H%M%S", time.localtime(cur.stat().st_mtime)) + "-previa.log"))
    for old in sorted({x.name.split(".")[0] for x in d.iterdir()})[:-S.get("keep_logs", 15)]: [x.unlink() for x in d.glob(old + ".*")]
    log = Path(f"{base}.log"); log.touch(); t = STATE / ".engine.log.new"; t.unlink(missing_ok=True); t.symlink_to(log.relative_to(STATE)); t.replace(cur); m = meta(bid)
    v = {"engine": bid, "patched": bool(m.get("patches")), "log": str(log), "events": f"{base}.events.jsonl" if m.get("patches") else None, "started": time.time()}
    (STATE / "session.json").write_text(json.dumps(v, indent=1)); return v


def server(bid: str, port: int) -> subprocess.Popen:
    if running(): die("another Strata engine is running; close it first (both would not fit)")
    make_room(S["memory_high_gib"] + 6, 0 if S.get("small_pages") else 30); STATE.mkdir(exist_ok=True); cmd, cwd, env = command(bid, port); ses = session(bid)
    if ses["events"]: env.setdefault("STRATA_NC_EVENTS", ses["events"])
    # the model's file cache is reclaimed inside this scope first, so Linux does not push the desktop's programs to swap to keep it
    scope = ["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryHigh={S['memory_high_gib']}G", "-p", "MemorySwapMax=0"] if shutil.which("systemd-run") else []
    if S.get("small_pages"): scope += [sys.executable, "-c", "import ctypes, os, sys; ctypes.CDLL(None).prctl(41, 1, 0, 0, 0); os.execvp(sys.argv[1], sys.argv[1:])"]      # PR_SET_THP_DISABLE: with the RAM nearly full, asking for 2 MiB pages makes the kernel swap the desktop out
    def go():
        with open(ses["log"], "a") as f: return subprocess.Popen([*scope, "env", "--default-signal=INT", *cmd], cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    # The official package's ROCm (7.10) has a race while it starts: its event thread reads a pool the main thread has not made yet. The engine then
    # crashes or hangs before it writes a line (probes/hsa_stress.sh counts it). One new try, and it is written down.
    def began(): return any(l.strip() and not l.startswith(("[strata]", "strata-vision")) for l in (STATE / "engine.log").read_text(errors="replace").splitlines())
    p = go(); t0 = time.time()
    try:
        while time.time() - t0 < 40 and p.poll() is None and not began(): time.sleep(0.5)
    except KeyboardInterrupt: stop(p); raise
    if p.poll() is not None or not began():
        why = f"exit {p.returncode}" if p.poll() is not None else "hung"
        with open(STATE / "start-crashes.log", "a") as f: f.write(f"{time.strftime('%F %T')} {bid} {why} after {time.time() - t0:.0f} s; started again\n")
        print(f"the engine did not start ({why}); starting it once more", file=sys.stderr); stop(p); time.sleep(3); p = go()
    if scope: threading.Thread(target=tidy_load, args=(p, port), daemon=True).start()
    return p


def stop(p: subprocess.Popen):
    if p.poll() is None:
        p.send_signal(signal.SIGINT)
        try: p.wait(60)
        except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGTERM); p.wait(30)


def set_link(name, target):
    name = fam(name); t = ENG / f".{name}.new"; t.unlink(missing_ok=True); t.symlink_to(target); t.replace(ENG / name)


def missing(bid: str) -> list:
    """The checks this build has not passed with the present settings: quality, the full context, stability."""
    out = []
    for n, name in ((fam("validation"), "validate"), (fam("validation-long"), "validate --long"), (fam("soak"), "soak")):
        f = ENG / bid / f"{n}.json"; v = json.loads(f.read_text()) if f.exists() else {}
        if not v.get("passed") or v.get("settings") != settings_id() or (name == "soak" and v.get("minutes", 0) < S["soak_minutes_min"]): out.append(name)
    return out


def promote(bid: str):
    if not exe(bid).exists(): die(f"no build {bid}")
    if missing(bid): die(f"{bid} has not passed with the present settings: {', '.join(missing(bid))}")
    cur = link("current")
    if cur == bid: print(f"{bid} is already current"); return
    if cur: set_link("previous", cur)
    set_link("current", bid); print(f"current: {bid} (previous: {cur or 'none'})")


def rollback():
    prev, cur = link("previous"), link("current")
    if not prev: die("there is no previous build")
    why = starts(exe(prev))
    if why: die(f"the previous build does not start either: {why}")
    if not validation(prev).get("passed"): die(f"{prev} was never validated")
    set_link("current", prev); set_link("previous", cur); print(f"current: {prev} (previous: {cur})")


def status():
  for f in FAMILIES:
    family(f); print(f"== {f}"); cur, prev = link("current"), link("previous")
    for d in sorted(p for p in ENG.glob("v*") if p.is_dir() and not p.is_symlink()):
        v = validation(d.name); mark = "current" if d.name == cur else "previous" if d.name == prev else ""
        print(f"{d.name:34} engine {meta(d.name).get('version', '?'):16} {'validated ' + v.get('when', '') if valid(d.name) else 'validated, other settings' if v.get('passed') else 'NOT validated':30} {mark}")


def check() -> str:
    cur = link("current"); new = newest_tag(); have = meta(cur).get("tag") if cur else None
    why = starts(exe(cur)) if cur else "no current build"
    print(f"{FAM}: current {cur or '-'}: {why or 'starts, both cards usable'}\nnewest official tag {new}: {'same as current' if new == have else 'new, run: shb.py update'}")
    return new


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # the finally blocks stop the engine
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("cmd"); ap.add_argument("arg", nargs="?")
    ap.add_argument("--long", action="store_true"); ap.add_argument("--minutes", type=float, default=30); ap.add_argument("--port", type=int); ap.add_argument("--family", choices=FAMILIES); ap.add_argument("--json", action="store_true"); ap.add_argument("--local", action="store_true"); ap.add_argument("--no-patches", action="store_true"); a = ap.parse_args(); ENG.mkdir(exist_ok=True); STATE.mkdir(exist_ok=True)
    family(a.family or FAMILIES[0]); a.port = a.port or S["port"]
    if a.no_patches: ALL["patches"] = S["patches"] = False
    def val(i):
        from probes import validate
        return validate.run(i, a.long)
    if a.cmd in ("build", "validate", "soak", "update"):      # one at a time: two would measure (and load) over each other
        lock = open(STATE / "work.lock", "w")
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: die("Bridge is already building or testing")
    if a.cmd == "status": status()
    elif a.cmd == "check":
        if a.json:                                           # for the launcher's updater
            new = None if a.local else newest_tag(); out = {}
            for f in [a.family] if a.family else FAMILIES:
                family(f); cur = link("current"); out[f] = {"current": cur, "tag": meta(cur or "").get("tag"), "previous": link("previous"), "newest": new, "missing": missing(cur) if cur else ["build"], "why": (starts(exe(cur)) if a.local else "") if cur else "",
                          "pending": bool(new) and meta(cur or "").get("tag") != new and changed(new)}
            print(json.dumps(out)); return
        for f in [a.family] if a.family else FAMILIES: family(f); check()
    elif a.cmd == "build": build(a.arg)
    elif a.cmd == "validate": sys.exit(0 if val(a.arg or link("current") or die("which build?")) else 1)
    elif a.cmd == "soak":
        from probes import soak
        sys.exit(0 if soak.run(a.arg or link("current") or die("which build?"), a.minutes) else 1)
    elif a.cmd == "promote": promote(a.arg or die("which build?"))
    elif a.cmd == "rollback": rollback()
    elif a.cmd == "update":
        from probes import soak, validate
        lost = []; tag = a.arg or newest_tag()
        for f in [a.family] if a.family else FAMILIES:
            family(f)
            if not a.arg and link("current") and not missing(link("current")) and not changed(tag): print(f"== {f}: {tag} changes nothing in this engine; {link('current')} stays", flush=True); continue
            try:
                i = build(tag)
                for name in missing(i):
                    print(f"== {f}: {name} {time.strftime('%T')}", flush=True)
                    if not (soak.run(i, min(a.minutes, 10)) if name == "soak" else validate.run(i, "long" in name)): die(f"{i} did not pass {name}; current stays {link('current') or 'none'}")
                    time.sleep(8)
                promote(i)
            except SystemExit as e: lost.append(f"{f}: {e}"); print(f"!! {f}: {e}", flush=True)
        if lost: sys.exit(1)
    elif a.cmd == "run":
        cur = link("current") or die("no validated build yet; run: shb.py update"); why = starts(exe(cur))
        if why: die(f"{cur}: {why}. Try: shb.py rollback")
        def end(*_): raise KeyboardInterrupt
        for g in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP): signal.signal(g, end)      # Ctrl+C, a kill, or the terminal closing: never leave the engine behind
        p = None
        try: p = server(cur, a.port); p.wait()
        except KeyboardInterrupt:
            for g in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP): signal.signal(g, signal.SIG_IGN)
            if p: stop(p)
    else: ap.error(f"unknown command {a.cmd}")


if __name__ == "__main__": main()
