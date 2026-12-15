"""What aider printed in each chat's terminal, copied verbatim from the bench logs, for the verify page.
    python3 analysis/printed_lines.py > web/static/data/aider_printed.json"""
import json, re, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "runs"
num = lambda s: float(s[:-1]) * 1000 if s.endswith("k") else float(s.replace(",", ""))
out = {}
for run, env, lane in (("stock", "sentry-aider-haiku", "sentry-haiku"), ("fix", "sentry-aider-haiku-fix3", "sentry-haiku"), ("clear", "sentry-aider-haiku-clear", "sentry-haiku-clear"),
                       ("stock2", "sentry-aider-haiku-r2", "sentry-haiku-r2"), ("clear2", "sentry-aider-haiku-clear-r2", "sentry-haiku-clear-r2"),
                       ("stock3", "sentry-aider-haiku-r3", "sentry-haiku-r3"), ("keep", "sentry-aider-haiku-keep", "sentry-haiku-keep"),
                       ("stock4", "sentry-aider-haiku-r4", "sentry-haiku-r4"), ("keep2", "sentry-aider-haiku-keep2", "sentry-haiku-keep2")):
    if not (R / env).exists(): continue
    chats = {}
    # tests after each chat (bench/session_sentry.sh): rescore.txt where the end-of-chat check had to be rerun (the clear run's /tmp filled up and emptied its saved test files)
    rf = next((R / env / n for n in ("rescore.txt", "results.txt") if (R / env / n).exists()), None)
    passed = {}
    for l in (rf.read_text().splitlines() if rf else []):
        p = l.split(" ", 2)
        if len(p) >= 2: passed.setdefault(p[0], []).append(len(p) == 3 and " passed" in p[2] and not re.search(r"failed|error", p[2]))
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
        if passed.get(f"s{i}"): c["tasks_passed"] = sum(passed[f"s{i}"]); c["tasks"] = len(passed[f"s{i}"]); c["tests_log"] = f"runs/{env}/{rf.name}"
        chats[f"{lane}:s{i}"] = c
    out[run] = chats
print(json.dumps(out, indent=1))
