"""Moves the earlier proxy-run sections out of README.md into docs/earlier-proxy-runs.md, so the README keeps one study.
python3 analysis/build_readme.py web/static/data/numbers.json > README.md && python3 analysis/split_readme.py"""
import re, pathlib
R = pathlib.Path(__file__).resolve().parents[1]
md = (R / "README.md").read_text()
a = md.index("## Earlier: the same twelve task lists through the tracing proxy")
b = md.index("## An open-weight model aider doesn't know, three agents, through the relay")
part = md[a:b]
(R / "docs" / "earlier-proxy-runs.md").write_text("# Earlier runs through the tracing proxy\n\nBefore sentry_aider.py traced aider in process, the same twelve task lists ran through a small relay (relay/relay.py) that sends every model call to Sentry. These runs are kept for reference; the post and the README's main numbers come from the in-process runs.\n\n" + part.replace("## ", "## ", 1))
md = md[:a] + "## Earlier runs\n\nThe same twelve task lists also ran earlier through the tracing relay, before the in-process integration: [docs/earlier-proxy-runs.md](docs/earlier-proxy-runs.md).\n\n" + md[b:]
(R / "README.md").write_text(md)
print("README", len(md.split()), "words")
