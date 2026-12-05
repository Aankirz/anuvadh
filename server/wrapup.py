"""After the call: what happened, what was promised, who follows up, and how the rep handled it.

The draft is computed from the call itself (turns, lookups, case actions). The rep confirms or edits
the outcome before it is saved, so a person always signs off on the record.
"""
import re
from datetime import datetime

from fastapi import HTTPException

from .food_safety import food_safety_context
from .intents import DECLINED_REFUND, ESCALATION_WORDS, REFUND_INTENTS, Intent

OUTCOMES = {
    "resolved": "Resolved on the call",
    "refund_requested": "Refund requested",
    "escalated": "Escalated to a supervisor",
    "follow_up": "Needs follow-up",
    "no_conversation": "No conversation",
}
TICKET_OUTCOMES = {"refund_requested", "escalated", "follow_up"}
INTENT_LABELS = {
    Intent.FOOD_SAFETY: "Food safety report",
    Intent.FOOD_SAFETY_RETRACTED: "Food safety report (retracted)",
    Intent.REVIEW_ESCALATION: "Supervisor review",
    Intent.WITHDRAW_ESCALATION: "Escalation withdrawn",
    Intent.CHECK_REFUND: "Refund request",
    Intent.REFUND_STATUS: "Refund status",
    Intent.CHECK_DELIVERY: "Missing delivery",
    Intent.CONFIRM_ORDER: "Order not identified",
    Intent.ORDER_NUMBER: "Order lookup",
    Intent.ORDER_IN_TRANSIT: "Order on the way",
}
# Most serious first: the call is filed under the most serious thing the customer raised.
INTENT_PRIORITY = [
    Intent.FOOD_SAFETY, Intent.REVIEW_ESCALATION, Intent.CHECK_REFUND, Intent.REFUND_STATUS,
    Intent.CHECK_DELIVERY, Intent.CONFIRM_ORDER, Intent.ORDER_IN_TRANSIT, Intent.ORDER_NUMBER, Intent.WITHDRAW_ESCALATION,
    Intent.FOOD_SAFETY_RETRACTED,
]
TICKET_ROUTES = {
    Intent.FOOD_SAFETY: ("Food safety", "urgent", 4),
    Intent.REVIEW_ESCALATION: ("Supervisor desk", "high", 24),
}
DEFAULT_ROUTE = ("Refunds", "normal", 48)
FOLLOW_UP_ROUTE = ("Customer care", "normal", 24)
SLOW_REPLY_SECONDS = 45
ACTION_INTENTS = REFUND_INTENTS | {Intent.REVIEW_ESCALATION, Intent.FOOD_SAFETY}

GREETING = re.compile(r"\b(hello|hi|namaste|namaskara|vanakkam|thank you for calling|good (morning|afternoon|evening)|welcome)\b", re.I)
EMPATHY = re.compile(r"\b(sorry|apologi[sz]e|understand|i hear you|that must|frustrating)\b", re.I)
NEXT_STEP = re.compile(r"\b(i('| wi)ll|we('| wi)ll|update|within|by (today|tomorrow)|next step|review|submitted|raised|escalat)", re.I)
OVERPROMISE = re.compile(r"\b(guarantee[d]?|definitely (get|refund)|100 ?%|promise you|right away you will get)\b", re.I)
ORDER_MENTION = re.compile(r"\b(QB[- ]?\d{4}|order (number|id))\b", re.I)


def customer_asked_for_supervisor(session):
    text = " ".join(turn["text"] for turn in session["turns"] if turn["speaker"] == "customer").casefold()
    return any(word in text for word in ESCALATION_WORDS)


def primary_intent(session):
    """The most serious thing the customer raised and still stands by. A supervisor review the customer did not ask for
    (the rep said "supervisor", or the refund was over the limit) is filed as the refund it came from."""
    intents = set(session.get("intents", []))
    latest = session.get("lookup", {}).get("intent")
    escalated = any(action["kind"] == "escalate" for action in session.get("case_actions", []))
    # A food-safety report the customer took back is not what the call is filed under,
    # unless a case was already opened for it. A case opened for a refund does not count.
    food_case = any(action["kind"] == "escalate" and action.get("intent") == Intent.FOOD_SAFETY
                    for action in session.get("case_actions", []))
    if food_safety_context(session["turns"])[0] is None and not food_case:
        intents -= {Intent.FOOD_SAFETY}
    if latest in {Intent.FOOD_SAFETY_RETRACTED, Intent.WITHDRAW_ESCALATION} and not escalated:
        intents -= {Intent.REVIEW_ESCALATION}
    if Intent.REVIEW_ESCALATION in intents and not customer_asked_for_supervisor(session):
        intents = (intents - {Intent.REVIEW_ESCALATION}) | {Intent.CHECK_REFUND}
    ranked = [intent for intent in INTENT_PRIORITY if intent in intents]
    return ranked[0] if ranked else None


