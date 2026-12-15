"""What Sentry's own cost fields work out to per token, for the stock run and the rerun: sums of gen_ai.cost.input_tokens /
gen_ai.usage.input_tokens (and output) over the gen_ai.chat spans, plus the cached-token fields. Writes web/static/data/sentry_rates.json.
    SENTRY_AUTH_TOKEN=... python3 analysis/sentry_rates.py"""
import os, json, urllib.request, urllib.parse, pathlib
OUT = pathlib.Path(__file__).resolve().parent.parent / "web" / "static" / "data" / "sentry_rates.json"
F = ["count()", "sum(gen_ai.usage.input_tokens)", "sum(gen_ai.usage.output_tokens)", "sum(gen_ai.cost.input_tokens)", "sum(gen_ai.cost.output_tokens)",
     "sum(gen_ai.usage.input_tokens.cached)", "sum(gen_ai.usage.input_tokens.cache_write)"]
out = {}
for name, envs in {"stock": ["sentry-aider-haiku", "sentry-aider-haiku-b"], "rerun": ["sentry-aider-haiku-fix3"], "clear": ["sentry-aider-haiku-clear"], "stock2": ["sentry-aider-haiku-r2"], "clear2": ["sentry-aider-haiku-clear-r2"], "stock3": ["sentry-aider-haiku-r3"], "keep": ["sentry-aider-haiku-keep"], "stock4": ["sentry-aider-haiku-r4"], "keep2": ["sentry-aider-haiku-keep2"]}.items():
    p = {"field": F, "query": "span.op:gen_ai.chat", "dataset": "spans", "statsPeriod": "14d", "environment": envs, "sampling": "HIGHEST_ACCURACY"}
    u = "https://sentry.io/api/0/organizations/touko-ursin/events/?" + urllib.parse.urlencode(p, doseq=True)
    d = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"]})))["data"][0]
    out[name] = {"environments": envs, "calls": int(d["count()"]), "input_tokens": int(d["sum(gen_ai.usage.input_tokens)"]), "output_tokens": int(d["sum(gen_ai.usage.output_tokens)"]),
                 "cost_input_usd": round(d["sum(gen_ai.cost.input_tokens)"], 4), "cost_output_usd": round(d["sum(gen_ai.cost.output_tokens)"], 4),
                 "usd_per_million_in": round(d["sum(gen_ai.cost.input_tokens)"] / d["sum(gen_ai.usage.input_tokens)"] * 1e6, 4),
                 "usd_per_million_out": round(d["sum(gen_ai.cost.output_tokens)"] / d["sum(gen_ai.usage.output_tokens)"] * 1e6, 4),
                 "cached_input_tokens": d["sum(gen_ai.usage.input_tokens.cached)"], "cache_write_tokens": d["sum(gen_ai.usage.input_tokens.cache_write)"]}
OUT.write_text(json.dumps(out, indent=1)); print(json.dumps(out))
