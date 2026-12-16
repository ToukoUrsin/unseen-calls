"""Chart: input tokens of each answer call, stock aider (summaries thrown away) against fix/aider_summaries.py (kept).
Reads the spans exported from Sentry (analysis/export_spans.py). python3 analysis/plot_summaries.py OUT.png"""
import json, statistics, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).resolve().parents[1] / "runs"
N = 12   # every chat made at least 11 answer calls; the 12th is the median of those that made one

def series(*envs):
    by = {}
    for x in sorted((json.loads(l) for env in envs for l in open(R / env / "spans.jsonl")), key=lambda x: x["timestamp"]):
        if x["aider.call_kind"] == "answer":
            by.setdefault(x["gen_ai.conversation.id"], []).append(x["gen_ai.usage.input_tokens"])
    return [statistics.median([v[i] for v in by.values() if len(v) > i]) / 1000 for i in range(N)], len(by)

stock, n1 = series("sentry-aider-haiku-r3", "sentry-aider-haiku-r4")
keep, n2 = series("sentry-aider-haiku-keep", "sentry-aider-haiku-keep2")
x = list(range(1, N + 1))
fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
c1, c2 = "#d1495b", "#2e7d6b"
ax.plot(x, stock, color=c1, lw=3, marker="o", ms=6)
ax.plot(x, keep, color=c2, lw=3, marker="o", ms=6)
ax.text(N + 0.25, stock[-1], "stock aider:\nevery summary\nthrown away", color=c1, va="center", fontsize=12, fontweight="bold")
ax.text(N + 0.25, keep[-1], "summaries kept\n(fix/aider_summaries.py)", color=c2, va="center", fontsize=12, fontweight="bold")
ax.set_xlim(0.5, N + 3.6); ax.set_ylim(0, max(stock) * 1.12)
ax.set_xticks(x)
ax.set_xlabel("answer call in the chat", fontsize=12)
ax.set_ylabel(f"input tokens, thousands\n(median of the {n1} chats that got that far)", fontsize=12)
ax.set_title("What each answer sends to Haiku, from Sentry's spans", fontsize=15, loc="left", pad=12)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.grid(axis="y", color="#e5e5e5"); ax.set_axisbelow(True)
fig.tight_layout(); fig.savefig(sys.argv[1]); print(sys.argv[1], [round(v, 1) for v in stock], [round(v, 1) for v in keep])
