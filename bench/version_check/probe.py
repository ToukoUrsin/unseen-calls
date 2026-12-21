"""Runs aider exactly as installed and prints what Coder.summarize_end did with each finished chat summary.
Nothing in aider is changed: the wrapper calls aider's own function and looks at the chat history before and after."""
import aider
from aider.coders import base_coder

N = {"used": 0, "thrown away": 0, "failed": 0}
real = base_coder.Coder.summarize_end


def summarize_end(self):
    if self.summarizer_thread is None:
        return real(self)
    self.summarizer_thread.join()
    before, got = self.done_messages, bool(self.summarized_done_messages)
    res = real(self)
    N["failed" if not got else ("used" if self.done_messages is not before else "thrown away")] += 1
    return res


base_coder.Coder.summarize_end = summarize_end

from aider.main import main  # noqa: E402

try:
    main()
finally:
    print(f"PROBE aider {aider.__version__}: {N['used'] + N['thrown away']} summaries finished, {N['used']} used, {N['thrown away']} thrown away", flush=True)
