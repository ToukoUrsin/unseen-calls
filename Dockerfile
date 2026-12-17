FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 UV_TOOL_BIN_DIR=/usr/local/bin UV_TOOL_DIR=/opt/uv-tools PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install uv && uv tool install --python 3.12 'aider-chat==0.86.2' --with 'sentry-sdk==2.78.0' && aider --version && /opt/uv-tools/aider-chat/bin/python -c "import sentry_sdk, aider"
RUN pip install 'sentry-sdk<3' starlette uvicorn httpx pytest
# Exercism Python exercises from the Aider polyglot benchmark; the live demo offers the ones whose text has no URL
ARG PG_SHA=7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f
RUN git clone -q https://github.com/Aider-AI/polyglot-benchmark /tmp/pg && cd /tmp/pg && git checkout -q $PG_SHA && mkdir -p /app/exercises && \
    for t in beer-song book-store bottle-song dominoes list-ops pig-latin react robot-name scale-generator zebra-puzzle; do cp -r python/exercises/practice/$t /app/exercises/; done && rm -rf /tmp/pg
WORKDIR /app
COPY relay/relay.py relay/toolerr.py bench/bare.py web/server.py web/verify.py sentry_aider.py ./
COPY fix/aider_summaries.py ./fix/
COPY web/static ./static
COPY docs/img ./static/img
ENV RELAY_LOG=/tmp/relay.jsonl FORCE_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b LIVE_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b LIVE_TIMEOUT=480 SENTRY_ENV=live PORT=8080 FALLBACK_MODEL= PRIMARY_WAIT=30 UPSTREAM_CONCURRENCY=8 CALL_WAIT=120 MAX_RETRIES=3 LIVE_MAX_TOKENS=8000 PRIMARY_COOLDOWN=120 AIDER_PY=/opt/uv-tools/aider-chat/bin/python NO_THINK=1 AIDER_MODEL_NAME=nemotron-3.5-lightning
EXPOSE 8080
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--log-level", "warning"]
