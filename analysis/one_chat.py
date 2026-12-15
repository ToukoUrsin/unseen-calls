"""One chat told before and after: chat 5 of stock run 3 against chat 5 of the kept-summaries run (same task list).
Input tokens of each answer from the exported Sentry spans, summary outcomes from summary_outcomes.json, cost from sessions_sentry_*.json.
python3 analysis/one_chat.py > web/static/data/one_chat.json"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent; D = R / "web" / "static" / "data"
CHAT = "s5"
out = {"chat": CHAT}
for name, env, lane, sess in (("stock", "sentry-aider-haiku-r3", "sentry-haiku-r3", "sessions_sentry_r3.json"), ("keep", "sentry-aider-haiku-keep", "sentry-haiku-keep", "sessions_sentry_keep.json")):
    spans = sorted((json.loads(l) for l in open(R / "runs" / env / "spans.jsonl")), key=lambda x: x["timestamp"])
    ans = [x["gen_ai.usage.input_tokens"] for x in spans if x["gen_ai.conversation.id"] == f"{lane}:{CHAT}" and x["aider.call_kind"] == "answer"]
    c = json.loads((D / sess).read_text())["chats"][CHAT]
    so = json.loads((D / "summary_outcomes.json").read_text())[env]["chats"].get(f"{lane}:{CHAT}", {})
    out[name] = {"environment": env, "answers_input_tokens": ans, "summary_calls": int(c["by_kind"]["summary"]["calls"]), "summary_outcomes": so,
                 "list_usd": round(c["list_usd"], 2), "trace_id": c.get("trace_id")}
print(json.dumps(out, indent=1))
