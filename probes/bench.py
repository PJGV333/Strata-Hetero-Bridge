# SPDX-License-Identifier: GPL-3.0-or-later
"""Speed of whatever serves an OpenAI API on a port, measured by the client: the same numbers for any engine. No model text is stored.

  bench.py speed 4000 16000 64000     cold prompts of about that many tokens: prompt tok/s, first token, decode tok/s
  bench.py decode                     six short tasks, temperature 0 and 1: decode tok/s
  bench.py agent                      a seven-turn coding task with tools over Strata's public source
  bench.py back 27000                 open a chat, open another, come back: tokens read again and first token
Options: --port 8095  --out FILE (adds a JSON line per result)  --label NAME  --max-tokens N
"""
import argparse, json, os, random, subprocess, sys, time, http.client
from pathlib import Path
SRC = Path(os.environ.get("STRATA_SRC") or Path(__file__).resolve().parent.parent / "work/src"); TAG = "v0.2.42"; N = "engine/src/nemochonk/"
A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
A.add_argument("what"); A.add_argument("sizes", nargs="*", type=int); A.add_argument("--port", type=int, default=8095); A.add_argument("--out"); A.add_argument("--label", default=""); A.add_argument("--max-tokens", type=int, default=256); A.add_argument("--rounds", type=int, default=1)
TASKS = ["Write a Python function that parses an ISO 8601 duration and returns seconds, with tests.", "Explain how a heat pump can deliver more heat than the electricity it uses.",
         "Derive the integrated rate law of a second-order reaction and give a worked example.", "Write a PySide6 window with a table model that sorts by column.",
         "Resume en español las diferencias entre TCP y UDP y cuándo conviene cada uno.", "Find the bug: def mean(x): return sum(x) / len(x) if x else 0 / 0. Explain and fix it."]


def source(f, a=0, b=None): return "".join(subprocess.run(["git", "show", f"{TAG}:{f}"], cwd=SRC, capture_output=True, text=True, check=True).stdout.splitlines(True)[a:b])


def ask(port, messages, n, temp=0.0, seed=1, tools=None, effort="low", timeout=1800):
    b = {"messages": messages, "max_tokens": n, "stream": True, "stream_options": {"include_usage": True}, "temperature": temp, "seed": seed, "reasoning_effort": effort, **({"tools": tools} if tools else {})}
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout); c.request("GET", "/v1/models"); b["model"] = json.loads(c.getresponse().read())["data"][0]["id"]
    t0 = time.monotonic(); c.request("POST", "/v1/chat/completions", json.dumps(b), {"Content-Type": "application/json"}); r = c.getresponse()
    if r.status != 200: raise RuntimeError(f"HTTP {r.status}: {r.read()[:200]}")
    first = last = tool = None; u = {}; tm = {}; text = think = ""; calls = []
    for l in r:
        if not l.startswith(b"data: {"): continue
        d = json.loads(l[6:]); u = d.get("usage") or u; tm = d.get("timings") or tm; now = time.monotonic()
        for ch in d.get("choices") or []:
            x = ch.get("delta") or {}
            if x.get("content") or x.get("reasoning_content") or x.get("reasoning") or x.get("tool_calls"): first = first or now; last = now
            if x.get("tool_calls"): tool = tool or now; calls += x["tool_calls"]
            text += x.get("content") or ""; think += x.get("reasoning_content") or x.get("reasoning") or ""
    made = u.get("completion_tokens", 0); cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or tm.get("cache_n") or 0; p = u.get("prompt_tokens", 0); first = first or time.monotonic(); last = last or first
    return {"prompt": p, "cached": cached, "ttft": round(first - t0, 2), "pp": round((p - cached) / max(1e-6, first - t0), 1), "made": made, "tg": round((made - 1) / (last - first), 1) if made > 8 and last > first else None, "tg_s": round(last - first, 2),
            "first_tool": round(tool - t0, 2) if tool else None, "total": round(time.monotonic() - t0, 2), "_text": text, "_think": think, "_calls": calls}


