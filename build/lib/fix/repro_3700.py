"""Reproduces the error lines of aider issue #3700 without aider: a model call made while Python is exiting.

    python fix/repro_3700.py              # with litellm installed (aider's Python has it)
    python fix/repro_3700.py --fixed      # same, with fix/aider_counted.py loaded

A tiny local server stands in for the model and counts the requests it answers. A background thread asks it something
while the main thread is already done, the way aider's summary thread does when you quit. Without the fix the server
answers and litellm then raises "cannot schedule new futures after shutdown"; aider would print "Summarization failed"
and ask its next model the same thing.
"""
import http.server, json, sys, threading, time, traceback, pathlib

answered = []


class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                           "choices": [{"index": 0, "message": {"role": "assistant", "content": "a summary"}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(body)))
        self.end_headers(); self.wfile.write(body); answered.append(time.time())

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/v1"
if "--fixed" in sys.argv:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent)); import aider_counted  # noqa: F401,E401
import litellm


def ask(what):
    return litellm.completion(model="openai/m", api_base=BASE, api_key="x", messages=[{"role": "user", "content": what}])


def summary_thread():
    time.sleep(1.0)                      # the main thread has returned by now: Python is shutting down
    try:
        ask("summarize this chat")
        print(f"summary answered and kept (server answered {len(answered)} calls)")
    except Exception as e:
        print(f"Summarization failed: {e}  (server answered {len(answered)} calls)")


ask("hello")                             # a normal call while running
threading.Thread(target=summary_thread).start()
print("main thread done")
