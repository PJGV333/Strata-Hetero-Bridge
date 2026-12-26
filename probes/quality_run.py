# SPDX-License-Identifier: GPL-3.0-or-later
"""The 43 questions of validate.py against a server that is already running, whatever its engine.  python3 -m probes.quality_run --port 8095 --out FILE [--long TOKENS]"""
import argparse, json, time, urllib.error, urllib.request
from probes import quality_suite as Q


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8095); ap.add_argument("--out"); ap.add_argument("--long", type=int); a = ap.parse_args()
    from probes.validate import png, post
    model = json.load(urllib.request.urlopen(f"http://127.0.0.1:{a.port}/v1/models"))["data"][0]["id"]; out = {}
    todo = [(i, None) for i in (Q.retrieval_items((a.long,)) if a.long else Q.items() + Q.agent_items())]
    if not a.long:
        for shape, col, rgb in (("circle", "red", (220, 20, 20)), ("square", "blue", (20, 40, 220)), ("triangle", "green", (20, 160, 40))):
            todo.append(({"label": f"vision_{shape}", "kind": "vision", "want": (shape, col)}, {"model": model, "temperature": 0, "max_tokens": 32, "chat_template_kwargs": {"enable_thinking": False}, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": png(shape, rgb)}}, {"type": "text", "text": "Which shape is in the picture and which colour is it? Answer with two words."}]}]}))
    for it, body in todo:
        try: d = post(a.port, body or Q.request_body(it, model))
        except urllib.error.HTTPError as e: v = {"ok": False, "why": f"HTTP {e.code}: {e.read().decode()[:120]}"}; d = {}
        else:
            c = d["choices"][0]; m = c["message"]; t = m.get("content") or ""; v = {"ok": all(w in t.lower() for w in it["want"]), "why": t[:80]} if it["kind"] == "vision" else Q.check(it, t, c.get("finish_reason"), m)
        out[it["label"]] = {"ok": v["ok"], "why": v.get("why", ""), "got": v.get("got"), "s": d.get("_s"), "prompt": d.get("usage", {}).get("prompt_tokens"), "out": d.get("usage", {}).get("completion_tokens")}; print("ok  " if v["ok"] else "FAIL", it["label"], d.get("_s"), "" if v["ok"] else f"{v.get('why')} got {v.get('got')}", flush=True)
    k = {}; [k.setdefault(x.split("_")[0], []).append(v["ok"]) for x, v in out.items()]; s = {x: f"{sum(v)}/{len(v)}" for x, v in k.items()}; print(s, f"{sum(v['ok'] for v in out.values())}/{len(out)}")
    if a.out: open(a.out, "w").write(json.dumps({"when": time.strftime("%F %T"), "score": s, "items": out}, indent=1, default=str))


if __name__ == "__main__": main()
