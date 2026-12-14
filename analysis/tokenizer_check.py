"""Why aider counts its own answers low: aider estimates the tokens of a streamed reply itself (base_coder.py#L2016),
with Model.token_count, which calls litellm.token_counter, and for Claude models that counter falls back to an older
Claude tokenizer. This compares it with Anthropic's own count for Claude Haiku 4.5, the free
/v1/messages/count_tokens endpoint (call it on api.anthropic.com directly; a proxy may answer it with its own estimate), on the text aider actually sends: its system
prompts (from the installed aider 0.86.2) and the twelve chats' Exercism files (polyglot-benchmark at the pinned commit).

  ANTHROPIC_API_KEY=... [ANTHROPIC_API_BASE=https://api.anthropic.com] python3 analysis/tokenizer_check.py > web/static/data/tokenizer_check.json
Needs aider-chat 0.86.2 (and its litellm) in the same Python."""
import json, os, sys, urllib.request
import litellm
from aider.models import Model
from aider.coders import editblock_prompts, base_prompts
from aider import prompts as aider_prompts

SHA = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
RAW = f"https://raw.githubusercontent.com/Aider-AI/polyglot-benchmark/{SHA}/python/exercises/practice/"
TASKS = ["wordy", "bowling", "grep", "list-ops", "go-counting", "book-store", "zebra-puzzle", "rest-api", "forth", "react", "poker", "sgf-parsing"]
MODEL = "claude-haiku-4-5-20251001"
BASE = os.environ.get("ANTHROPIC_API_BASE", "https://api.anthropic.com").rstrip("/")

def anthropic_count(text):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": text}]}).encode()
    req = urllib.request.Request(BASE + "/v1/messages/count_tokens", data=body, headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))["input_tokens"]

def fetch(url):
    return urllib.request.urlopen(url, timeout=60).read().decode()

texts = {}
p = editblock_prompts.EditBlockPrompts()
texts["aider: main system prompt"] = p.main_system + "\n" + p.system_reminder
texts["aider: example messages"] = "\n".join(m["content"] for m in p.example_messages)
texts["aider: commit message prompt"] = aider_prompts.commit_system
texts["aider: summary prompt"] = aider_prompts.summarize
for t in TASKS:
    s = t.replace("-", "_")
    try:
        texts[f"{t}: instructions + stub + tests"] = fetch(RAW + f"{t}/.docs/instructions.md") + "\n" + fetch(RAW + f"{t}/{s}.py") + "\n" + fetch(RAW + f"{t}/{s}_test.py")
    except Exception as e:
        print("skip", t, e, file=sys.stderr)

AIDER = Model("anthropic/" + MODEL)
base = anthropic_count("x")   # the message wrapper's own tokens, taken off every count
rows = []
for name, text in texts.items():
    est = AIDER.token_count(text)   # what aider calls when a streamed reply carries no usage
    real = anthropic_count(text) - base
    rows.append({"text": name, "chars": len(text), "aider_estimate": est, "anthropic_count": real, "anthropic_per_aider": round(real / est, 3)})
tot_e = sum(r["aider_estimate"] for r in rows); tot_a = sum(r["anthropic_count"] for r in rows)
print(json.dumps({"model": MODEL, "litellm": litellm.__version__ if hasattr(litellm, "__version__") else "1.81.10",
                  "polyglot_benchmark_commit": SHA, "rows": rows,
                  "total": {"aider_estimate": tot_e, "anthropic_count": tot_a, "anthropic_per_aider": round(tot_a / tot_e, 3)}}, indent=1))
