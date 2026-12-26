"""Tests one build through its API, as the user would use it. Called by shb.py validate."""
from __future__ import annotations
import base64, json, os, re, struct, subprocess, threading, time, urllib.error, urllib.request, zlib
from pathlib import Path
import __main__ as shb
from probes import quality_suite as Q


def png(shape: str, rgb) -> str:
    """A 448x448 white picture with one coloured shape, as a data URL (no image library needed)."""
    N = 448; rows = b""
    for y in range(N):
        row = bytearray(b"\0")
        for x in range(N):
            dx, dy = x - N / 2, y - N / 2
            on = dx * dx + dy * dy < 130 ** 2 if shape == "circle" else max(abs(dx), abs(dy)) < 120 if shape == "square" else -130 < dy < 130 and abs(dx) < (dy + 130) / 2
            row += bytes(rgb if on else (255, 255, 255))
        rows += bytes(row)
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", N, N, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(rows)) + ch(b"IEND", b"")).decode()


def mem(k, f="/proc/meminfo"): return int(next(l for l in open(f) if l.startswith(k)).split()[1])


class Guard(threading.Thread):
    """Lowest available RAM, swap-out and 60 Hz frame proxy; ends OUR server if the desktop's margin is lost."""
    def __init__(s, stop_cb):
        super().__init__(daemon=True); s.cb = stop_cb; s.low = 999.0; s.s0 = mem("pswpout", "/proc/vmstat"); s.out = 0.0; s.why = ""; s.on = True
        exe = shb.B / "work/desktop_probe"
        if not exe.exists(): subprocess.run(["gcc", "-O2", "-o", str(exe), str(shb.B / "probes/desktop_probe.c")], check=True)
        s.f = open(shb.B / "work/validate-desk.tmp", "w"); s.p = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", str(exe)], stdout=s.f, stderr=subprocess.DEVNULL)
    def run(s):
        while s.on:
            s.low = min(s.low, mem("MemAvailable") / 1048576); s.out = (mem("pswpout", "/proc/vmstat") - s.s0) * 4 / 1024
            if not s.why and (s.low < shb.S["min_available_gib"] or s.out > shb.S["max_swapout_mib"]):
                s.why = f"stopped by the guard: {s.low:.1f} GiB available, {s.out:.0f} MiB swapped out"; s.cb()
            time.sleep(.2)
    def frames(s, t0=0.0, t1=9e12):
        L = [l.split() for l in open(shb.B / "work/validate-desk.tmp").read().splitlines()]; L = [x for x in L if len(x) == 3 and t0 <= float(x[0]) <= t1 + 1]
        return {"seconds": len(L), "late": sum(int(x[1]) for x in L), "worst_ms": max((float(x[2]) for x in L), default=0)}
    def end(s): s.on = False; s.p.terminate(); s.p.wait()


def post(port, body, timeout=1200):
    r = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time(); d = json.load(urllib.request.urlopen(r, timeout=timeout)); d["_s"] = round(time.time() - t, 2); return d