def suggested_outcome(session, intent):
    actions = {record["kind"] for record in session.get("case_actions", [])}
    if not any(turn["speaker"] == "customer" for turn in session["turns"]):
        return "no_conversation"
    if "escalate" in actions or intent == Intent.FOOD_SAFETY:
        return "escalated"
    if "refund" in actions:
        return "refund_requested"
    # Questions answered on the spot: a withdrawal, the order number, or an order that is still on its way.
    if intent in {Intent.WITHDRAW_ESCALATION, Intent.FOOD_SAFETY_RETRACTED, Intent.ORDER_NUMBER,
                  Intent.ORDER_IN_TRANSIT, None}:
        return "resolved"
    return "follow_up"


def unresolved_reason(session, intent, outcome):
    """Why the call did not close on the spot, in words a manager can act on."""
    if outcome in {"resolved", "no_conversation"}:
        return None
    lookup = session.get("lookup", {})
    if intent == Intent.FOOD_SAFETY:
        return "Food safety reports need a supervisor"
    if lookup.get("status") == "error":
        return "Lookup failed during the call"
    if intent == Intent.CONFIRM_ORDER or lookup.get("missing_order"):
        return "Order could not be identified"
    if outcome == "escalated":
        return "Customer asked for a supervisor" if customer_asked_for_supervisor(session) else "Refund needs supervisor approval"
    if outcome == "refund_requested":
        return "Refund awaiting payment review"
    return "Next step not taken on the call"


def seconds_between(start, end):
    return max(0, int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()))


def reply_gaps(turns):
    """Seconds between each customer turn and the rep's next turn."""
    gaps, waiting_since = [], None
    for turn in turns:
        if turn["speaker"] == "customer" and waiting_since is None:
            waiting_since = turn["at"]
        elif turn["speaker"] == "rep" and waiting_since is not None:
            gaps.append(seconds_between(waiting_since, turn["at"]))
            waiting_since = None
    return gaps


def check(key, label, passed, tip, weight=1):
    return {"key": key, "label": label, "passed": bool(passed), "tip": None if passed else tip, "weight": weight}


def customer_withdrew(session):
    latest = session.get("lookup", {}).get("intent")
    declined = any(phrase in turn["text"].casefold() for turn in session["turns"] if turn["speaker"] == "customer"
                   for phrase in DECLINED_REFUND)
    return declined or latest in {Intent.WITHDRAW_ESCALATION, Intent.FOOD_SAFETY_RETRACTED}


def scorecard(session, intent, live=False):
    """Rule-based QA on every call (not a sample). Each failed check comes with a coaching tip."""
    rep_turns = [turn for turn in session["turns"] if turn["speaker"] == "rep"]
    rep_text = " ".join(turn["text"] for turn in rep_turns)
    actions = session.get("case_actions", [])
    # A request the customer later withdrew needs no action; a closing "okay, thanks" does not withdraw it.
    needed_action = intent in ACTION_INTENTS and not customer_withdrew(session)
    gaps = reply_gaps(session["turns"])
    checks = [
        check("greeting", "Opened the call warmly", rep_turns and GREETING.search(rep_turns[0]["text"]),
              "Open with a greeting and your name before the problem."),
        check("verify", "Confirmed the order", ORDER_MENTION.search(rep_text) or any(a.get("order_id") for a in actions),
              "Read the order number back to the customer before acting.", 2),
        check("empathy", "Acknowledged the problem", EMPATHY.search(rep_text),
              "Acknowledge the problem (for example, “I’m sorry your order didn’t arrive”)."),
        check("action", "Took the recommended action", actions or not needed_action,
              "Record the refund or escalation Agent assist recommended before ending the call.", 3),
        check("next_step", "Told the customer what happens next", NEXT_STEP.search(rep_text),
              "Close with the next step and when they will hear back."),
        check("policy", "Made no promises outside policy", not OVERPROMISE.search(rep_text),
              "Avoid guarantees; quote the policy wording instead.", 2),
        check("pace", "Replied without long silences", not gaps or max(gaps) <= SLOW_REPLY_SECONDS,
              f"Keep replies under {SLOW_REPLY_SECONDS} seconds; say you are checking if you need time."),
    ]
    if not rep_turns and not live:  # a call the rep never spoke on is scored only on what they did
        checks = [item for item in checks if item["key"] in {"action", "policy"}]
    total = sum(item["weight"] for item in checks)
    earned = sum(item["weight"] for item in checks if item["passed"])
    return {"score": round(100 * earned / total) if total else 0, "checks": checks,
            "avg_reply_seconds": round(sum(gaps) / len(gaps)) if gaps else None}


