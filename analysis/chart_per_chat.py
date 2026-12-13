import json, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
S = json.load(open("sessions_sentry.json"))
C = S["chats"]; ks = sorted(C, key=lambda k: int(k[1:]))
ans = [C[k]["by_kind"]["answer"]["cost_usd"] for k in ks]
hid = [C[k]["sentry_cost_usd"] - C[k]["by_kind"]["answer"]["cost_usd"] for k in ks]
said = [C[k]["aider_said_session_cost"] for k in ks]
INK, RED, SURF, TXT, MUTED = "#3F6FB0", "#C8341C", "#FFFFFF", "#1A1D21", "#6B7280"
plt.rcParams.update({"text.parse_math": False, "font.family": "DejaVu Sans", "font.size": 13})
fig, ax = plt.subplots(figsize=(10, 6.2), dpi=180); fig.patch.set_facecolor(SURF); ax.set_facecolor(SURF)
y = list(range(len(ks)))[::-1]; h = 0.62
ax.barh(y, ans, height=h, color=INK, edgecolor=SURF, linewidth=2, label="answers you see (Sentry's cost)")
ax.barh(y, hid, left=ans, height=h, color=RED, edgecolor=SURF, linewidth=2, label="commit messages + summaries aider leaves out")
ax.scatter(said, y, marker="|", s=520, color=TXT, linewidths=3, zorder=5, label="what aider printed")
for yi, a, hd, s in zip(y, ans, hid, said):
    ax.text(a + hd + 0.03, yi, f"${a + hd:.2f}", va="center", ha="left", color=TXT, fontsize=12)
ax.set_yticks(y); ax.set_yticklabels([f"chat {k[1:]}" for k in ks], color=TXT)
ax.set_xlabel("dollars, Haiku 4.5 list price", color=MUTED)
ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:.1f}"))
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#D1D5DB"); ax.tick_params(colors=MUTED, length=0)
ax.grid(axis="x", color="#ECEEF1", linewidth=1); ax.set_axisbelow(True)
ax.set_xlim(0, max(a + b for a, b in zip(ans, hid)) * 1.15)
A = S["all"]
ax.set_title(f"aider printed ${A['aider_said_session_cost']:.2f} for 12 chats. Sentry's token counts come to ${A['sentry_cost_usd']:.2f}.", loc="left", color=TXT, fontsize=16, fontweight="bold", pad=34)
ax.text(0, 1.035, "Per chat: Sentry's cost split by aider.call_kind; the black tick is aider's own session total", transform=ax.transAxes, color=MUTED, fontsize=12)
ax.legend(loc="lower right", frameon=False, labelcolor=TXT, fontsize=12)
fig.tight_layout(); fig.savefig("sentry-per-chat.png", facecolor=SURF)
print("ok")
