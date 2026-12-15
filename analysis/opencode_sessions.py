"""opencode on the twelve Haiku task lists (bench/study_opencode.sh): what opencode counted against every call the relay saw.

    python3 analysis/opencode_sessions.py RUN_DIR OUT.json

RUN_DIR holds out/relay.jsonl (anthropic_relay.py: one line per model call with Anthropic's usage, lane opencode-haiku),
out/results.jsonl and logs/sN.ses_*.json (opencode export of each chat's session: the cost opencode itself put on every
assistant message). Prices: Anthropic's list price for Claude Haiku 4.5, $1/M input, $1.25/M cache write, $0.10/M cache
read, $5/M output (the prices opencode applies too)."""
import json, sys, glob, os, collections
RUN, OUT = sys.argv[1], sys.argv[2]
P = dict(i=1.0, w=1.25, r=0.10, o=5.0)
usd = lambda i, w, r, o: (i * P["i"] + w * P["w"] + r * P["r"] + o * P["o"]) / 1e6
calls = collections.defaultdict(list)
for l in open(os.path.join(RUN, "out", "relay.jsonl")):
    d = json.loads(l)
    if d.get("lane") == "opencode-haiku": calls[d["t"]].append(d)
res = {}
for l in open(os.path.join(RUN, "out", "results.jsonl")):
    l = l.strip()
    if l: d = json.loads(l); res[d["task"]] = d
chats = {}
for s in sorted(calls, key=lambda x: int(x[1:])):
    cs = calls[s]; by = collections.defaultdict(lambda: dict(calls=0, in_tok=0, cache_w=0, cache_r=0, out_tok=0, usd=0.0))
    for c in cs:
        b = by[c["kind"]]; b["calls"] += 1; b["in_tok"] += c["in_tok"]; b["cache_w"] += c["cache_w"]; b["cache_r"] += c["cache_r"]; b["out_tok"] += c["out_tok"]
        b["usd"] += usd(c["in_tok"], c["cache_w"], c["cache_r"], c["out_tok"])
    oc_cost, oc_msgs, oc_tok = 0.0, 0, collections.Counter()
    for f in glob.glob(os.path.join(RUN, "logs", f"{s}.ses_*.json")):
        for m in json.load(open(f)).get("messages", []):
            i = m.get("info", {})
            if i.get("role") == "assistant":
                oc_cost += i.get("cost") or 0; oc_msgs += 1; t = i.get("tokens") or {}
                oc_tok["in"] += t.get("input", 0); oc_tok["out"] += t.get("output", 0); oc_tok["w"] += (t.get("cache") or {}).get("write", 0); oc_tok["r"] += (t.get("cache") or {}).get("read", 0)
    tot = sum(b["usd"] for b in by.values()); hid = sum(b["usd"] for k, b in by.items() if k != "agent_step")
    chats[s] = dict(calls=len(cs), by_kind={k: dict(v, usd=round(v["usd"], 4)) for k, v in by.items()}, relay_usd=round(tot, 4), hidden_usd=round(hid, 4),
                    opencode_printed_usd=round(oc_cost, 4), opencode_messages=oc_msgs, opencode_tokens=dict(oc_tok),
                    tasks_passed=res.get(s, {}).get("tasks_passed"), tasks=res.get(s, {}).get("tasks"), conversation=res.get(s, {}).get("conv"))
A = dict(chats=len(chats), calls=sum(c["calls"] for c in chats.values()), relay_usd=round(sum(c["relay_usd"] for c in chats.values()), 2),
         hidden_usd=round(sum(c["hidden_usd"] for c in chats.values()), 4), opencode_printed_usd=round(sum(c["opencode_printed_usd"] for c in chats.values()), 2),
         tasks_passed=sum(c["tasks_passed"] or 0 for c in chats.values()), hidden_calls=sum(v["calls"] for c in chats.values() for k, v in c["by_kind"].items() if k != "agent_step"))
A["printed_share_of_relay"] = round(A["opencode_printed_usd"] / A["relay_usd"], 4) if A["relay_usd"] else None
json.dump(dict(all=A, chats=chats), open(OUT, "w"), indent=1); print(json.dumps(A))
