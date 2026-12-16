"""Per-chat numbers for the Sentry-traced aider chats, read back from Sentry's API.

    SENTRY_AUTH_TOKEN=... python3 analysis/sessions_sentry.py ENV LOGS_DIR OUT.json

ENV is the Sentry environment (or a comma-separated list, paired with LOGS_DIR) the chats ran in (bench/study_sentry.sh), LOGS_DIR holds aider's own output per chat
(sN.out). For each chat: what aider printed as its session cost, and what Sentry counted, by aider.call_kind
(answer / commit message / summary), from the gen_ai.chat spans Sentry's LiteLLM integration recorded. Sentry
prices each span itself (gen_ai.cost.total_tokens) with the price it has for the model when the span arrives; list_usd prices
Sentry's token counts at Haiku 4.5's list price instead (Sentry's price for claude-haiku-4-5-20251001 changed between
12.12 23:00Z and 13.12 04:40Z from list price to $0.3846/M in, $1.923/M out, so later runs compare on list_usd). The gateway adds a fixed preamble to every request;
its share is reported separately (PREAMBLE tokens x the input price), never hidden in the totals.
"""
import json, os, re, sys, urllib.parse, urllib.request
from pathlib import Path

ORG = "touko-ursin"
PREAMBLE, PRICE_IN, PRICE_OUT = 91, 1.0 / 1e6, 5.0 / 1e6  # Haiku 4.5 list price per token


def api(params, dataset="spans"):
    q = [("dataset", dataset), ("sampling", "HIGHEST_ACCURACY"), ("statsPeriod", "14d"), ("per_page", "100")] + params   # Sentry samples large span queries unless asked not to
    req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{ORG}/events/?" + urllib.parse.urlencode(q),
                                 headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]})
    with urllib.request.urlopen(req, timeout=60) as f:
        return json.load(f)["data"]


def chats_for(env, logs):
    rows = api([("query", f"environment:{env} span.op:gen_ai.chat")] + [("field", x) for x in
               ["gen_ai.conversation.id", "aider.call_kind", "count()", "sum(gen_ai.cost.total_tokens)",
                "sum(gen_ai.usage.input_tokens)", "sum(gen_ai.usage.output_tokens)", "avg(span.duration)", "sum(span.duration)"]])
    traces = api([("query", f"environment:{env} span.op:gen_ai.invoke_agent")] + [("field", x) for x in ["gen_ai.conversation.id", "trace", "count()"]])
    errs = api([("query", f"environment:{env}")] + [("field", x) for x in ["title", "trace", "count()"]], dataset="errors")
    chats = {}
    for r in rows:
        s = r["gen_ai.conversation.id"].split(":")[-1]
        k = r["aider.call_kind"] or "unlabelled"
        c = chats.setdefault(s, {"by_kind": {}})
        c["by_kind"][k] = {"calls": r["count()"], "cost_usd": round(r["sum(gen_ai.cost.total_tokens)"] or 0, 6),
                           "in_tok": r["sum(gen_ai.usage.input_tokens)"], "out_tok": r["sum(gen_ai.usage.output_tokens)"],
                           "model_s": round((r["sum(span.duration)"] or 0) / 1000, 1),
                           "list_usd": round((r["sum(gen_ai.usage.input_tokens)"] or 0) * PRICE_IN + (r["sum(gen_ai.usage.output_tokens)"] or 0) * PRICE_OUT, 6)}
    for t in traces:
        s = (t.get("gen_ai.conversation.id") or "").split(":")[-1]
        if s in chats: chats[s]["trace_id"] = t["trace"]
    for s, c in chats.items():
        log = Path(logs, f"{s}.out").read_text(errors="replace") if Path(logs, f"{s}.out").exists() else ""
        said = re.findall(r"Cost: \$([0-9.]+) message, \$([0-9.]+)\s*session", log)  # --no-pretty wraps the line before "session"
        c["aider_said_session_cost"] = float(said[-1][1]) if said else None
        fix = re.findall(r"Session cost counting every call: \$([0-9.]+)", log)
        c["wrapper_said"] = float(fix[-1]) if fix else None
        c["issue_3700_lines"] = log.count("cannot schedule new futures after shutdown")
        k = c["by_kind"]
        c["calls"] = sum(v["calls"] for v in k.values())
        c["hidden_calls"] = sum(v["calls"] for n, v in k.items() if n != "answer")
        c["sentry_cost_usd"] = round(sum(v["cost_usd"] for v in k.values()), 4)
        c["hidden_cost_usd"] = round(sum(v["cost_usd"] for n, v in k.items() if n != "answer"), 4)
        c["preamble_usd"] = round(c["calls"] * PREAMBLE * PRICE_IN, 4)
        c["list_usd"] = round(sum(v["list_usd"] for v in k.values()), 4)  # Sentry's token counts at Haiku's list price
    # a chat counts if aider printed its session cost, or, for a model aider has no price for (Nemotron), printed no cost line at all
    has_log = lambda s: Path(logs, f"{s}.out").exists() and "Cost: " not in Path(logs, f"{s}.out").read_text(errors="replace")
    return {s: dict(c, env=env) for s, c in chats.items() if c.get("aider_said_session_cost") is not None or has_log(s)}, errs


