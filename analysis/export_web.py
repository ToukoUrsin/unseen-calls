"""Export recorded sweep runs for the web timetable.
Usage: python3 analysis/export_web.py OUT_DIR [OUT_DIR ...] > web/static/data/runs.json
Times are seconds from the run's first model call.
"""
import json, re, sys
from collections import defaultdict

LANES = ["bare", "aider", "aider-fix", "opencode", "goose"]

def main(dirs):
    calls, tools, results = defaultdict(list), defaultdict(list), {}
    for d in dirs:
        for line in open(d + "/relay.jsonl"):
            try: j = json.loads(line)
            except Exception: continue
            if "END" in j: continue
            key = (j["t"], j["h"])
            if "tool" in j and "step" not in j: tools[key].append(j)
            elif "step" in j: calls[key].append(j)
        for line in open(d + "/results.jsonl"):
            line = line.strip()
            if not line.startswith("{"): continue
            try: r = json.loads(line)
            except Exception: continue
            t = r.get("task") or "?"
            if not re.search(r"\.\d+$", t): t = f"{t}.{r.get('rep', 1)}"
            results[(t, r.get("harness"))] = r
    out = defaultdict(dict)
    rep = lambda k: int(k[0].rsplit(".", 1)[1]) if k[0].rsplit(".", 1)[-1].isdigit() else 1
    for key in sorted(set(calls) | set(results), key=lambda k: (-rep(k), k)):   # rep 1 written last: the page shows each task's first run
        task, lane = key
        cs = sorted(calls.get(key, []), key=lambda c: c["t_req"])
        r = results.get(key, {})
        t0 = cs[0]["t_req"] if cs else 0
        row = dict(calls=[], tools=[])
        for c in cs:
            up = c.get("up") or {}
            wait = (up.get("queue_s") or 0) + (up.get("backoff_s") or 0)
            row["calls"].append(dict(
                a=round(c["t_req"] - t0, 2), b=round(c["t_req"] - t0 + (c.get("s") or 0), 2), wait=round(wait, 2),
                kind=c.get("kind", "agent_step"), hidden=c.get("kind", "agent_step") != "agent_step",
                inp=c.get("in_tok") or 0, out=c.get("out_tok") or 0, tools_offered=c.get("tools") or 0,
                schema=c.get("schema_chars") or 0, asked=c.get("tool_names") or [], bad=len(c.get("bad") or []),
                err=c.get("err"), r429=up.get("r429", 0), head=(c.get("head") or "")[:400], tries=up.get("attempts") or 1,
                failed=c.get("status", 200) != 200, prompt_chars=c.get("prompt_chars"),
                **(dict(pasted=c["pasted"], paste=c.get("paste_excerpt", "")) if c.get("pasted") else {})))
        for t in sorted(tools.get(key, []), key=lambda t: t.get("t0", 0)):
            row["tools"].append(dict(a=round(t.get("t0", t0) - t0, 2), b=round(t.get("t1", t0) - t0, 2), tool=t.get("tool"),
                                     err=bool(t.get("error")), args=str(t.get("args", ""))[:200],
                                     **(dict(kind=t.get("error_kind"), out=(t.get("out") or "")[:240]) if t.get("error") else {})))
        sent = None
        sr = r.get("self_report")
        if sr:
            def k(x): return float(x[:-1]) * 1000 if x.endswith("k") else float(x)
            sent = sum(k(m.group(1)) for m in re.finditer(r"Tokens: ([0-9.]+k?) sent", sr)) or None
        row["result"] = dict(passed=r.get("passed"), tests_passed=r.get("tests_passed"), tests_failed=r.get("tests_failed"),
                             exit_code=r.get("exit_code"), wall=r.get("harness_wall_s"), in_tok=r.get("in_tok"),
                             out_tok=r.get("out_tok"), hidden_in=r.get("hidden_in_tok", 0), self_sent=sent,
                             trace_id=r.get("trace_id"), timeout=r.get("exit_code") == 124)
        out[task.rsplit(".", 1)[0] if task else "?"][lane] = row
    tasks = sorted(out, key=lambda t: -sum(sum(c["inp"] for c in v["calls"] if c["hidden"]) for v in out[t].values()))
    json.dump(dict(lanes=LANES, tasks=tasks, runs=out), sys.stdout, separators=(",", ":"))

if __name__ == "__main__":
    main(sys.argv[1:])
