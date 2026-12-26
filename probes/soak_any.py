# SPDX-License-Identifier: GPL-3.0-or-later
"""Stability of a server that is already running, whatever its engine: a growing conversation, side questions, cancelled answers and tool-sized turns.
python3 -m probes.soak_any --port 8095 --minutes 10 --process strata-nemochonk --out FILE"""
import argparse, json, pathlib, statistics as st, subprocess, time, urllib.request
SRC = pathlib.Path(__file__).resolve().parent.parent / "work/src/docs/DETAILS.md"
ASK = ["Summarise these notes in five bullet points.", "Which settings do these notes name?", "What numbers do these notes report?", "Write three questions with answers about these notes."]
SIDE = ["Write a Python function that merges two sorted lists.", "Explain the Nernst equation briefly.", "Resume en español qué es un orbital molecular.", "Write a SQL query that finds duplicate rows.", "Name the capital of France and one river there."]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8095); ap.add_argument("--minutes", type=float, default=10); ap.add_argument("--process"); ap.add_argument("--out"); a = ap.parse_args(); url = f"http://127.0.0.1:{a.port}"
    model = json.load(urllib.request.urlopen(url + "/v1/models"))["data"][0]["id"]; pid = a.process and subprocess.run(["pgrep", "-f", a.process + " --"], capture_output=True, text=True).stdout.split()[0]
    mem = lambda: {l.split(":")[0]: int(l.split()[1]) / 1024 for l in open("/proc/meminfo") if l.startswith(("MemAvailable", "SwapFree"))}
    anon = lambda: next(int(l.split()[1]) / 1024 for l in open(f"/proc/{pid}/status") if l.startswith("RssAnon")) if pid else 0
    doc = SRC.read_text(); hist = []; rows = []; bad = []; t0 = time.time(); i = 0
    while time.time() - t0 < a.minutes * 60:
        b = {"model": model, "temperature": 0, "max_tokens": 600, "stream": True, "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}}
        if i % 3 == 2: msgs = [{"role": "user", "content": SIDE[i % len(SIDE)]}]
        else: hist.append({"role": "user", "content": f"Notes {i}:\n{doc[(i * 7000) % (len(doc) - 7000):][:7000]}\n\n{ASK[i % 4]} At most 150 words."}); msgs = hist
        t = time.time(); txt = ""; first = None; use = {}; cut = i % 7 == 5
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", json.dumps({**b, "messages": msgs}).encode(), {"Content-Type": "application/json"}), timeout=600) as f:
                for l in f:
                    if not l.startswith(b"data: {"): continue
                    d = json.loads(l[6:]); use = d.get("usage") or use; x = ((d.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""; txt += x
                    if x and first is None: first = time.time() - t
                    if cut and len(txt) > 60: break
            if not txt.strip(): bad.append(f"{i}: empty")
        except Exception as e: bad.append(f"{i}: {e!r}"[:200])
        if msgs is hist: hist.append({"role": "assistant", "content": txt or "."})
        n = use.get("completion_tokens", 0); s = time.time() - t; m = mem()
        rows.append({"i": i, "s": round(s, 2), "ttft": first and round(first, 2), "prompt": use.get("prompt_tokens"), "cached": (use.get("prompt_tokens_details") or {}).get("cached_tokens"), "tg": n > 20 and round((n - 1) / (s - (first or 0)), 1) or None, "cut": cut, "anon": round(anon()), "avail": round(m["MemAvailable"]), "swapfree": round(m["SwapFree"])})
        i += 1
        if (use.get("prompt_tokens") or 0) > 120000: hist = []
    k = len(rows) // 3; tg = [r["tg"] for r in rows if r["tg"]]
    r = {"requests": len(rows), "errors": bad, "tg_first": st.mean([x["tg"] for x in rows[:k] if x["tg"]]), "tg_last": st.mean([x["tg"] for x in rows[-k:] if x["tg"]]), "tg_median": st.median(tg), "min_avail_mib": min(x["avail"] for x in rows),
         "anon_mib_per_request_second_half": round((rows[-1]["anon"] - rows[len(rows) // 2]["anon"]) / max(1, len(rows) - len(rows) // 2 - 1), 2), "swap_mib": rows[0]["swapfree"] - rows[-1]["swapfree"], "largest_prompt": max(x["prompt"] or 0 for x in rows)}
    print(json.dumps(r))
    if a.out: open(a.out, "w").write(json.dumps({**r, "rows": rows}, indent=1))


if __name__ == "__main__": main()
