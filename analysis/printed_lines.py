"""What aider printed in each chat's terminal, copied verbatim from the bench logs, for the verify page.
    python3 analysis/printed_lines.py > web/static/data/aider_printed.json"""
import json, re, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "runs"
num = lambda s: float(s[:-1]) * 1000 if s.endswith("k") else float(s.replace(",", ""))
out = {}
for run, env in (("stock", "sentry-aider-haiku"), ("fix", "sentry-aider-haiku-fix3")):
    chats = {}
    for i in range(1, 13):
        t = (R / env / f"s{i}.out").read_text(errors="replace")
        costs = re.findall(r"Cost: \$[0-9.]+ message, \$([0-9.]+) session", t)
        last = [l.strip() for l in t.splitlines() if re.search(r"Cost: \$[0-9.]+ message, \$[0-9.]+ session", l)]
        toks = re.findall(r"Tokens: ([0-9.,]+k?) sent, ([0-9.,]+k?) received", t)
        c = {"log": f"runs/{env}/s{i}.out", "last_cost_line": last[-1] if last else None, "session_cost": float(costs[-1]) if costs else None,
             "tokens_sent_printed": int(sum(num(a) for a, _ in toks)), "tokens_received_printed": int(sum(num(b) for _, b in toks)), "token_lines": len(toks),
             "summarization_failed_lines": len(re.findall(r"Summarization failed", t))}
        w = re.findall(r"Session cost counting every call: \$([0-9.]+)[^\n]*", t)
        if w: c["wrapper_line"] = re.search(r"Session cost counting every call: [^\n]*", t).group(0); c["wrapper_total"] = float(w[-1])
        chats[f"sentry-haiku:s{i}"] = c
    out[run] = chats
print(json.dumps(out, indent=1))
