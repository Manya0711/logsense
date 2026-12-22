"""Static domain knowledge per error category.

Used for (a) the potential-impact label stored with each anomaly and (b) the
rule-based explanation fallback. Every cause here is phrased as a hypothesis;
every step is a read-only investigation, never an automatic action.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CategoryKnowledge:
    label: str
    impact: str
    causes: tuple[tuple[str, str], ...]  # (cause, rationale)
    steps: tuple[str, ...]


KNOWLEDGE: dict[str, CategoryKnowledge] = {
    "DB_CONNECTION": CategoryKnowledge(
        label="Database connectivity failure",
        impact="Requests that need the database may fail or slow down; data writes may be lost if not retried.",
        causes=(
            ("Connection pool exhausted", "Pool exhaustion produces repeated connection errors under load."),
            ("Database host unavailable or restarting", "Refused/unreachable errors are typical when the DB is down."),
            ("Network or DNS issue between service and database", "Intermittent connectivity causes resets and timeouts."),
        ),
        steps=(
            "Check database health and recent restarts in the database's own logs.",
            "Compare active connections against the configured pool size for the affected service.",
            "Look for slow or long-running queries holding connections around the event time.",
            "Verify network reachability from the service host to the database endpoint.",
        ),
    ),
    "AUTH_FAILURE": CategoryKnowledge(
        label="Authentication/authorisation failure",
        impact="Users may be locked out; a burst of failures can indicate credential-stuffing or brute-force attempts.",
        causes=(
            ("Invalid or expired credentials/tokens", "Most auth failures come from expired sessions or wrong credentials."),
            ("Brute-force or credential-stuffing attempt", "Many failures in a short window from few sources fit this pattern."),
            ("Misconfigured identity provider or signing key rotation", "Sudden failures for all users suggest a config change."),
        ),
        steps=(
            "Count failures per source IP/user in the surrounding window.",
            "Check whether successful logins also dropped (systemic) or only some users fail (targeted).",
            "Review recent changes to auth configuration, secrets or key rotation.",
            "Consider rate limiting or temporary blocking only after a human confirms the pattern.",
        ),
    ),
    "HTTP_5XX": CategoryKnowledge(
        label="Server-side HTTP error",
        impact="Client requests are failing; user-facing features backed by this service may be unavailable.",
        causes=(
            ("Unhandled exception in the service", "5xx responses usually mean the server failed to process a valid request."),
            ("Failing downstream dependency", "Errors often propagate from a database or another service."),
            ("Recent deployment introduced a regression", "A spike right after a release suggests a code change."),
        ),
        steps=(
            "Find the stack trace or error detail logged for the same request/time.",
            "Check whether the error rate started at a deployment or config change.",
            "Inspect dependencies the endpoint calls for errors at the same time.",
        ),
    ),
    "TIMEOUT": CategoryKnowledge(
        label="Operation timeout",
        impact="Requests are slow or failing; upstream callers may retry and amplify load.",
        causes=(
            ("Slow downstream dependency", "Timeouts typically occur waiting on another service or database."),
            ("Resource saturation (CPU, threads, connections)", "Saturated services cannot respond within the deadline."),
            ("Timeout configured too low for the workload", "Consistent timeouts at the same duration suggest a config limit."),
        ),
        steps=(
            "Compare latency of the affected service before and during the event window.",
            "Identify which dependency call is timing out from surrounding log lines.",
            "Check resource utilisation (CPU, memory, thread/connection pools) at that time.",
        ),
    ),
    "MEMORY": CategoryKnowledge(
        label="Memory exhaustion",
        impact="The process may crash or be killed and restarted, dropping in-flight work.",
        causes=(
            ("Memory leak", "Steadily increasing memory followed by OOM points to a leak."),
            ("Unusually large request or batch", "A single large payload can exceed the memory limit."),
            ("Memory limit set too low for the workload", "OOMs under normal load suggest under-provisioning."),
        ),
        steps=(
            "Check memory usage trend of the process/container before the event.",
            "Look for container restarts or OOM-kill events around the same time.",
            "Identify any large requests or jobs that started shortly before.",
        ),
    ),
    "OTHER": CategoryKnowledge(
        label="Application error",
        impact="Impact depends on the affected feature; investigate the surrounding events to scope it.",
        causes=(
            ("Application-level error condition", "The service logged an error not matching a known category."),
            ("Unexpected input or state", "Rare messages often reflect edge cases in input or state."),
        ),
        steps=(
            "Read the surrounding log lines from the same service for context.",
            "Check whether the same message occurred before and how often.",
            "Correlate with deployments or configuration changes at that time.",
        ),
    ),
}

GENERIC = CategoryKnowledge(
    label="Unusual event",
    impact="No error was logged; the event is statistically unusual and may indicate a change in behaviour.",
    causes=(
        ("Rare but legitimate operation", "Infrequent admin or batch operations look unusual statistically."),
        ("Change in traffic or system behaviour", "New message types or rates can follow deployments or load changes."),
    ),
    steps=(
        "Review the surrounding events from the same service.",
        "Check whether the event corresponds to a known scheduled job or admin action.",
    ),
)


def knowledge_for(category: str | None) -> CategoryKnowledge:
    return KNOWLEDGE.get(category or "", GENERIC)


def assess_impact(category: str | None, level: str) -> str:
    """Short impact statement for an anomaly (severity-prefixed)."""
    severity = {"CRITICAL": "High", "ERROR": "Medium", "WARNING": "Low"}.get(level, "Low")
    return f"{severity}: {knowledge_for(category).impact}"
