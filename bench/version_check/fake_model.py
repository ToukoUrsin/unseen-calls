"""A stand-in model on localhost (OpenAI chat API): every answer is an edit that adds a file, every summary is one sentence.
No network, no cost. It exists only to push aider's chat history over its budget so that aider summarizes it."""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

n = [0]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        if self.headers.get("transfer-encoding") == "chunked":
            b = b""
            while size := int(self.rfile.readline().strip(), 16): b += self.rfile.read(size); self.rfile.readline()
            self.rfile.readline()
        else: b = self.rfile.read(int(self.headers["content-length"]))
        r = json.loads(b); text = json.dumps(r["messages"]); n[0] += 1
        base = {"id": "x", "created": 1, "model": r["model"]}
        self.send_response(200)
        if r.get("stream"):  # an answer to the user: a search/replace block that writes a new 40-function file
            body = "\n".join(f"def g{n[0]}_{k}(x):\n    return x + {k}  # some filler words to make this long enough" for k in range(40))
            out = f"Here is the change.\n\nf{n[0]}.py\n```python\n<<<<<<< SEARCH\n=======\n{body}\n>>>>>>> REPLACE\n```\n"
            self.send_header("content-type", "text/event-stream"); self.end_headers()
            for delta, end in (({"role": "assistant", "content": out}, None), ({}, "stop")):
                self.wfile.write(b"data: " + json.dumps({**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta, "finish_reason": end}]}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n"); return
        commit = "commit message" in text[:3000].lower()
        msg = "feat: add functions" if commit else "I asked you to write small functions."
        j = json.dumps({**base, "object": "chat.completion", "choices": [{"index": 0, "message": {"role": "assistant", "content": msg}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": len(text) // 4, "completion_tokens": 8, "total_tokens": len(text) // 4 + 8}}).encode()
        self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(j))); self.end_headers(); self.wfile.write(j)


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
