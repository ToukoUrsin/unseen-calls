"""Counts, from Sentry's API, what aider did on the live demo's runs (environment live-aider): how many runs (conversations)
made each kind of model call. Writes web/static/data/live_stats.json.  SENTRY_AUTH_TOKEN=... python3 analysis/live_stats.py"""
import os, json, urllib.error, urllib.request, urllib.parse, pathlib, datetime
OUT = pathlib.Path(__file__).resolve().parent.parent / "web" / "static" / "data" / "live_stats.json"
def q(fields, query):
    p = {"field": fields, "query": query, "dataset": "spans", "statsPeriod": "14d", "environment": "live-aider", "per_page": "100", "sampling": "HIGHEST_ACCURACY", "sort": fields[0]}   # a stable order, or Sentry's cursor pages repeat and skip rows
    rows, cursor = [], None
    for _ in range(20):
        u = "https://sentry.io/api/0/organizations/touko-ursin/events/?" + urllib.parse.urlencode(p, doseq=True) + ("&cursor=" + cursor if cursor else "")
        try: r = urllib.request.urlopen(urllib.request.Request(u, headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]}))
        except urllib.error.HTTPError as e: raise SystemExit(f"Sentry {e.code}: {e.read()[:300]}")
        rows += json.load(r)["data"]; link = r.headers.get("link", "")
        import re; m = re.search(r'<[^>]*cursor=([^&>]+)[^>]*>; rel="next"; results="true"', link)
        if not m: break
        cursor = m.group(1)
    return rows
convs = {}
for r in q(["gen_ai.conversation.id", "aider.call_kind", "count()"], "span.op:gen_ai.chat"):
    if r.get("gen_ai.conversation.id") and r.get("aider.call_kind"): convs.setdefault(r["gen_ai.conversation.id"], {})[r["aider.call_kind"]] = int(r["count()"])
n = len(convs)
out = {"source": "Sentry API, spans of environment live-aider (aider under sentry_aider.py on the live page)", "at": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z",
       "runs": n, "with_any_hidden_call": sum(1 for c in convs.values() if c.get("summary") or c.get("commit message")),
       "with_commit_message": sum(1 for c in convs.values() if c.get("commit message")), "with_summary": sum(1 for c in convs.values() if c.get("summary"))}
OUT.write_text(json.dumps(out, indent=1)); print(out)
