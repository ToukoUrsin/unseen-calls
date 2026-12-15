"""Model time per part of aider, from the gen_ai.chat spans exported from Sentry (analysis/export_spans.py):
median and p95 duration per call, and total model seconds, for the stock runs 3-4 and the kept-summaries runs.
python3 analysis/latency.py > web/static/data/latency.json"""
import json, statistics, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "runs"
p95 = lambda xs: sorted(xs)[min(len(xs) - 1, int(0.95 * len(xs)))]
out = {}
for name, envs in {"stock": ["sentry-aider-haiku-r3", "sentry-aider-haiku-r4"], "keep": ["sentry-aider-haiku-keep", "sentry-aider-haiku-keep2"]}.items():
    spans = [json.loads(l) for e in envs for l in open(R / e / "spans.jsonl")]
    out[name] = {"environments": envs, "by_kind": {}}
    for k in ("answer", "summary", "commit message"):
        d = [x["span.duration"] / 1000 for x in spans if x["aider.call_kind"] == k]
        out[name]["by_kind"][k] = {"calls": len(d), "p50_s": round(statistics.median(d), 1), "p95_s": round(p95(d), 1), "total_s": round(sum(d))}
print(json.dumps(out, indent=1))
