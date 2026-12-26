"""Stability as the user would use it: one growing conversation with tools-sized turns, side questions, a cancelled answer and an idle pause, for MINUTES. shb.py soak [MINUTES]"""
from __future__ import annotations
import json, re, time, urllib.request
import __main__ as shb
from probes import validate as V, diverse as D


ASK = ["Summarise these notes in five bullet points.", "Which settings do these notes name, and what does each one do?", "What would you try first on a slow PC, according to these notes?",
       "Explain the hardest idea in these notes to a beginner.", "What numbers do these notes report, and what do they mean?", "Write three questions, with answers, that test whether someone understood these notes."]


def run(bid: str, minutes: float) -> bool:
    port = shb.S["port"]; p = shb.server(bid, port); g = V.Guard(lambda: shb.stop(p)); g.start()
    out = {"when": time.strftime("%F %T"), "build": bid, "settings": shb.settings_id(), "minutes": minutes, "turns": []}; bad = []; bodies = []; short = 0
    try:
        model = V.ready(p, port); t0 = time.time(); doc = (shb.SRC / "docs/DETAILS.md").read_text(); hist = []; i = 0
        while time.time() - t0 < minutes * 60:
            q = D.TRAIN[i % len(D.TRAIN)]; body = {"model": model, "temperature": 0, "max_tokens": 700, "chat_template_kwargs": {"enable_thinking": False}}
            if i % 3 == 2: body["messages"] = [{"role": "user", "content": q}]; kind = "side"
            else:
                part = doc[(i * 9000) % (len(doc) - 9000):][:9000] if i % 3 == 0 else ""
                hist.append({"role": "user", "content": f"Notes, part {i // 3 + 1}:\n{part}\n\n{ASK[(i // 3) % len(ASK)]} Use at most 150 words." if part else q + " (150 words at most)"}); body["messages"] = hist; kind = "chat"
            if i % 7 == 5:                                   # the user presses stop: the connection closes in the middle of an answer
                r = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps({**body, "stream": True}).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(r, timeout=600) as f:
                    for _ in range(20): f.readline()
                if kind == "chat": hist.pop()
                out["turns"].append({"kind": "cancelled"}); i += 1; time.sleep(2); continue
            d = V.post(port, body); m = d["choices"][0]["message"]["content"] or ""
            w = m.split(); rep = len(w) > 60 and len(set(w)) / len(w) < 0.2
            if len(w) < 3 and i % 3 != 2: short += 1
            if not m.strip() or rep: bad.append(f"turn {i}: {'empty' if not m.strip() else 'repeating'} answer")
            cut = d["choices"][0].get("finish_reason") == "length"
            if kind == "chat": hist.append({"role": "assistant", "content": m})
            if kind == "chat": bodies.append({"turn": i, "body": json.loads(json.dumps(body)), "text": m, "out": d["usage"]["completion_tokens"]}); bodies[-1]["body"]["messages"] = bodies[-1]["body"]["messages"][:-1]
            if kind == "chat" and cut: del hist[-2:]          # an answer cut by max_tokens must not teach the model to stop in mid-word
            out["turns"].append({"text": m[:160], "kind": kind, "s": d["_s"], "prompt": d["usage"]["prompt_tokens"], "out": d["usage"]["completion_tokens"], "avail": round(V.mem("MemAvailable") / 1048576, 1)})
            i += 1; time.sleep((30 if i % 10 == 0 else 1) if minutes >= 20 else 0.5)
        out["desk"] = g.frames(t0, time.time())
        for b in [x for x in bodies if x["out"] <= 3][:3] + bodies[-1:]:      # the same conversations read from the start, nothing reused
            f = json.loads(json.dumps(b["body"])); f["messages"] = [{"role": "system", "content": f"Session {b['turn']}."}] + f["messages"]
            d = V.post(port, f); print("fresh", b["turn"], "reused run gave", b["out"], repr(b["text"][:60]), "| fresh gives", d["usage"]["completion_tokens"], repr(d["choices"][0]["message"]["content"][:60]), flush=True)
    except Exception as e: bad.append(g.why or f"{type(e).__name__}: {e}")
    finally: g.end(); t1 = time.time(); shb.stop(p); out["stop_s"] = round(time.time() - t1, 1)
    text = (shb.STATE / "engine.log").read_text(errors="replace")
    if g.why and g.why not in bad: bad.append(g.why)
    out["very_short_answers"] = short
    if short > 2: bad.append(f"{short} chat answers under three words")
    if re.search(r"\bnan\b|non-finite|AQL packet|segfault|HSA_STATUS_ERROR", text, re.I): bad.append("numeric or driver error in the engine log")
    if shb.running(): bad.append("the engine survived the stop")
    dec = [float(x) for x in re.findall(r"(?:generated in \d+ ms|tg=\d{2,}) \(([\d.]+) tok/s\)", text)]; n = max(1, len(dec) // 4)
    out.update(min_available_gib=round(g.low, 1), swapout_mib=round(g.out), decode_first_quarter=round(sum(dec[:n]) / n, 1), decode_last_quarter=round(sum(dec[-n:]) / n, 1), failed=bad, passed=not bad)
    (shb.ENG / bid / f"{shb.fam('soak')}.json").write_text(json.dumps(out, indent=1)); print(json.dumps({**{k: v for k, v in out.items() if k != "turns"}, "requests": len(out["turns"]), "longest_prompt": max((t.get("prompt", 0) for t in out["turns"]), default=0)}, indent=1)); return not bad
