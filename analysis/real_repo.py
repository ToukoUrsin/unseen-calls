"""The real-codebase study (bench/study_real.sh: aider on 24 real sqlparse fixes, stock vs --keep-summaries), read back
from Sentry: what aider did with each chat summary, the model calls, input tokens and tasks passed, per arm.

    SENTRY_AUTH_TOKEN=... python3 analysis/real_repo.py web/static/data/real_repo.json STOCK_ENV:RUN_DIR KEEP_ENV:RUN_DIR

RUN_DIR holds results.jsonl (bench/session_real.sh); this script writes RUN_DIR/spans.jsonl (every gen_ai.chat span,
as analysis/export_spans.py) and RUN_DIR/summary_results.jsonl (every aider.summary_result span). "Last answer" is the
input tokens of the last answer call of each chat (the history aider sends by then); its median is over the chats."""
import json, os, statistics, sys, urllib.parse, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_spans  # noqa: E402

ORG, PROJ = "touko-ursin", "4512580045701120"


def api(params):
    q = [("dataset", "spans"), ("sampling", "HIGHEST_ACCURACY"), ("statsPeriod", "14d"), ("per_page", "100"), ("project", PROJ)] + params
    req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{ORG}/events/?" + urllib.parse.urlencode(q),
                                 headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]})
    return json.load(urllib.request.urlopen(req, timeout=60))["data"]


def count(env, query):
    r = api([("query", query), ("environment", env), ("field", "count()")])
    return int(r[0]["count()"]) if r else 0


TASKS = [l.split("\t") for l in (Path(__file__).resolve().parent.parent / "bench/real_tasks.tsv").read_text().splitlines() if l and not l.startswith("#")]
out = {"study": "aider on 24 real sqlparse commits (6 chats x 4 tasks), stock vs --keep-summaries, Nemotron via NVIDIA",
       "repo": "https://github.com/andialbrecht/sqlparse", "licence": "BSD-3-Clause", "pinned_commit": "7d5bbe37a381913c2e86c135833ce4329c642cd0",
       "model": "openai/nvidia/nemotron-3.5-lightning-30b-a3b (reasoning off, whole edit format, history budget 1,024)",
       "tasks_file": "bench/real_tasks.tsv",
       "tasks": [{"chat": t[0], "commit": t[1], "added_files": t[2].split(), "test_files": t[3].split(), "request": t[4]} for t in TASKS],
       "arms": {}}
for arg in sys.argv[2:]:
    env, d = arg.split(":", 1); d = Path(d)
    export_spans.main(env, str(d / "spans.jsonl"))
    spans = [json.loads(l) for l in (d / "spans.jsonl").read_text().splitlines() if l.strip()]
    sr = api([("query", "span.op:aider.summary_result"), ("environment", env), ("field", "gen_ai.conversation.id"),
              ("field", "span.description"), ("field", "trace"), ("field", "timestamp"), ("sort", "timestamp")])
    (d / "summary_results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sr))
    chats = {}
    for s in sorted(spans, key=lambda s: s["timestamp"]):
        c = chats.setdefault(s["gen_ai.conversation.id"].split(":")[-1], {"answers": [], "in_tok": 0, "summary_calls": 0, "calls": 0, "traces": set()})
        c["calls"] += 1; c["in_tok"] += s["gen_ai.usage.input_tokens"] or 0; c["traces"].add(s["trace"])
        if s["aider.call_kind"] == "answer": c["answers"].append(s["gen_ai.usage.input_tokens"] or 0)
        if s["aider.call_kind"] == "summary": c["summary_calls"] += 1
    res = {r["session"]: r for r in (json.loads(l) for l in (d / "results.jsonl").read_text().splitlines() if l.strip())}
    by = {}
    for r in sr:
        by[r["span.description"]] = by.get(r["span.description"], 0) + 1
    per = {k: {"last_answer_in_tok": v["answers"][-1] if v["answers"] else None, "answer_calls": len(v["answers"]), "calls": v["calls"],
               "in_tok": v["in_tok"], "summary_calls": v["summary_calls"], "tasks_passed": res.get(k, {}).get("tasks_passed"),
               "per_task": res.get(k, {}).get("per_task"), "wall_s": res.get(k, {}).get("harness_wall_s"),
               "summary_results": {o: sum(1 for r in sr if r["gen_ai.conversation.id"].endswith(":" + k) and r["span.description"] == o) for o in by},
               "trace_ids": sorted(v["traces"])[:3]}
           for k, v in sorted(chats.items())}
    out["arms"][env] = {
        "run": d.name, "chats": len(per),
        "summaries_started": count(env, 'span.op:gen_ai.invoke_agent span.description:"invoke_agent aider: chat summaries"'),
        "summary_results": by, "summary_calls": sum(c["summary_calls"] for c in per.values()),
        "model_calls": sum(c["calls"] for c in per.values()), "answer_calls": sum(c["answer_calls"] for c in per.values()),
        "in_tok": sum(c["in_tok"] for c in per.values()),
        "median_last_answer_in_tok": statistics.median(c["last_answer_in_tok"] for c in per.values() if c["last_answer_in_tok"] is not None),
        "tasks_passed": sum(r["tasks_passed"] for r in res.values()), "tasks": sum(r["tasks"] for r in res.values()),
        "answer_call_in_tok_median": statistics.median(a for c in chats.values() for a in c["answers"]),
        "answer_call_in_tok_mean": round(statistics.mean(a for c in chats.values() for a in c["answers"])),
        "trace_ids": [c["trace_ids"][0] for c in per.values()], "per_chat": per}
Path(sys.argv[1]).write_text(json.dumps(out, indent=1))
for e, v in out["arms"].items():
    print(e, {k: v[k] for k in v if k != "per_chat"})
