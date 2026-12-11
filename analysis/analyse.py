"""Turn a sweep's out/ (results.jsonl from the relay's /end, relay.jsonl per model call) into numbers.json.
Usage: python3 analysis/analyse.py OUT_DIR [OUT_DIR ...] > numbers.json
Every number in the README, the post and the web page comes from this file.
"""
import json, random, re, statistics as st, sys
from collections import defaultdict

def load(dirs):
    runs, calls = [], []
    for d in dirs:
        for line in open(d + "/results.jsonl"):
            line = line.strip()
            if line.startswith("{"):
                try: runs.append(json.loads(line))
                except Exception: pass
        for line in open(d + "/relay.jsonl"):
            try: j = json.loads(line)
            except Exception: continue
            if "END" not in j: calls.append(j)
    return runs, calls

def k(x):  # "43k" -> 43000
    x = x.strip(); return float(x[:-1]) * 1000 if x.endswith("k") else float(x)

def self_report(s):
    sent = rec = 0.0
    for m in re.finditer(r"Tokens: ([0-9.]+k?) sent, ([0-9.]+k?) received", s or ""):
        sent += k(m.group(1)); rec += k(m.group(2))
    return (sent, rec) if s else (None, None)

def boot_ci(xs, f=st.mean, n=10000, seed=7):
    rnd = random.Random(seed); m = len(xs)
    if m < 2: return [None, None]
    bs = sorted(f([xs[rnd.randrange(m)] for _ in range(m)]) for _ in range(n))
    return [bs[int(0.025 * n)], bs[int(0.975 * n) - 1]]

def main(dirs):
    runs, calls = load(dirs)
    by = defaultdict(list)
    for r in runs: by[r["harness"]].append(r)
    lanes = {}
    for h, rs in sorted(by.items()):
        tin = sum(r.get("in_tok", 0) for r in rs); tout = sum(r.get("out_tok", 0) for r in rs)
        hid = sum(r.get("hidden_in_tok", 0) for r in rs)
        lanes[h] = dict(runs=len(rs), solved=sum(1 for r in rs if r.get("passed")),
                        exit_nonzero_but_solved=sum(1 for r in rs if r.get("passed") and r.get("exit_code") not in (0, None)),
                        test_file_modified=sum(1 for r in rs if r.get("test_file_modified")),
                        input_tokens=tin, output_tokens=tout, hidden_input_tokens=hid,
                        hidden_share_of_input=(hid / tin if tin else 0),
                        median_input_tokens_per_run=st.median([r.get("in_tok", 0) for r in rs]),
                        calls=sum(r.get("calls", 0) for r in rs), hidden_calls=sum(r.get("hidden_calls", 0) for r in rs),
                        tool_calls=sum(r.get("tool_calls", 0) for r in rs), tool_errors=sum(r.get("tool_errors", 0) for r in rs),
                        bad_tool_calls=sum(r.get("bad_tool_calls", 0) for r in rs),
                        upstream_429_absorbed=sum(r.get("upstream_429", 0) for r in rs))
    # paired per task (and rep) comparisons
    key = lambda r: (r.get("task"), r.get("rep"))
    idx = {h: {key(r): r for r in rs} for h, rs in by.items()}
    pairs = {}
    def paired(a, b, metric):
        common = sorted(set(idx.get(a, {})) & set(idx.get(b, {})))
        d = [metric(idx[a][c]) - metric(idx[b][c]) for c in common]
        return dict(n=len(d), mean_diff=(st.mean(d) if d else None), ci95=boot_ci(d), cases=[list(c) for c in common])
    for h in by:
        if h != "bare":
            pairs[f"{h}_minus_bare_input_tokens"] = paired(h, "bare", lambda r: r.get("in_tok", 0))
    if "aider" in by and "aider-fix" in by:
        pairs["aider_minus_aider_fix_input_tokens"] = paired("aider", "aider-fix", lambda r: r.get("in_tok", 0))
        pairs["aider_minus_aider_fix_solved"] = paired("aider", "aider-fix", lambda r: 1 if r.get("passed") else 0)
    # what aider told its user vs what the trace counted
    gap = []
    for r in by.get("aider", []) + by.get("aider-fix", []):
        s, _ = self_report(r.get("self_report"))
        if s is not None: gap.append(dict(lane=r["harness"], task=r.get("task"), rep=r.get("rep"), self_reported_sent=s,
                                          traced_input=r.get("in_tok", 0), trace_id=r.get("trace_id")))
    diffs = [g["traced_input"] - g["self_reported_sent"] for g in gap]
    out = dict(lanes=lanes, paired=pairs,
               aider_self_report_vs_trace=dict(n=len(gap), mean_unreported=(st.mean(diffs) if diffs else None), ci95=boot_ci(diffs),
                                               total_self_reported=sum(g["self_reported_sent"] for g in gap),
                                               total_traced=sum(g["traced_input"] for g in gap), runs=gap),
               calls_by_kind={}, n_runs=len(runs), n_calls=len(calls))
    kinds = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for c in calls:
        kinds[c.get("h")][c.get("kind", "agent_step")][0] += 1
        kinds[c.get("h")][c.get("kind", "agent_step")][1] += c.get("in_tok", 0) or 0
    out["calls_by_kind"] = {h: {kk: dict(calls=v[0], input_tokens=v[1]) for kk, v in d.items()} for h, d in kinds.items()}
    out["runs"] = [{x: r.get(x) for x in ("harness", "task", "rep", "passed", "tests_passed", "tests_failed", "exit_code", "in_tok",
                                          "out_tok", "hidden_in_tok", "calls", "hidden_calls", "tool_calls", "trace_id", "wall_s")} for r in runs]
    json.dump(out, sys.stdout, indent=1)

if __name__ == "__main__":
    main(sys.argv[1:])
