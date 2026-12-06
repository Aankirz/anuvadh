"""What the rep sees for a lookup: the next step, a reply draft, and which case actions are allowed.

Computed on every read from the stored lookup facts and the case records, so a recorded refund or
escalation changes the advice immediately.
"""
from fastapi import HTTPException

from .claim_advice import claim_advice
from .enterprises import is_insurance
from .intents import REFUND_INTENTS, Intent, Policy

DIRECT_REFUND_TIER = "Gold"
DIRECT_REFUND_LIMIT_INR = 400
EVIDENCE_ORDER = {"customer": 0, "order": 1, "policy": 2}
DECISION_INTENTS = REFUND_INTENTS | {
    Intent.FOOD_SAFETY, Intent.REVIEW_ESCALATION, Intent.WITHDRAW_ESCALATION, Intent.ORDER_NUMBER,
}
CASE_INTENTS = REFUND_INTENTS | {Intent.CHECK_DELIVERY, Intent.REVIEW_ESCALATION, Intent.FOOD_SAFETY}
WITHDRAWN_REPLY = "Of course. Thanks for clarifying. What did you like about your order?"
STEPS = {
    Intent.CONFIRM_ORDER: (
        "Confirm the order number with the customer.",
        "Could you confirm your order number so I can look it up?",
    ),
    Intent.CHECK_REFUND: (
        "Verify the missing delivery and payment before discussing a refund.",
        "I’m sorry about this. I’ll check the delivery and payment details, then let you know what refund options are available.",
    ),
    Intent.CHECK_DELIVERY: (
        "Confirm where the order should have been left and check the delivery record.",
        "I’m sorry your order hasn’t arrived. Where should it have been left? I’ll check the delivery record.",
    ),
    Intent.REFUND_STATUS: (
        "Check whether a refund request has been recorded before giving a date.",
        "I’ll check whether a refund request has been recorded before giving you a timeline.",
    ),
    Intent.REVIEW_ESCALATION: (
        "Escalate this case to a supervisor under the Swiggy policy.",
        "I’m sorry about this. I’ll escalate this to a supervisor for review and let you know when there’s an update.",
    ),
}
UNAVAILABLE_REFUND = "Refund eligibility is unavailable. Check again before quoting a refund."


def advise(lookup, case_actions):
    if lookup.get("status") != "ready":
        return {key: lookup[key] for key in ("status", "turn_id") if key in lookup}
    if lookup.get("domain") == "insurance":
        return claim_advice(lookup, case_actions)
    evidence = sorted(lookup["evidence"], key=lambda item: EVIDENCE_ORDER[item["kind"]])
    intent, suggestion, reply = next_step(evidence, lookup["missing_order"], lookup["intent"])
    if intent == Intent.CONFIRM_ORDER and (unknown := lookup.get("unknown_order")):
        suggestion = f"Order {unknown} is not on this customer's account. Confirm the order number."
        reply = f"I can't find order {unknown} on your account. Could you check the order number?"
    view = {
        "turn_id": lookup.get("turn_id"), "status": "ready", "evidence": evidence, "intent": intent,
        "suggestion": suggestion, "reply_draft": reply if suggestion else None, "available_actions": [],
    }
    view = {**view, **case_step(view, case_actions)}
    return {**view, "decision": view["intent"] in DECISION_INTENTS}


def next_step(evidence, missing_order, selected):
    if selected in {Intent.WITHDRAW_ESCALATION, Intent.FOOD_SAFETY_RETRACTED}:
        reason = " by retracting the food-safety complaint" if selected == Intent.FOOD_SAFETY_RETRACTED else ""
        update = "correction" if reason else "update"
        return (
            Intent.WITHDRAW_ESCALATION,
            f"The customer withdrew the request{reason}. Acknowledge the {update} and invite feedback.",
            WITHDRAWN_REPLY,
        )
    if selected == Intent.FOOD_SAFETY:
        return (Intent.FOOD_SAFETY, *food_safety_step(evidence))
    if selected == Intent.ORDER_IN_TRANSIT and (order := order_in(evidence)):
        return (
            Intent.ORDER_IN_TRANSIT,
            f"Order {order['id']} is still out for delivery. Share the status; a missing-order refund does not apply yet.",
            f"Your order {order['id']} is still on its way. It has not been marked delivered yet.",
        )
    steps = available_steps(evidence, missing_order, selected)
    intent = Intent.CONFIRM_ORDER if missing_order else selected
    if intent not in steps:
        intent = next(iter(steps), None)
    return (intent, *steps.get(intent, (None, None)))


