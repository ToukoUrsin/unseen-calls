"""Adds fix_totals to web/static/data/numbers.json: per-task medians of input, total tokens and cost,
stock aider vs aider with the two settings changed, from web/static/data/runs.json (one run per task and lane)."""
import json, os, statistics as st
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "static", "data")
R = json.load(open(os.path.join(D, "runs.json")))
N = json.load(open(os.path.join(D, "numbers.json")))
PI, PO = 0.025e-6, 0.10e-6  # OpenRouter list price, see numbers.json "price"
def per(lane):
    out = []
    for t in R["tasks"]:
        r = R["runs"].get(t, {}).get(lane)
        if not r: continue
        i = sum(c.get("inp") or 0 for c in r["calls"]); o = sum(c.get("out") or 0 for c in r["calls"])
        out.append(dict(task=t, inp=i, out=o, tot=i + o, cost=i * PI + o * PO))
    return out
a, f = per("aider"), per("aider-fix")
m = lambda xs, k: st.median(x[k] for x in xs)
N["fix_totals"] = dict(n_tasks=len(a), median_input=[m(a, "inp"), m(f, "inp")], median_total_tokens=[m(a, "tot"), m(f, "tot")],
                       median_cost_usd=[m(a, "cost"), m(f, "cost")], note="[stock aider, aider fixed], one run per task")
json.dump(N, open(os.path.join(D, "numbers.json"), "w"), indent=1)
print(N["fix_totals"])
