"""Run aider with a session cost that counts every call it makes.

Stock aider 0.86.2 leaves two things out of its "Cost: ... session" line:
  1. commit-message and chat-history-summary calls (Model.simple_send_with_retries) are never priced
     (and for Haiku 4.5 they go to the weak model "openrouter/anthropic/claude-haiku-4-5", a name
     with no price in litellm's table, so they are priced here at the main model's price);
  2. streamed replies are priced from a local tokenizer estimate, not the usage the API sends back.
It also fixes the two "Summarization failed ... cannot schedule new futures after shutdown" lines of aider issue #3700.
When you quit while aider is summarizing in the background, the model answers, then litellm fails while handing its
success logging to a thread pool Python has already shut down. aider takes that as a failure and asks its next model
the same thing, so you pay for two answers that are thrown away. Here litellm skips that logging when the pool is gone.

This wrapper fixes all of it without changing aider's files. Same arguments as aider:

    <python that has aider installed> fix/aider_counted.py --model ...
"""
import atexit
import threading

import aider.models as models
from aider.coders import base_coder
from aider.main import main

_lock = threading.Lock()
_local = threading.local()
hidden = {"calls": 0, "cost": 0.0, "pending": []}
_last = []


def _price(model, usage, main=None):
    i = model.info
    if not i.get("input_cost_per_token") and main is not None:
        i = main.info
    return (getattr(usage, "prompt_tokens", 0) or 0) * (i.get("input_cost_per_token") or 0) + (
        getattr(usage, "completion_tokens", 0) or 0
    ) * (i.get("output_cost_per_token") or 0)


class _LLM:
    """Asks for usage on streamed replies; everything else goes to litellm unchanged."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, k):
        return getattr(self._real, k)

    def completion(self, **kw):
        if kw.get("stream"):
            kw["stream_options"] = {"include_usage": True}
        return self._real.completion(**kw)


class _Stream:
    """Passes a streamed reply through and keeps the usage from its last chunk."""

    def __init__(self, inner):
        self.inner, self.usage = inner, None

    def __iter__(self):
        for chunk in self.inner:
            if getattr(chunk, "usage", None):
                self.usage = chunk.usage
            yield chunk


class _Pool:
    """litellm's background thread pool; once Python has shut it down, skip the logging instead of raising."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, k):
        return getattr(self._real, k)

    def submit(self, fn, *a, **kw):
        try:
            return self._real.submit(fn, *a, **kw)
        except RuntimeError:
            return None


models.litellm = _LLM(models.litellm)
import litellm.utils  # noqa: E402

litellm.utils.executor = _Pool(litellm.utils.executor)
_send = models.Model.send_completion
_simple = models.Model.simple_send_with_retries
_calc = base_coder.Coder.calculate_and_show_tokens_and_cost


def send_completion(self, messages, functions, stream, temperature=None):
    h, res = _send(self, messages, functions, stream, temperature)
    if stream:
        return h, _Stream(res)
    if getattr(_local, "hidden", False) and getattr(res, "usage", None):
        with _lock:
            hidden["calls"] += 1
            hidden["pending"].append((self, res.usage))
    return h, res


def simple_send_with_retries(self, messages):
    _local.hidden = True
    try:
        return _simple(self, messages)
    finally:
        _local.hidden = False


def calculate_and_show_tokens_and_cost(self, messages, completion=None):
    with _lock:
        todo, hidden["pending"] = hidden["pending"], []
    add = sum(_price(m, u, self.main_model) for m, u in todo)
    hidden["cost"] += add
    self.total_cost += add
    self.message_cost += add
    _calc(self, messages, completion)
    _last[:] = [self]
    if add:
        self.usage_report += f" (includes ${add:.4f} of commit-message and summary calls)"


@atexit.register
def _report():
    if _last:
        c = _last[0]
        late = sum(_price(m, u, c.main_model) for m, u in hidden["pending"])
        hidden["cost"] += late
        total = c.total_cost + late
        print(f"Session cost counting every call: ${total:.4f}"
              f" ({hidden['calls']} commit-message and summary calls, ${hidden['cost']:.4f})")


models.Model.send_completion = send_completion
models.Model.simple_send_with_retries = simple_send_with_retries
base_coder.Coder.calculate_and_show_tokens_and_cost = calculate_and_show_tokens_and_cost

if __name__ == "__main__":
    raise SystemExit(main())