def available_steps(evidence, missing_order, selected):
    if missing_order:
        return {Intent.CONFIRM_ORDER: STEPS[Intent.CONFIRM_ORDER]}
    policies = policy_ids(evidence)
    order = order_in(evidence)
    wanted = []
    if order and Policy.REFUNDS in policies:
        wanted.append(Intent.CHECK_REFUND)
    if order and Policy.MISSING_DELIVERY in policies:
        wanted.append(Intent.CHECK_DELIVERY)
    if order and Policy.REFUNDS in policies:
        wanted.append(Intent.REFUND_STATUS)
    if Policy.ESCALATION in policies:
        wanted.append(Intent.REVIEW_ESCALATION)
    steps = {intent: STEPS[intent] for intent in wanted}
    if order and selected == Intent.ORDER_NUMBER:
        steps[Intent.ORDER_NUMBER] = (
            f"Give the customer their order number, {order['id']}.", f"Your order number is {order['id']}.",
        )
    if order and selected in REFUND_INTENTS and Policy.REFUNDS not in policies:
        steps[selected] = (UNAVAILABLE_REFUND, STEPS[selected][1])
    return steps


def food_safety_step(evidence):
    has_order = order_in(evidence) is not None
    if Policy.FOOD_SAFETY not in policy_ids(evidence):
        return (
            "Treat this as a food-safety concern. The escalation policy could not be loaded.",
            "I’m taking this food-safety concern seriously. I’ll check the next step for your case.",
        )
    if has_order:
        return (
            "Escalate now. Swiggy’s food-safety policy requires supervisor review for reported contamination.",
            "That’s a food-safety concern. I’ll escalate it to a supervisor right away. Which item was affected?",
        )
    return (
        "Escalate this food-safety complaint. Confirm the order number to log the case.",
        "That’s a food-safety concern. I’ll escalate it to a supervisor right away. Could you confirm the order number?",
    )


def case_step(view, case_actions):
    """Adjust the step for refunds and escalations already recorded, and offer the actions the rep may take."""
    intent = view["intent"]
    if intent == Intent.WITHDRAW_ESCALATION:
        if any(record["kind"] == "escalate" for record in case_actions):
            return {"suggestion": "The customer withdrew the request. Acknowledge the update and keep the existing case on record."}
        return {}
    order = order_in(view["evidence"])
    if not order or intent not in CASE_INTENTS:
        return {}
    policies = policy_ids(view["evidence"])
    existing = {record["kind"]: record for record in case_actions if record["order_id"] == order["id"]}
    if intent in REFUND_INTENTS:
        return refund_step(view, order, policies, existing)
    if intent in {Intent.REVIEW_ESCALATION, Intent.FOOD_SAFETY}:
        record = existing.get("escalate")
        # A case opened for a refund does not cover a later food-safety report.
        if record and intent == Intent.FOOD_SAFETY and record.get("intent") != Intent.FOOD_SAFETY:
            return step(order, f"Food safety: add this report to open case {record['id']} and flag it urgent.",
                        f"I'm sorry. I'm adding this food-safety concern to your case {record['id']} "
                        "and flagging it as urgent for the supervisor.")
        if record:
            return step(order, "The supervisor case is already open.",
                        f"Your case {record['id']} is with a supervisor for review.")
        can_escalate = policies & {Policy.ESCALATION, Policy.FOOD_SAFETY}
        return step(order, view["suggestion"], view["reply_draft"], "escalate" if can_escalate else None)
    if policies & {Policy.REFUNDS, Policy.MISSING_DELIVERY, Policy.ESCALATION} and "escalate" not in existing:
        return step(order, view["suggestion"], view["reply_draft"], "escalate")
    return {}


