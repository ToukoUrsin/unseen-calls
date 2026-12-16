"""Stock aider against --keep-summaries, per run: what the summaries did and what the chats cost in input tokens.

    python3 analysis/summary_arms.py OUT.json runs/sentry-aider-nemo-stock runs/sentry-aider-nemo-keep [more run dirs]

Reads each run's spans.jsonl (every gen_ai.chat span, exported from Sentry by analysis/export_spans.py), results.jsonl
(bench/session_sentry.sh) and web/static/data/summary_outcomes.json (analysis/summary_outcomes.py, the
aider.summary_result spans). The environment is taken from the spans. "Last answer" is the input tokens of the last
answer call in each chat (the history aider sends by then); its median is over the run's chats."""
import json, statistics, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUO = json.loads((ROOT / "web/static/data/summary_outcomes.json").read_text())
out = {}
for d in map(Path, sys.argv[2:]):
    spans = [json.loads(l) for l in (d / "spans.jsonl").read_text().splitlines() if l.strip()]
    env, lane = spans[0]["environment"], spans[0]["gen_ai.conversation.id"].split(":")[0]
    chats = {}
    for i, s in enumerate(sorted(spans, key=lambda s: s["timestamp"])):
        c = chats.setdefault(s["gen_ai.conversation.id"].split(":")[-1], {"answers": [], "in_tok": 0, "summary_calls": 0, "calls": 0})
        c["calls"] += 1; c["in_tok"] += s["gen_ai.usage.input_tokens"] or 0
        if s["aider.call_kind"] == "answer": c["answers"].append(s["gen_ai.usage.input_tokens"] or 0)
        if s["aider.call_kind"] == "summary": c["summary_calls"] += 1
    res = {r["session"]: r for r in (json.loads(l) for l in (d / "results.jsonl").read_text().splitlines() if l.strip())}
    o = SUO.get(env, {})
    per = {k: {"last_answer_in_tok": v["answers"][-1] if v["answers"] else None, "answers": len(v["answers"]), "in_tok": v["in_tok"],
               "summary_calls": v["summary_calls"], "tasks_passed": res.get(k, {}).get("tasks_passed"), "summaries": o.get("chats", {}).get(f"{lane}:{k}")}
           for k, v in sorted(chats.items(), key=lambda x: int(x[0][1:]))}
    out[env] = {"run": d.name, "chats": len(per), "summary_runs": o.get("summary_runs"), "summary_outcomes": o.get("by_outcome"),
                "summary_calls": sum(c["summary_calls"] for c in per.values()),
                "median_last_answer_in_tok": statistics.median(c["last_answer_in_tok"] for c in per.values() if c["last_answer_in_tok"] is not None),
                "answer_calls": sum(c["answers"] for c in per.values()), "in_tok": sum(c["in_tok"] for c in per.values()),
                "tasks_passed": sum(r["tasks_passed"] for r in res.values()), "tasks": sum(r["tasks"] for r in res.values()), "per_chat": per}
json.dump(out, open(sys.argv[1], "w"), indent=1)
for e, v in out.items():
    print(e, {k: v[k] for k in v if k != "per_chat"})
