"""Adds what aider itself printed, in tokens, to a sessions_sentry json: the sum of its per-message
"Tokens: N sent, M received" lines in each chat's terminal log (aider rounds them to the nearest thousand above 10k).
    python3 analysis/said_tokens.py web/static/data/sessions_sentry.json runs/sentry-aider-haiku"""
import json, re, sys, pathlib
P, LOGS = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
J = json.loads(P.read_text())
num = lambda s: float(s[:-1]) * 1000 if s.endswith("k") else float(s.replace(",", ""))
tot_s = tot_r = 0
for k, c in J["chats"].items():
    log = LOGS / f"{k}.out"
    if not log.exists(): continue
    m = re.findall(r"Tokens: ([0-9.,]+k?) sent, ([0-9.,]+k?) received", log.read_text(errors="replace"))
    c["aider_said_tokens_sent"] = int(sum(num(a) for a, _ in m)); c["aider_said_tokens_received"] = int(sum(num(b) for _, b in m))
    tot_s += c["aider_said_tokens_sent"]; tot_r += c["aider_said_tokens_received"]
J["all"]["aider_said_tokens_sent"] = tot_s; J["all"]["aider_said_tokens_received"] = tot_r
P.write_text(json.dumps(J, indent=1))
print(tot_s, tot_r)