def refund_step(view, order, policies, existing):
    if record := existing.get("refund"):
        return step(
            order, "The refund request is pending. There is no confirmed payment date.",
            f"I’ve submitted refund request {record['id']}. It’s pending review, "
            "and I don’t have a confirmed date for the payment yet.",
        )
    if record := existing.get("escalate"):
        return step(
            order, "The supervisor case is open. Refund approval is pending.",
            f"Your case {record['id']} is with a supervisor. I’ll share an update once there’s a decision.",
        )
    if Policy.REFUNDS not in policies:
        return step(
            order, "Refund eligibility is unavailable. Retry the policy lookup before quoting a refund.",
            "I’m checking which refund options are available for your order.",
        )
    if not order["amount_inr"] <= DIRECT_REFUND_LIMIT_INR:
        return supervisor_refund(order, f"The claim exceeds the ₹{DIRECT_REFUND_LIMIT_INR} direct refund limit.")
    if customer_tier(view["evidence"]) != DIRECT_REFUND_TIER or order["amount_inr"] <= 0:
        return supervisor_refund(order, "This customer’s tier requires supervisor approval.")
    return step(
        order, "Verify the missing delivery and payment, then select Initiate refund. "
        "A refund request has not been recorded.",
        "I’m sorry about this. I’ll verify the delivery and payment, then submit the refund request. "
        "I don’t have a confirmed payment date yet.",
        "refund",
    )


def supervisor_refund(order, reason):
    return step(
        order, f"Escalate for supervisor review. {reason}",
        "I’m sorry about this. I’ll send your refund request to a supervisor for review and share an update once there’s a decision.",
        "escalate",
    )


def step(order, suggestion, reply, action=None):
    return {
        "suggestion": suggestion,
        "reply_draft": reply,
        "available_actions": (
            [{"kind": action, "order_id": order["id"], "amount_inr": order["amount_inr"]}] if action else []
        ),
    }


def order_in(evidence):
    return next((item["data"] for item in evidence if item["kind"] == "order"), None)


def customer_tier(evidence):
    return next((item["data"].get("tier") for item in evidence if item["kind"] == "customer"), None)


def policy_ids(evidence):
    return {item["data"]["id"] for item in evidence if item["kind"] == "policy"}


def record_case_action(session, code, body, at):
    records = session.setdefault("case_actions", [])
    for record in records:
        if record["kind"] == body.kind and record["order_id"] == body.order_id:
            return record
    view = advise(session["lookup"], records)
    if session.get("pending_lookup") or view.get("turn_id") != str(body.turn_id):
        raise HTTPException(409, "The conversation has changed. Review the latest Agent assist card.")
    action = next((
        action for action in view.get("available_actions", [])
        if action["kind"] == body.kind and action["order_id"] == body.order_id
    ), None)
    if action is None:
        raise HTTPException(409, "This action is not available for the current order.")
    if body.kind == "refund" and not (body.delivery_verified and body.payment_verified):
        raise HTTPException(422, "Tick both checks before recording this request.")
    refund = body.kind == "refund"
    # A refund on a health insurance claim is a claim review (CR); food orders keep RF.
    prefix = ("CR" if is_insurance(session.get("enterprise")) else "RF") if refund else "ESC"
    record = {
        "id": f"{prefix}-{code}-{len(records) + 1:02d}",
        "kind": body.kind,
        "order_id": action["order_id"],
        "status": "pending_review" if refund else "open",
        "intent": view["intent"],
        "at": at,
        **({"amount_inr": action["amount_inr"]} if refund else {}),
    }
    records.append(record)
    return record
