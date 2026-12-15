"""Keep the chat summaries aider pays for (aider 0.86.2).

aider summarizes a long chat history in a background thread (Coder.summarize_start -> summarize_worker) and swaps
the summary in at the next Coder.summarize_end, but only if done_messages is still exactly the list it summarized:

    if self.summarizing_messages == self.done_messages:
        self.done_messages = self.summarized_done_messages

Coder.move_back_cur_messages starts that thread and then, in the same call, appends the edit notice
("I committed the changes with git hash ...") to done_messages, and the next answer adds more. So by the time
summarize_end runs, the history has grown, the comparison fails and the summary is dropped; the history keeps growing,
the next turn summarizes it again, and drops that one too. Sentry shows it (sentry_aider.py records each outcome as an
aider.summary_result span): see the README.

This patch swaps the summary in whenever the summarized messages are still the start of the history, and keeps
the messages that arrived while the summary was being written:

    done_messages = summary + done_messages[len(summarized):]

Load it before aider runs: `sentry_aider.py --keep-summaries ...`, or `import aider_summaries` in your own launcher.
"""
from aider.coders import base_coder


def summarize_end(self):
    if self.summarizer_thread is None:
        return
    self.summarizer_thread.join()
    self.summarizer_thread = None
    old, new = self.summarizing_messages, self.summarized_done_messages
    if old is not None and new and self.done_messages[: len(old)] == old:
        self.done_messages = list(new) + self.done_messages[len(old):]
    self.summarizing_messages = None
    self.summarized_done_messages = []


base_coder.Coder.summarize_end = summarize_end
