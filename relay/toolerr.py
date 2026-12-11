"""Is a tool result a failure? Used by the relay (live) and by analysis/from_sentry.py (rebuilding from Sentry spans).

The first version matched words like "error" anywhere in the first 400 characters of the output. Sentry showed that was wrong:
a file read was marked failed because the file defined a ValueError, and a test run was marked failed because a test failed.
Now only the shape of the result counts:
  unknown_tool     the agent answered that the tool the model asked for does not exist ("Tool 'read' was not available ...")
  bad_args         the model's arguments were not valid JSON, or it named a tool the request did not offer (seen by the relay)
  command_crashed  a shell command the model wrote crashed before it ran (Python traceback or syntax error at the top)
  error_reply      the agent's own error reply ("Error: ..." at the start)
Failing tests are not a tool error: the tool worked and reported the tests.
"""
import re

_UNKNOWN = re.compile(r"^Tool '[^']+' was not available")
_CRASH = re.compile(r'^(Traceback \(most recent call last\)|File "<string>", line \d+)')
_ERR = re.compile(r"^(Error\b|error:|ERROR:)")

def tool_error_kind(output, bad=None):
    o = (output or "").lstrip()
    if _UNKNOWN.match(o): return "unknown_tool"
    if bad: return "bad_args"
    if _CRASH.match(o): return "command_crashed"
    if _ERR.match(o): return "error_reply"
    return None
