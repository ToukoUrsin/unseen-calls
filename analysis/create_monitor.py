"""Creates the Sentry monitor that opens an issue when aider throws away a chat summary it paid for.

    SENTRY_AUTH_TOKEN=... python3 analysis/create_monitor.py ORG PROJECT_SLUG PROJECT_ID

It counts aider.summary_result spans named "summary thrown away" (sentry_aider.py writes them) over the last hour and opens a
medium-priority issue above 0. The live demo's environments are left out, because stock aider runs there on purpose."""
import json, os, sys, urllib.request

org, slug, pid = sys.argv[1:4]
body = {
    "name": "aider paid for a chat summary and threw it away",
    "description": "Fires when an aider.summary_result span says 'summary thrown away'. Live demo environments are left out: stock aider runs there on purpose.",
    "type": "metric_issue", "projectId": pid, "enabled": True, "workflowIds": [], "config": {"detectionType": "static"},
    "dataSources": [{"queryType": 1, "dataset": "events_analytics_platform", "eventTypes": ["trace_item_span"], "aggregate": "count(span.duration)",
                     "query": 'span.op:aider.summary_result span.description:"summary thrown away" !environment:live-summaries !environment:live-summaries-test',
                     "timeWindow": 3600, "environment": None}],
    "conditionGroup": {"logicType": "any", "conditions": [{"type": "gt", "comparison": 0, "conditionResult": 50},     # above 0: medium priority
                                                          {"type": "lte", "comparison": 0, "conditionResult": 0}]},  # back to 0: resolved
}
req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{org}/projects/{slug}/detectors/", data=json.dumps(body).encode(),
                             headers={"Authorization": "Bearer " + os.environ["SENTRY_AUTH_TOKEN"], "Content-Type": "application/json"})
print("monitor", json.load(urllib.request.urlopen(req, timeout=60))["id"])
