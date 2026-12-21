"""Run aider with Sentry Agent Tracing, in process. Same arguments as aider.

    SENTRY_DSN=... python sentry_aider.py --model anthropic/claude-haiku-4-5 [aider args]

Sentry's own LiteLLM integration opens a gen_ai.chat span for every model call aider makes (tokens, model, prompt and
reply; a summary call cut off when aider quits has no token count, see aider issue #3700). This file adds what only aider knows, so Sentry can tell the calls apart:

  invoke_agent aider                       one span per message you send; the calls you see (a command that calls
                                           no model, like /add or /clear, becomes a plain function span instead)
  invoke_agent aider: commit messages      the call that writes each git commit message (never shown to you)
  invoke_agent aider: chat summaries       background summaries of the chat history (never shown to you)
  execute_tool edit files / git commit / run tests / lint

An exception in a model call (for example the litellm shutdown error behind aider issue #3700) becomes a Sentry
issue on the same trace. --count-every-call also loads fix/aider_counted.py, so aider's own cost line counts
every call. Nothing aider sends to the model changes.
"""
import atexit
import os
import sys

import contextvars

import sentry_sdk
import sentry_sdk.integrations.litellm as sentry_litellm
from sentry_sdk.integrations.litellm import LiteLLMIntegration
from sentry_sdk.integrations.httpx import HttpxIntegration
from sentry_sdk.integrations.stdlib import StdlibIntegration
try:  # litellm calls OpenAI-compatible endpoints through the openai package; one span per call is enough (LiteLLM's)
    from sentry_sdk.integrations.openai import OpenAIIntegration
    _NO_DUP = [OpenAIIntegration()]
except Exception:
    _NO_DUP = []

# Which part of aider is making the model call: "answer" (you see it), "commit message" or "summary" (you don't).
KIND = contextvars.ContextVar("aider_call_kind", default="answer")
CONV = os.environ.get("SENTRY_CONVERSATION_ID") or "aider"
_litellm_input = sentry_litellm._input_callback
ANSWER_CALLS = [0]  # model calls made for answers; a message that made none (/add, /clear, /test) is not an agent run
_CALLS_AT_START = {}


def _input_callback(kwargs):
    """Sentry's LiteLLM integration opens the chat span here; label it with the part of aider that made the call."""
    _litellm_input(kwargs)
    span, kind = sentry_litellm._peek_span(kwargs), KIND.get()
    if kind == "answer":
        ANSWER_CALLS[0] += 1
    if span is not None:
        span.set_data("aider.call_kind", kind)
        span.set_data("aider.shown_to_user", kind == "answer")
        span.set_data("gen_ai.conversation.id", CONV)
        if kind != "answer":
            span.description = f"{span.description} · {kind}, not shown to you"


sentry_litellm._input_callback = _input_callback  # before init: setup_once registers this function with litellm

COUNT = "--count-every-call" in sys.argv
if COUNT:
    sys.argv.remove("--count-every-call")
KEEP = "--keep-summaries" in sys.argv   # fix/aider_summaries.py: use the summaries aider pays for
if KEEP:
    sys.argv.remove("--keep-summaries")

sentry_sdk.init(
    dsn=os.environ["SENTRY_DSN"],
    environment=os.environ.get("SENTRY_ENV", "aider"),
    traces_sample_rate=1.0,
    send_default_pii=True,  # prompts and replies on the spans
    integrations=[LiteLLMIntegration(include_prompts=True)],
    disabled_integrations=[StdlibIntegration(), HttpxIntegration()] + _NO_DUP,  # no subprocess/http spans: the trace is the agent's calls and tools
)

if COUNT:
    try:  # run from a checkout
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fix"))
        import aider_counted  # noqa: F401  (patches aider on import; fix/aider_counted.py)
    except ImportError:  # installed with pip
        from fix import aider_counted  # noqa: F401

if KEEP:
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fix"))
        import aider_summaries  # noqa: F401
    except ImportError:
        from fix import aider_summaries  # noqa: F401

import aider.models as models  # noqa: E402
from aider import commands, repo  # noqa: E402
from aider.coders import base_coder  # noqa: E402
from aider.main import main  # noqa: E402

SESSION = sentry_sdk.start_transaction(op="function", name=os.environ.get("SENTRY_SESSION_NAME", "aider session"))
SESSION.__enter__()