def main(envs, logss, out):
    """ENV and LOGS_DIR may be comma-separated lists (a rerun of some chats in its own environment)."""
    done, errs = {}, []
    for env, logs in zip(envs.split(","), logss.split(",")):
        d, e = chats_for(env, logs)
        done.update(d); errs += e
    env = envs
    tot = lambda key: round(sum(c[key] or 0 for c in done.values()), 4)
    kinds = {}
    for c in done.values():
        for n, v in c["by_kind"].items():
            K = kinds.setdefault(n, {"calls": 0, "cost_usd": 0.0, "in_tok": 0, "out_tok": 0, "model_s": 0.0, "list_usd": 0.0})
            for x in K: K[x] += v[x]
    allc = {"chats": len(done), "aider_said_session_cost": tot("aider_said_session_cost"), "sentry_cost_usd": tot("sentry_cost_usd"),
            "hidden_cost_usd": tot("hidden_cost_usd"), "list_usd": tot("list_usd"), "preamble_usd": tot("preamble_usd"), "calls": tot("calls"), "hidden_calls": tot("hidden_calls"),
            "wrapper_said": tot("wrapper_said") if any(c.get("wrapper_said") for c in done.values()) else None,
            "chats_with_3700": sum(1 for c in done.values() if c["issue_3700_lines"]),
            "by_kind": {n: {x: round(v, 4) for x, v in K.items()} for n, K in kinds.items()},
            "sentry_errors": errs}
    diffs = [abs(c["wrapper_said"] - c["list_usd"]) for c in done.values() if c.get("wrapper_said") is not None]
    allc["max_chat_diff"] = round(max(diffs), 4) if diffs else None
    if allc["sentry_cost_usd"]:
        allc["said_share_of_sentry"] = round(allc["aider_said_session_cost"] / allc["sentry_cost_usd"], 4)
        under = [1 - c["aider_said_session_cost"] / c["sentry_cost_usd"] for c in done.values() if c["sentry_cost_usd"] and c["aider_said_session_cost"] is not None]
        if under: allc["under_min"], allc["under_max"] = round(min(under), 4), round(max(under), 4)
    json.dump({"env": env, "all": allc, "chats": dict(sorted(done.items(), key=lambda x: int(x[0][1:]) if x[0][1:].isdigit() else 0)),
               "note": "Sentry-side numbers are the gen_ai.chat spans of Sentry's LiteLLM integration, priced by Sentry; aider_said is the last session cost aider printed in that chat."},
              open(out, "w"), indent=1)
    print(json.dumps(allc, indent=1)[:3000])


if __name__ == "__main__":
    main(*sys.argv[1:4])
