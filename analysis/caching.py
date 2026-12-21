"""The twelve chats once more with prompt caching on, stock aider and the summary fix side by side (21 December 2026).

    python3 analysis/caching.py runs/haiku-caching/usage.jsonl [OUT.json]

aider's own --cache-prompts was off. My gateway now caches every request by itself (one-hour cache entries), so these are the
usage numbers Anthropic returned with caching on: fresh input, cache writes, cache reads and output, one line per model call,
written by bench/logproxy.py between aider and the gateway. Prices are Anthropic's list prices for Claude Haiku 4.5."""
import json, sys
from collections import defaultdict

IN, OUT, READ, W5M, W1H = 1.00, 5.00, 0.10, 1.25, 2.00   # dollars per million tokens
rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
bad = [r for r in rows if r["status"] != 200 or "output_tokens" not in r["usage"]]
rows = [r for r in rows if r not in bad]


def price(u, write, cached=True):
    i, w, r, o = u.get("input_tokens", 0), u.get("cache_creation_input_tokens", 0) or 0, u.get("cache_read_input_tokens", 0) or 0, u["output_tokens"]
    return ((i + w + r) * IN + o * OUT if not cached else i * IN + w * write + r * READ + o * OUT) / 1e6


out = {"calls_left_out": len(bad), "lanes": {}}
for lane in ("stock", "keep"):
    L = [r for r in rows if r["lane"] == lane]
    tok = lambda k: sum(r["usage"].get(k, 0) or 0 for r in L)
    by = defaultdict(float)
    for r in L: by[r["kind"]] += price(r["usage"], W1H)
    chats = {c: round(sum(price(r["usage"], W1H) for r in L if r["chat"] == c), 4) for c in sorted({r["chat"] for r in L}, key=lambda c: int(c[1:]))}
    out["lanes"][lane] = {"chats": len(chats), "calls": len(L), "input_fresh": tok("input_tokens"), "cache_writes": tok("cache_creation_input_tokens"), "cache_reads": tok("cache_read_input_tokens"),
                          "output": tok("output_tokens"), "usd_caching_on": round(sum(price(r["usage"], W1H) for r in L), 2), "usd_caching_on_5_minute_writes": round(sum(price(r["usage"], W5M) for r in L), 2),
                          "usd_same_tokens_no_caching": round(sum(price(r["usage"], 0, False) for r in L), 2), "usd_by_part": {k: round(v, 2) for k, v in by.items()}, "usd_per_chat": chats}
print(json.dumps(out, indent=1))
if len(sys.argv) > 2: json.dump(out, open(sys.argv[2], "w"), indent=1)