def agent_span(name, hidden):
    s = sentry_sdk.start_span(op="gen_ai.invoke_agent", name=f"invoke_agent {name}")
    s.set_data("gen_ai.operation.name", "invoke_agent")
    s.set_data("gen_ai.agent.name", name)
    s.set_data("gen_ai.conversation.id", CONV)
    s.set_data("aider.shown_to_user", not hidden)
    if not hidden:
        _CALLS_AT_START[id(s)] = ANSWER_CALLS[0]
    return s


def tool_span(name):
    s = sentry_sdk.start_span(op="gen_ai.execute_tool", name=f"execute_tool {name}")
    s.set_data("gen_ai.operation.name", "execute_tool")
    s.set_data("gen_ai.tool.name", name)
    s.set_data("gen_ai.conversation.id", CONV)
    return s


def wrap(cls, attr, make_span, after=None, kind=None):
    real = getattr(cls, attr)

    def wrapped(*a, **kw):
        tok = KIND.set(kind) if kind else None
        try:
            with make_span() as span:
                res = real(*a, **kw)
                if after:
                    after(span, a, kw, res)
                return res
        finally:
            if tok is not None:
                KIND.reset(tok)

    setattr(cls, attr, wrapped)


def _run_one_after(span, a, kw, res):
    coder = a[0]
    if ANSWER_CALLS[0] == _CALLS_AT_START.pop(id(span), -1):  # a command, no model call: keep it off Sentry's Agents page
        span.op, span.description = "function", "aider command (no model call)"
        for k in ("gen_ai.operation.name", "gen_ai.agent.name"):
            span._data.pop(k, None)
    span.set_data("aider.session_cost_usd", round(getattr(coder, "total_cost", 0.0), 6))
    span.set_data("aider.usage_report", getattr(coder, "usage_report", None))


wrap(base_coder.Coder, "run_one", lambda: agent_span("aider", hidden=False), _run_one_after, kind="answer")
wrap(repo.GitRepo, "get_commit_message", lambda: agent_span("aider: commit messages", hidden=True), kind="commit message")
wrap(base_coder.Coder, "summarize_worker", lambda: agent_span("aider: chat summaries", hidden=True), kind="summary")
wrap(base_coder.Coder, "apply_updates", lambda: tool_span("edit files"))
wrap(repo.GitRepo, "commit", lambda: tool_span("git commit"))
wrap(base_coder.Coder, "lint_edited", lambda: tool_span("lint"))


def _test_after(span, a, kw, res):
    span.set_data("gen_ai.tool.output", str(res)[-2000:] if res else "")
    if res:  # aider returns the test output only when the tests failed
        span.set_status("internal_error")


wrap(commands.Commands, "cmd_test", lambda: tool_span("run tests"), _test_after)

_simple = models.Model.simple_send_with_retries


def simple_send_with_retries(self, messages):
    try:
        return _simple(self, messages)
    except Exception as e:  # aider catches these and moves on; Sentry keeps them, on this trace
        sentry_sdk.capture_exception(e)
        raise


models.Model.simple_send_with_retries = simple_send_with_retries

_summarize_end = base_coder.Coder.summarize_end


def summarize_end(self):
    """Record whether aider used the summary it paid for: a span per outcome, aider.summary_kept true or false."""
    if self.summarizer_thread is None:
        return _summarize_end(self)
    self.summarizer_thread.join()
    before, n_before, n_summarized = self.done_messages, len(self.done_messages), len(self.summarizing_messages or [])
    got = bool(self.summarized_done_messages)
    res = _summarize_end(self)
    kept = self.done_messages is not before
    with sentry_sdk.start_span(op="aider.summary_result", name="summary used" if kept else ("summary thrown away" if got else "summary failed")) as s:
        s.set_data("aider.summary_kept", kept)
        s.set_data("aider.summary_returned", got)
        s.set_data("aider.history_messages_before", n_before)
        s.set_data("aider.history_messages_summarized", n_summarized)
        s.set_data("aider.history_messages_after", len(self.done_messages))
        s.set_data("gen_ai.conversation.id", CONV)
    return res


base_coder.Coder.summarize_end = summarize_end


@atexit.register
def _close():
    SESSION.__exit__(None, None, None)
    sentry_sdk.flush(timeout=20)


def cli():
    """Console entry point (pip install .): aider-sentry [aider args]."""
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
