"""Checks that my gateway reports the input tokens Anthropic counts: the same fixed text (test files from aider's
polyglot benchmark at a pinned commit) goes to Anthropic's own /v1/messages/count_tokens (free, called directly on
api.anthropic.com) and through the gateway to /v1/messages (max_tokens 1). The usage the gateway reports should be
Anthropic's count plus the gateway's fixed preamble.
  ANTHROPIC_API_KEY=... GATEWAY_BASE=... GATEWAY_KEY=... python3 analysis/gateway_check.py > web/static/data/gateway_check.json"""
import json, os, urllib.request
SHA = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
RAW = f"https://raw.githubusercontent.com/Aider-AI/polyglot-benchmark/{SHA}/python/exercises/practice/"
text = "".join(urllib.request.urlopen(RAW + f"{t}/{t.replace('-', '_')}_test.py").read().decode() for t in ["bowling", "grep", "forth", "poker", "sgf-parsing", "react"])
M = "claude-haiku-4-5-20251001"
def post(base, key, path, body):
    r = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(), headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=120))
rows = []
for n in (1, 3):
    msgs = [{"role": "user", "content": text * n}]
    c = post("https://api.anthropic.com", os.environ["ANTHROPIC_API_KEY"], "/v1/messages/count_tokens", {"model": M, "messages": msgs})["input_tokens"]
    u = post(os.environ["GATEWAY_BASE"], os.environ["GATEWAY_KEY"], "/v1/messages", {"model": M, "max_tokens": 1, "messages": msgs})["usage"]
    rep = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    rows.append({"copies": n, "anthropic_count_tokens": c, "gateway_reported_input": rep, "difference": rep - c})
print(json.dumps({"model": M, "polyglot_benchmark_commit": SHA, "rows": rows}, indent=1))
