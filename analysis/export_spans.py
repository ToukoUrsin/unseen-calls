"""Exports every model-call span of the Sentry-traced aider chats from Sentry's API to a JSON-lines file, so the
numbers can be recomputed without a Sentry login (analysis/check_claims.py does that).

    SENTRY_AUTH_TOKEN=... python3 analysis/export_spans.py ENV[,ENV...] OUT.jsonl
"""
import json, os, re, sys, urllib.parse, urllib.request

ORG = "touko-ursin"
FIELDS = ["id", "trace", "timestamp", "span.duration", "span.description", "gen_ai.conversation.id", "aider.call_kind",
          "gen_ai.request.model", "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.cost.total_tokens", "environment"]


def page(env, cursor=None):
    q = [("dataset", "spans"), ("sampling", "HIGHEST_ACCURACY"), ("statsPeriod", "14d"), ("per_page", "100"), ("sort", "timestamp"),
         ("query", f"environment:{env} span.op:gen_ai.chat")] + [("field", f) for f in FIELDS]
    if cursor: q.append(("cursor", cursor))
    req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{ORG}/events/?" + urllib.parse.urlencode(q),
                                 headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]})
    with urllib.request.urlopen(req, timeout=60) as f:
        link = f.headers.get("Link", "")
        data = json.load(f)["data"]
    nxt = re.search(r'<[^>]*cursor=([^&>]+)[^>]*>; rel="next"; results="true"', link)
    return data, (urllib.parse.unquote(nxt.group(1)) if nxt else None)


def main(envs, out):
    n = 0
    with open(out, "w") as fo:
        for env in envs.split(","):
            cur = None
            while True:
                rows, cur = page(env, cur)
                for r in rows:
                    fo.write(json.dumps({k: r.get(k) for k in FIELDS}) + "\n"); n += 1
                if not cur or not rows: break
    print(n, "spans ->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
