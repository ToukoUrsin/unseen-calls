"""Control run for the session study: stock aider 0.86.2 on its native Anthropic route (model anthropic/claude-haiku-4-5,
the name aider has its own price for) instead of openrouter/anthropic/claude-haiku-4.5. Same task lists as chats s1-s6.
Usage per call comes from bench/anthropic_relay.py. Prices: Claude Haiku 4.5 list, $1/M input, $5/M output; cache writes
1.25x and cache reads 0.1x input. Writes web/static/data/sessions_haiku_direct.json."""
import json, re, sys, os
R = sys.argv[1] if len(sys.argv) > 1 else "runs/sessions-haiku-direct"
IN, OUT = 1e-6, 5e-6
OVH = 91  # same fixed gateway preamble as analysis/sessions.py, subtracted from every call's input
def tin(c): return c["in_tok"] + c["cache_w"] + c["cache_r"] - (OVH if c["status"] == 200 else 0)
def k(x): return float(x[:-1]) * 1000 if x.endswith("k") else float(x)
calls = [json.loads(l) for l in open(f"{R}/relay.jsonl")]
SS = sorted({c["t"] for c in calls}, key=lambda s: int(s[1:]))
out = {}
def agg(cs):
    a = dict(calls=len(cs), errors=sum(c["status"] != 200 for c in cs))
    a["in_tok"] = sum(tin(c) for c in cs); a["out_tok"] = sum(c["out_tok"] for c in cs)
    a["cache_w"] = sum(c["cache_w"] for c in cs); a["cache_r"] = sum(c["cache_r"] for c in cs)
    a["cost_usd"] = round(a["in_tok"] * IN + a["out_tok"] * OUT, 4)
    a["cost_with_cache_usd"] = round(sum((c["in_tok"] - OVH) * IN + c["cache_w"] * IN * 1.25 + c["cache_r"] * IN * 0.1 + c["out_tok"] * OUT for c in cs), 4)
    h = [c for c in cs if c["kind"] != "agent_step"]
    a["hidden_calls"] = len(h); a["hidden_cost_usd"] = round(sum(tin(c) * IN + c["out_tok"] * OUT for c in h), 4)
    for kind in ("commit_message", "summary"):
        x = [c for c in h if c["kind"] == kind]
        a[kind] = dict(calls=len(x), in_tok=sum(tin(c) for c in x), out_tok=sum(c["out_tok"] for c in x),
                       cost_usd=round(sum(tin(c) * IN + c["out_tok"] * OUT for c in x), 4))
    a["visible_cost_usd"] = round(a["cost_usd"] - a["hidden_cost_usd"], 4)
    v = [c for c in cs if c["kind"] == "agent_step"]
    a["visible_in_tok"] = sum(tin(c) for c in v); a["visible_out_tok"] = sum(c["out_tok"] for c in v)
    return a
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
A["undercount_visible_usd"] = round(A["visible_cost_usd"] - A["aider_said_session_cost"], 4)
A["said_under_share_total"] = round(1 - A["aider_said_session_cost"] / A["cost_usd"], 4)
A["chats"] = SS; A["preamble_tokens_subtracted_per_call"] = OVH
A["visible_in_ratio"] = round(A["visible_in_tok"] / A["aider_said_sent"], 3)
A["hidden_in_share"] = round((A["commit_message"]["in_tok"] + A["summary"]["in_tok"]) / A["in_tok"], 4)
res = [json.loads(l) for l in open(f"{R}/results.jsonl")]
A["tasks"] = sum(r["tasks"] for r in res); A["tasks_passed"] = sum(r["tasks_passed"] for r in res)
out["all"] = A
out["note"] = ("aider 0.86.2, --model anthropic/claude-haiku-4-5 (litellm anthropic provider), task lists of chats s1-s6. "
               "The upstream is an Anthropic-compatible gateway that adds a fixed 91-token preamble to each request "
               "(subtracted here, as in sessions.py) and caches long prompts on its own; cost_usd prices every input token at the uncached list price, as aider does.")
dst = sys.argv[2] if len(sys.argv) > 2 else "web/static/data/sessions_haiku_direct.json"
json.dump(out, open(dst, "w"), indent=1)
print(json.dumps(A, indent=1))
for s in SS: print(s, out[s]["calls"], out[s]["hidden_calls"], out[s]["cost_usd"], out[s]["hidden_cost_usd"], out[s]["aider_said_session_cost"], out[s]["visible_in_tok"], out[s]["aider_said_sent"], out[s]["visible_out_tok"], out[s]["aider_said_received"])
