#!/usr/bin/env python3
"""Check the deployed live demo end to end: start live runs one after another and read their event streams.
An input passes when both lanes finish inside the time limit, each made at least one model call, and the aider lane
shows at least one hidden call (a call aider never prints). Usage: check_live.py URL OUT.jsonl [TASK ...]"""
import json, sys, time, urllib.request

def post(url, body):
    r = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f: return f.status, json.load(f)
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

def run(base, task, limit=480):
    for _ in range(40):
        code, j = post(base + "/api/live", {"task": task})
        if code != 409: break
        time.sleep(15)
    if code != 200: return dict(task=task, ok=False, why=f"start {code} {j}")
    rid, t0, ev = j["run"], time.time(), []
    with urllib.request.urlopen(base + "/api/live/" + rid, timeout=limit) as f:
        for line in f:
            line = line.decode().strip()
            if not line.startswith("data: "): continue
            e = json.loads(line[6:]); ev.append(e)
            if e.get("type") == "done" or time.time() - t0 > limit: break
    lanes = {}
    for e in ev:
        h = e.get("harness")
        if not h: continue
        L = lanes.setdefault(h, dict(calls=0, hidden=0, tools=0, ended=False, in_tok=0))
        if e["type"] == "chat": L["calls"] += 1; L["hidden"] += e.get("kind") != "agent_step"; L["in_tok"] += e.get("in_tok") or 0
        elif e["type"] == "tool": L["tools"] += 1
        elif e["type"] == "end": L.update(ended=True, exit_code=e.get("exit_code"), tests_passed=e.get("passed"), trace=e.get("trace_id"))
    a, b = lanes.get("aider", {}), lanes.get("bare", {})
    ok = bool(a.get("ended") and b.get("ended") and a.get("calls") and b.get("calls") and a.get("hidden") and a.get("exit_code") != 124)
    return dict(task=task, run=rid, ok=ok, secs=round(time.time() - t0), done=any(e.get("type") == "done" for e in ev), lanes=lanes)

if __name__ == "__main__":
    base, out, tasks = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3:]
    with open(out, "a") as o:
        for i, t in enumerate(tasks):
            try: r = run(base, t)
            except Exception as e: r = dict(task=t, ok=False, why=repr(e))
            r.update(i=i, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            o.write(json.dumps(r) + "\n"); o.flush(); print(i, t, r["ok"], r.get("secs"), flush=True)