def ready(p, port) -> str:
    """The model's id once it really answers (the API may be up before the model is loaded)."""
    t0 = time.time(); model = None
    while time.time() - t0 < 900 and p.poll() is None:
        try:
            model = model or json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=5))["data"][0]["id"]
            post(port, {"model": model, "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 4}); return model
        except Exception: time.sleep(2)
    raise RuntimeError(f"the server did not get ready: {shb.STATE}/engine.log")


def run(bid: str, long=False) -> bool:
    port = shb.S["port"]; why = shb.starts(shb.exe(bid)); suf = "-long" if long else ""
    out = {"when": time.strftime("%F %T"), "passed": False, "settings": shb.settings_id(), "long": long, "items": {}}
    def save(): (shb.ENG / bid / f"{shb.fam('validation' + suf)}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    if why: out["failed"] = [why]; save(); print("FAIL", why); return False
    shb.STATE.mkdir(exist_ok=True)
    p = shb.server(bid, port); g = Guard(lambda: shb.stop(p)); g.start(); fails = []; elog = shb.STATE / "engine.log"
    try:
        t0 = time.time(); model = ready(p, port)
        out["load_s"] = round(time.time() - t0); print(f"loaded in {out['load_s']} s", flush=True)
        out["desk_load"] = g.frames(t0, time.time()); t1 = time.time()
        todo = [(i, None) for i in (Q.retrieval_items((shb.S["long_tokens"],)) if long else Q.items() + Q.agent_items())]
        if not long:
            for shape, col, rgb in (("circle", "red", (220, 20, 20)), ("square", "blue", (20, 40, 220)), ("triangle", "green", (20, 160, 40))):
                todo.append(({"label": f"vision_{shape}", "kind": "vision", "want": (shape, col)}, {"model": model, "temperature": 0, "max_tokens": 32, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
                    {"role": "user", "content": [{"type": "image_url", "image_url": {"url": png(shape, rgb)}}, {"type": "text", "text": "Which shape is in the picture and which colour is it? Answer with two words."}]}]}))
        for it, body in todo:
            try: d = post(port, body or Q.request_body(it, model))
            except urllib.error.HTTPError as e: out["items"][it["label"]] = {"ok": False, "why": f"HTTP {e.code}: {e.read().decode()[:120]}"}; print("FAIL", it["label"], e.code, flush=True); continue      # a request this engine refuses
            c = d["choices"][0]; m = c["message"]; txt = m.get("content") or ""
            v = {"ok": all(w in txt.lower() for w in it["want"]), "got": txt[:80]} if it["kind"] == "vision" else Q.check(it, txt, c.get("finish_reason"), m)
            out["items"][it["label"]] = {**{k: v[k] for k in v if k != "code"}, "s": d["_s"], "prompt_tokens": d.get("usage", {}).get("prompt_tokens"), "text": txt[:1500]}
            print(f"{'ok  ' if v['ok'] else 'FAIL'} {it['label']:16} {d['_s']:7.1f} s  {'' if v['ok'] else str(v)[:160]}", flush=True)
        if not long:                                          # the same request three times: the first may differ (cold path), the last two may not
            b = {"model": model, "temperature": 0, "max_tokens": 200, "chat_template_kwargs": {"enable_thinking": False}, "messages": [{"role": "user", "content": "Explain in detail how a refrigerator works."}]}
            tx = [post(port, b)["choices"][0]["message"]["content"] for _ in range(3)]; out["repeat_same"] = tx[1] == tx[2]; out["repeat_text"] = tx[2]
        out["desk_run"] = g.frames(t1, time.time())
    except Exception as e: fails.append(g.why or f"{type(e).__name__}: {e}")
    finally: g.end(); shb.stop(p)
    text = elog.read_text(errors="replace") if elog.exists() else ""; out["min_available_gib"] = round(g.low, 1); out["swapout_mib"] = round(g.out)
    out["helper_entries"] = sum(int(x) for x in re.findall(r", peer=(\d+)\)", text))
    if g.why and g.why not in fails: fails.append(g.why)
    if out["helper_entries"] <= 0: fails.append("the 6750 XT computed nothing")
    if re.search(r"\bnan\b|non-finite|AQL packet|segfault|HSA_STATUS_ERROR", text, re.I): fails.append("numeric or driver error in the engine log")
    kinds = {}
    for k, r in out["items"].items(): kinds.setdefault(k.split("_")[0], []).append(r["ok"])
    out["score"] = {k: f"{sum(v)}/{len(v)}" for k, v in kinds.items()}
    ref = shb.B / f"docs/reference-{shb.FAM}{suf}.json"      # the same items on the engine this one replaced: a miss counts only if the reference passes it
    base = json.loads(ref.read_text()) if ref.exists() else {}; base = base.get("items", {}) if base.get("passed") else {}      # an unfinished reference excuses nothing
    lost = [k for k, r in out["items"].items() if not r["ok"] and base.get(k, {}).get("ok", True)]
    if len(lost) > shb.S["max_new_misses"]: fails.append(f"wrong answers the reference gets right: {', '.join(lost)}")
    out["new_misses"] = lost; out["failed"] = fails; out["passed"] = not fails; save()
    print(json.dumps({k: out[k] for k in out if k not in ("items", "repeat_text")}, indent=1)); return out["passed"]