def live_checklist(session):
    """The same checks as the scorecard, shown during the call so gaps get fixed before hang-up."""
    return [{key: item[key] for key in ("key", "label", "passed", "tip")} for item in scorecard(session, primary_intent(session), live=True)["checks"]]


def ticket_for(code, intent, outcome, session, summary):
    if outcome not in TICKET_OUTCOMES:
        return None
    team, priority, sla_hours = TICKET_ROUTES.get(intent) or (FOLLOW_UP_ROUTE if outcome == "follow_up" else DEFAULT_ROUTE)
    orders = sorted({action["order_id"] for action in session.get("case_actions", [])} | order_ids(session))
    return {
        "id": f"TKT-{code}", "team": team, "priority": priority, "sla_hours": sla_hours,
        "title": INTENT_LABELS.get(intent, "Customer follow-up"), "orders": orders,
        "case_actions": [action["id"] for action in session.get("case_actions", [])], "summary": summary,
    }


def order_ids(session):
    evidence = session.get("lookup", {}).get("evidence", [])
    return set(session.get("orders", [])) | {item["data"]["id"] for item in evidence if item["kind"] == "order"}


def summarize(customer, intent, outcome, session):
    orders = sorted(order_ids(session) | {a["order_id"] for a in session.get("case_actions", [])})
    order = f" about order {', '.join(orders)}" if orders else ""
    raised = INTENT_LABELS.get(intent, "General question")
    done = "; ".join(
        f"{'refund request' if a['kind'] == 'refund' else 'escalation'} {a['id']} recorded"
        for a in session.get("case_actions", [])
    )
    sentences = [f"{customer['name']} ({customer['tier']}, {customer['city']}) called. Reason: {raised}{order}."]
    if done:
        sentences.append(done[0].upper() + done[1:] + ".")
    sentences.append(f"Outcome: {OUTCOMES[outcome].lower()}.")
    return " ".join(sentences)


def iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def call_timing(session, now):
    """When the conversation started and finished: the voice call if there was one, else the turns."""
    voice = session.get("voice") or {}
    turns = session["turns"]
    started = iso(voice.get("started_at")) or (turns[0]["at"] if turns else None)
    finished = iso(voice.get("ended_at")) or (turns[-1]["at"] if turns else None) or now
    return started, finished


def draft(session, code, customer, ended_at, outcome=None):
    """The record for this call. Without an outcome the suggested one is used."""
    intent = primary_intent(session)
    suggested = suggested_outcome(session, intent)
    outcome = outcome or suggested
    if outcome not in OUTCOMES:
        raise HTTPException(422, "Choose a call outcome.")
    summary = summarize(customer, intent, outcome, session)
    started, finished = call_timing(session, ended_at)
    return {
        "code": code, "customer": customer, "intent": intent, "intent_label": INTENT_LABELS.get(intent, "General question"),
        "intents": session.get("intents", []), "outcome": outcome, "suggested_outcome": suggested,
        "overridden": outcome != suggested, "reason": unresolved_reason(session, intent, outcome), "summary": summary,
        "ticket": ticket_for(code, intent, outcome, session, summary), "qa": scorecard(session, intent),
        "case_actions": session.get("case_actions", []), "started_at": started, "ended_at": finished,
        "duration_seconds": seconds_between(started, finished) if started else 0, "turn_count": len(session["turns"]),
        "languages": sorted({turn["language"] for turn in session["turns"]}),
        "turns": [{key: turn[key] for key in ("speaker", "language", "text", "at")} for turn in session["turns"]],
    }


def finalize(session, code, customer, ended_at, outcome, notes):
    """Save the rep's decision once. The ticket follows the confirmed outcome."""
    if session.get("wrapup"):
        return session["wrapup"]
    record = {**draft(session, code, customer, ended_at, outcome), "notes": notes.strip(), "saved_at": ended_at}
    # After-call work: from the end of the conversation to the saved record.
    record["wrapup_seconds"] = seconds_between(record["ended_at"], ended_at)
    if record["ticket"] and record["notes"]:
        record["ticket"] = {**record["ticket"], "notes": record["notes"]}
    session["wrapup"] = record
    return record
