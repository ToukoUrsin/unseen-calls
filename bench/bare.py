
# Baseline "no harness": one chat call with instructions + stub + tests, write the returned code block.
import json, os, re, sys, urllib.request
base, model, stub, test, prompt = sys.argv[1:6]
msg = open(prompt).read() + "\n\n# " + stub + "\n" + open(stub).read() + "\n\n# " + test + "\n" + open(test).read() + \
      "\n\nReply with the complete contents of " + stub + " in one python code block."
body = {"model": model, "messages": [{"role": "user", "content": msg}]}
req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
for i in range(6):
    try:
        r = json.load(urllib.request.urlopen(req, timeout=3000)); break
    except urllib.error.HTTPError as e:
        if e.code == 429: import time; time.sleep(5 * 2 ** i); continue
        raise
txt = r["choices"][0]["message"]["content"] or ""
blocks = re.findall(r"```(?:python)?\n(.*?)```", txt, re.S)
if blocks: open(stub, "w").write(max(blocks, key=len))
print(r.get("usage"))
