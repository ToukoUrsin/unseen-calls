"""Second model, no gateway: stock aider 0.86.2 on gpt-4.1-mini, straight to api.openai.com through relay/relay.py,
same 12 task lists as the Haiku chats. Prices: gpt-4.1-mini list, $0.40/M input, $0.10/M cached input, $1.60/M output.
cost_usd prices every input token uncached, the way aider does; billed_usd applies OpenAI's cached-input price.
python3 analysis/sessions_oai.py runs/sessions-openai web/static/data/sessions_openai.json"""
import json, re, sys
R, DST = sys.argv[1], sys.argv[2]
IN, CACHED, OUT = 0.40e-6, 0.10e-6, 1.60e-6
def k(x): return float(x[:-1]) * 1000 if x.endswith("k") else float(x)
calls = [c for c in (json.loads(l) for l in open(f"{R}/relay.jsonl") if l.strip()) if "kind" in c]
SS = sorted({c["t"] for c in calls}, key=lambda s: int(s[1:]))
def cost(cs): return sum(c["in_tok"] * IN + c["out_tok"] * OUT for c in cs)
def billed(cs): return sum((c["in_tok"] - (c.get("cached") or 0)) * IN + (c.get("cached") or 0) * CACHED + c["out_tok"] * OUT for c in cs)
def agg(cs):
    h = [c for c in cs if c["kind"] != "agent_step"]; v = [c for c in cs if c["kind"] == "agent_step"]
    a = dict(calls=len(cs), errors=sum(c.get("status") != 200 for c in cs), in_tok=sum(c["in_tok"] for c in cs), out_tok=sum(c["out_tok"] for c in cs),
             cached_tok=sum(c.get("cached") or 0 for c in cs), cost_usd=round(cost(cs), 4), billed_usd=round(billed(cs), 4),
             hidden_calls=len(h), hidden_cost_usd=round(cost(h), 4), hidden_billed_usd=round(billed(h), 4),
             visible_cost_usd=round(cost(v), 4), visible_in_tok=sum(c["in_tok"] for c in v), visible_out_tok=sum(c["out_tok"] for c in v))
    for kind in ("commit_message", "summary"):
        x = [c for c in h if c["kind"] == kind]
        a[kind] = dict(calls=len(x), in_tok=sum(c["in_tok"] for c in x), out_tok=sum(c["out_tok"] for c in x), cost_usd=round(cost(x), 4))
    return a
out = {}
for s in SS:
    a = agg([c for c in calls if c["t"] == s])
    log = open(f"{R}/{s}.out", errors="replace").read()
    said = re.findall(r"Tokens: ([0-9.]+k?) sent, ([0-9.]+k?) received", log)
    a["aider_said_sent"] = sum(k(x) for x, _ in said); a["aider_said_received"] = sum(k(y) for _, y in said); a["aider_said_lines"] = len(said)
    costs = re.findall(r"Cost: \$[0-9.]+ message, \$([0-9.]+) session", log); a["aider_said_session_cost"] = float(costs[-1]) if costs else None
    out[s] = a
A = agg(calls)
for f in ("aider_said_sent", "aider_said_received", "aider_said_lines"): A[f] = sum(out[s][f] for s in SS)
A["aider_said_session_cost"] = round(sum(out[s]["aider_said_session_cost"] or 0 for s in SS), 4)
A["said_cost_gap_usd"] = round(A["cost_usd"] - A["aider_said_session_cost"], 4)
A["said_under_share_total"] = round(1 - A["aider_said_session_cost"] / A["cost_usd"], 4)
A["said_under_share_billed"] = round(1 - A["aider_said_session_cost"] / A["billed_usd"], 4)
A["visible_in_ratio"] = round(A["visible_in_tok"] / A["aider_said_sent"], 3)
A["hidden_in_share"] = round((A["commit_message"]["in_tok"] + A["summary"]["in_tok"]) / A["in_tok"], 4)
A["chats"] = SS
res = [json.loads(l) for l in open(f"{R}/results.jsonl") if l.strip()]
A["tasks"] = sum(r["tasks"] for r in res); A["tasks_passed"] = sum(r["tasks_passed"] for r in res)
gap = sorted((out[s]["cost_usd"] - (out[s]["aider_said_session_cost"] or 0)) / out[s]["cost_usd"] for s in SS)
A["said_under_share_min"], A["said_under_share_max"] = round(gap[0], 4), round(gap[-1], 4)
out["all"] = A
out["results"] = [{"task": r.get("task"), "trace_id": r.get("trace_id")} for r in res]
out["note"] = "aider 0.86.2, --model gpt-4.1-mini, OPENAI_API_BASE pointed at relay/relay.py, upstream https://api.openai.com/v1, no gateway."
json.dump(out, open(DST, "w"), indent=1)
print(json.dumps(A, indent=1))
for s in SS: print(s, out[s]["calls"], out[s]["hidden_calls"], out[s]["cost_usd"], out[s]["billed_usd"], out[s]["hidden_cost_usd"], out[s]["aider_said_session_cost"], out[s]["visible_in_tok"], out[s]["aider_said_sent"])
