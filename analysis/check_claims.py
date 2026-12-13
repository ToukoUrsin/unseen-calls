"""Recomputes the numbers of the post from the raw files in this repo, without a Sentry login, and fails if any differs.

    python3 analysis/check_claims.py

Inputs: runs/sentry-aider-haiku/spans.jsonl and runs/sentry-aider-haiku-fix3/spans.jsonl (every gen_ai.chat span Sentry's
LiteLLM integration recorded, exported from Sentry's API by analysis/export_spans.py), the chats' terminal logs next to
them (what aider and the wrapper printed), and the summaries the site and the post are built from
(web/static/data/sessions_sentry.json, sessions_sentry_fix.json).
"""
import json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRICE_IN, PRICE_OUT = 1.0 / 1e6, 5.0 / 1e6     # Claude Haiku 4.5 list price per token
fails = []


def check(name, got, want, tol=0.005):
    ok = abs(got - want) <= tol if isinstance(want, float) else got == want
    print(("ok  " if ok else "FAIL"), f"{name}: recomputed {got}, published {want}")
    if not ok: fails.append(name)


def spans(path):
    by = defaultdict(list)
    for line in open(path):
        s = json.loads(line); by[s["gen_ai.conversation.id"].split(":")[-1]].append(s)
    return by


def last(pattern, text):
    m = re.findall(pattern, text)
    return float(m[-1]) if m else None


# 1. stock aider, 12 chats
S = spans(ROOT / "runs/sentry-aider-haiku/spans.jsonl")
J = json.load(open(ROOT / "web/static/data/sessions_sentry.json"))
said = cost = hid = 0.0; calls = hcalls = 0; under = []; kinds = defaultdict(lambda: [0, 0.0])
for chat, ss in sorted(S.items()):
    log = (ROOT / f"runs/sentry-aider-haiku/{chat}.out").read_text(errors="replace")
    a = last(r"Cost: \$[0-9.]+ message, \$([0-9.]+)\s*session", log)
    c = sum(s["gen_ai.cost.total_tokens"] or 0 for s in ss)
    h = sum(s["gen_ai.cost.total_tokens"] or 0 for s in ss if s["aider.call_kind"] != "answer")
    for s in ss: kinds[s["aider.call_kind"]][0] += 1; kinds[s["aider.call_kind"]][1] += s["gen_ai.cost.total_tokens"] or 0
    said += a; cost += c; hid += h; calls += len(ss); hcalls += sum(s["aider.call_kind"] != "answer" for s in ss); under.append(1 - a / c)
A = J["all"]
check("chats", len(S), A["chats"])
check("aider said, all chats ($)", round(said, 2), A["aider_said_session_cost"])
check("Sentry counted, all chats ($)", round(cost, 2), round(A["sentry_cost_usd"], 2))
check("hidden calls' cost ($)", round(hid, 2), round(A["hidden_cost_usd"], 2))
check("model calls", calls, int(A["calls"]))
check("hidden calls", hcalls, int(A["hidden_calls"]))
for k, (n, usd) in kinds.items():
    check(f"{k}: calls", n, int(A["by_kind"][k]["calls"])); check(f"{k}: cost ($)", round(usd, 2), round(A["by_kind"][k]["cost_usd"], 2))
check("smallest shortfall of one chat", round(min(under), 2), round(A["under_min"], 2))
check("largest shortfall of one chat", round(max(under), 2), round(A["under_max"], 2))
check("chats that printed the #3700 lines", sum("cannot schedule new futures after shutdown" in (ROOT / f"runs/sentry-aider-haiku/{c}.out").read_text(errors="replace") for c in S), A["chats_with_3700"])

# 2. the same task lists through fix/aider_counted.py
F = spans(ROOT / "runs/sentry-aider-haiku-fix3/spans.jsonl")
JF = json.load(open(ROOT / "web/static/data/sessions_sentry_fix.json"))["all"]
wr = lp = 0.0; worst = 0.0
for chat, ss in sorted(F.items()):
    w = last(r"Session cost counting every call: \$([0-9.]+)", (ROOT / f"runs/sentry-aider-haiku-fix3/{chat}.out").read_text(errors="replace"))
    l = sum((s["gen_ai.usage.input_tokens"] or 0) * PRICE_IN + (s["gen_ai.usage.output_tokens"] or 0) * PRICE_OUT for s in ss)
    wr += w; lp += l; worst = max(worst, abs(w - l))
check("wrapper printed, all chats ($)", round(wr, 2), round(JF["wrapper_said"], 2))
check("Sentry's token counts at list price ($)", round(lp, 2), round(JF["list_usd"], 2))
check("wrapper vs Sentry, worst chat ($)", round(worst, 3), 0.0, tol=0.0001 + 0.001)
check("rerun chats that printed the #3700 lines", sum("cannot schedule new futures after shutdown" in (ROOT / f"runs/sentry-aider-haiku-fix3/{c}.out").read_text(errors="replace") for c in F), 0)

print("\nall numbers match" if not fails else f"\n{len(fails)} mismatches: {fails}")
sys.exit(1 if fails else 0)
