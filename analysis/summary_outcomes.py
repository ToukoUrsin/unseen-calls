"""What aider did with each chat summary it paid for, read back from Sentry.

    SENTRY_AUTH_TOKEN=... python3 analysis/summary_outcomes.py OUT.json

sentry_aider.py (since 15 Dec) writes one span, op aider.summary_result, each time aider decides whether to swap a
finished summary into the chat history (Coder.summarize_end): "summary used", "summary thrown away" or "summary failed",
with aider.summary_kept and the history length before and after. Per environment and per chat."""
import json, os, sys, urllib.parse, urllib.request
ORG, PROJ = "touko-ursin", "4512580045701120"

def api(params):
    q = [("dataset", "spans"), ("sampling", "HIGHEST_ACCURACY"), ("statsPeriod", "30d"), ("per_page", "100"), ("project", PROJ)] + params
    req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{ORG}/events/?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]})
    return json.load(urllib.request.urlopen(req, timeout=60))["data"]

out = {}
for env in ("sentry-aider-haiku-r3", "sentry-aider-haiku-keep"):
    rows = api([("query", "span.op:aider.summary_result"), ("environment", env), ("field", "gen_ai.conversation.id"), ("field", "span.description"), ("field", "count()"), ("sort", "gen_ai.conversation.id")])
    d = {"by_outcome": {}, "chats": {}}
    for r in rows:
        n = int(r["count()"]); o = r["span.description"]; c = r["gen_ai.conversation.id"]
        d["by_outcome"][o] = d["by_outcome"].get(o, 0) + n
        d["chats"].setdefault(c, {})[o] = n
    out[env] = d
json.dump(out, open(sys.argv[1], "w"), indent=1); print(json.dumps({k: v["by_outcome"] for k, v in out.items()}))
