"""Manager view over saved calls: how many resolve, why the rest don't, and where reps need coaching."""
from collections import Counter

from .intents import LANGUAGES
from .metrics import performance
from .wrapup import OUTCOMES

RESOLVED = {"resolved", "refund_requested"}


def share(count, total):
    return round(100 * count / total) if total else 0


def ranked(counter, total):
    return [{"label": label, "count": count, "share": share(count, total)} for label, count in counter.most_common()]


def average(values):
    return round(sum(values) / len(values)) if values else None


def insights(calls, outcomes_labels=OUTCOMES):
    """Aggregate saved call records (newest first). Empty input gives zeroed totals, not an error.
    Outcome labels can be a company's own words (a claim review instead of a refund)."""
    talked = [call for call in calls if call["outcome"] != "no_conversation"]
    total = len(talked)
    outcomes = Counter(call["outcome"] for call in talked)
    unresolved = [call for call in talked if call["outcome"] not in RESOLVED]
    failed_checks = Counter(
        item["label"] for call in talked for item in call["qa"]["checks"] if not item["passed"]
    )
    durations = [call["duration_seconds"] for call in talked if call["duration_seconds"]]
    wrapups = [call["wrapup_seconds"] for call in talked if call.get("wrapup_seconds") is not None]
    return {
        "totals": {
            "calls": total,
            "resolved_share": share(sum(outcomes[key] for key in RESOLVED), total),
            "escalated_share": share(outcomes["escalated"], total),
            "avg_handle_seconds": average(durations),
            "avg_wrapup_seconds": average(wrapups),
            "avg_qa_score": round(sum(call["qa"]["score"] for call in talked) / total) if total else 0,
            "overridden_share": share(sum(call.get("overridden", False) for call in talked), total),
            "open_tickets": sum(1 for call in talked if call.get("ticket")),
        },
        "outcomes": [{"key": key, "label": outcomes_labels[key], "count": outcomes[key], "share": share(outcomes[key], total)}
                     for key in OUTCOMES if key != "no_conversation"],
        "intents": ranked(Counter(call["intent_label"] for call in talked), total),
        "unresolved_reasons": ranked(Counter(call["reason"] for call in unresolved if call["reason"]), len(unresolved)),
        "coaching": ranked(failed_checks, total),
        "performance": performance(talked),
        "languages": ranked(Counter(LANGUAGES.get(language, language) for call in talked for language in call["languages"]), total),
        "calls": [{key: call.get(key) for key in (
            "code", "customer", "intent_label", "outcome", "reason", "duration_seconds", "wrapup_seconds", "ended_at", "ticket", "qa", "summary",
            "notes", "overridden", "case_actions", "turns", "intent",
        )} for call in calls],
    }