def code(tokens, seed):
    """Real public source code, about `tokens` tokens (3.3 characters each), from a different place for every seed: nothing is in any cache."""
    files = ["nc_engine.cu", "nc_http_server.hpp", "nc_main.cpp", "nc_cpu_mxfp4.cpp", "nc_gguf.hpp", "nc_tekken.hpp"]; s = "".join(source(N + f) for f in files); k = random.Random(seed).randrange(len(s)); s = (s[k:] + s[:k]); s = s * (1 + tokens * 4 // len(s))
    return f"[session {seed}-{time.time_ns()}]\n" + s[:int(tokens * 3.3)]


def out(a, d):
    d = {"label": a.label, "when": time.strftime("%F %T"), "test": a.what, **{k: v for k, v in d.items() if not k.startswith("_")}}; print(json.dumps(d), flush=True)
    if a.out: open(a.out, "a").write(json.dumps(d) + "\n")


def main():
    a = A.parse_args(); q = lambda *k, **kk: ask(a.port, *k, **kk)
    for turn in range(a.rounds):
        if a.what == "speed":
            for n in a.sizes or [4000]: out(a, q([{"role": "user", "content": code(n, n + turn) + "\n\nReview this code and list the three weakest points, with a fix for each."}], a.max_tokens))
        elif a.what == "decode":
            for temp in (0.0, 1.0):
                R = [q([{"role": "user", "content": t}], a.max_tokens, temp, 11 + i + 100 * turn) for i, t in enumerate(TASKS)]
                out(a, {"temperature": temp, "tg": round(sum(r["made"] - 1 for r in R) / sum(r["tg_s"] for r in R), 1), "each": [r["tg"] for r in R]})
        elif a.what == "agent":
            tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "pattern": {"type": "string"}}, "required": ["path"]}}} for n, d in (("read", "Read a file"), ("search", "Search a pattern"), ("edit", "Edit a file"))]
            m = [{"role": "system", "content": "You are a coding agent. Use the tools. Be brief."}, {"role": "user", "content": "Review the HTTP server and the sampling code of this engine and say what you would improve. Start by reading the files."}]; R = []; t0 = time.monotonic()
            for i, (f, x, y) in enumerate([("nc_http_server.hpp", 500, 610), ("nc_cpu_mxfp4.cpp", 560, 760), ("nc_sampling.hpp", 60, 197), ("nc_tekken.hpp", 555, 660), ("nc_main.cpp", 780, 900), ("nc_gguf.hpp", 100, 260)]):
                r = q(m, 160, 0.0, 7 + i, tools); R.append(r)
                m += [{"role": "assistant", "content": r["_text"] or "Reading the next file.", "reasoning_content": r["_think"], "tool_calls": [{"id": f"call{i:05d}", "type": "function", "function": {"name": "read", "arguments": json.dumps({"path": N + f})}}]}, {"role": "tool", "tool_call_id": f"call{i:05d}", "content": source(N + f, x, y)}]
            R.append(q(m + [{"role": "user", "content": "Give the problems as a JSON list with file, line and proposal."}], 480, 0.0, 99, tools)); g = sum(r["made"] - 1 for r in R); ts = sum(r["tg_s"] for r in R); new = sum(r["prompt"] - r["cached"] for r in R); wait = sum(r["ttft"] for r in R)
            out(a, {"total": round(time.monotonic() - t0, 1), "read": new, "cached": sum(r["cached"] for r in R), "pp": round(new / wait, 1), "made": g, "tg": round(g / ts, 1), "normalised": round(wait + 1200 * ts / g, 1), "first_tool": next((r["first_tool"] for r in R if r["first_tool"]), None)})   # normalised: the real reading, and 1200 tokens at the measured pace
        elif a.what == "back":
            for n in a.sizes or [6000]:
                chat = {k: [{"role": "user", "content": f"The password is {w}. Keep it.\n{code(n, n + i)}\nAnswer only: ready."}] for i, (k, w) in enumerate((("a", "BLUE-7731"), ("b", "RED-1204")))}
                for k in "ab": r = q(chat[k], 60); chat[k].append({"role": "assistant", "content": r["_text"] or "ready"})
                r = q(chat["a"] + [{"role": "user", "content": "What is the password? Only the password."}], 120); out(a, {"size": n, "right": "BLUE-7731" in r["_text"], **r})
        else: A.error("speed, decode, agent or back")


if __name__ == "__main__": main()
