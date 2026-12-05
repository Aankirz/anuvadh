from fastapi import HTTPException


def for_order(lookup, actions):
    evidence = lookup.get("evidence", [])
    order = next((item["data"] for item in evidence if item["kind"] == "order"), None)
    if order is None:
        return None, None, False, {}
    profile = next((item["data"] for item in evidence if item["kind"] == "customer"), {})
    policy_ids = {item["data"]["id"] for item in evidence if item["kind"] == "policy"}
    allowed = (
        "refunds" in policy_ids and profile.get("tier") == "Gold"
        and 0 < order["amount_inr"] <= 400
    )
    existing = {record["kind"]: record for record in actions if record["order_id"] == order["id"]}
    return order, policy_ids, allowed, existing


def case_lookup(lookup, actions):
    if lookup.get("status") != "ready":
        return lookup
    intent = lookup.get("intent")
    if intent == "WITHDRAW_ESCALATION":
        if any(record["kind"] == "escalate" for record in actions):
            return {**lookup, "suggestion": "The customer withdrew the request. Acknowledge the update and keep the existing case on record."}
        return lookup
    order, policies, refund_allowed, existing = for_order(lookup, actions)
    if not order or intent not in {"CHECK_DELIVERY", "CHECK_REFUND", "REFUND_STATUS", "REVIEW_ESCALATION", "FOOD_SAFETY"}:
        return lookup

    if intent in {"CHECK_REFUND", "REFUND_STATUS"}:
        if record := existing.get("refund"):
            return guidance(
                lookup, order, "The refund request is pending. There is no confirmed payment date.",
                f"I’ve submitted refund request {record['id']}. It’s pending review, "
                "and I don’t have a confirmed date for the payment yet.",
            )
        if record := existing.get("escalate"):
            return guidance(
                lookup, order, "The supervisor case is open. Refund approval is pending.",
                f"Your case {record['id']} is with a supervisor. I’ll share an update once there’s a decision.",
            )
        if "refunds" not in policies:
            return guidance(
                lookup, order, "Refund eligibility is unavailable. Retry the policy lookup before quoting a refund.",
                "I’m checking which refund options are available for your order.",
            )
        if not refund_allowed:
            reason = "This customer’s tier requires supervisor approval."
            if order["amount_inr"] > 400:
                reason = "The claim exceeds the ₹400 direct refund limit."
            return guidance(
                lookup, order, f"Escalate for supervisor review. {reason}",
                "I’ll send your refund request to a supervisor for review and share an update once there’s a decision.",
                "escalate",
            )
        return guidance(
            lookup, order, "Verify the missing delivery and payment, then select Initiate refund. "
            "A refund request has not been recorded.",
            "I’ll verify the delivery and payment, then submit the refund request. "
            "I don’t have a confirmed payment date yet.",
            "refund",
        )

    if intent in {"REVIEW_ESCALATION", "FOOD_SAFETY"}:
        if record := existing.get("escalate"):
            return guidance(
                lookup, order, "The supervisor case is already open.",
                f"Your case {record['id']} is with a supervisor for review.",
            )
        return guidance(
            lookup, order, lookup.get("suggestion"), lookup.get("reply_draft"),
            "escalate" if policies & {"escalation", "food-safety"} else None,
        )

    if policies & {"refunds", "missing-delivery", "escalation"} and "escalate" not in existing:
        return guidance(lookup, order, lookup.get("suggestion"), lookup.get("reply_draft"), "escalate")
    return lookup


def guidance(lookup, order, suggestion, reply, action=None):
    return {
        **lookup,
        "suggestion": suggestion,
        "reply_draft": reply,
        "available_actions": (
            [{"kind": action, "order_id": order["id"], "amount_inr": order["amount_inr"]}]
            if action else []
        ),
    }


def record_case_action(session, code, body, at):
    records = session.setdefault("case_actions", [])
    for record in records:
        if record["kind"] == body.kind and record["order_id"] == body.order_id:
            return record
    lookup = case_lookup(session["lookup"], records)
    if session.get("pending_lookup") or lookup.get("turn_id") != str(body.turn_id):
        raise HTTPException(409, "The conversation has changed. Review the latest Agent assist card.")
    action = next((
        action for action in lookup.get("available_actions", [])
        if action["kind"] == body.kind and action["order_id"] == body.order_id
    ), None)
    if action is None:
        raise HTTPException(409, "This action is not available for the current order.")
    if body.kind == "refund" and not (body.delivery_verified and body.payment_verified):
        raise HTTPException(422, "Confirm the missing delivery and payment before requesting a refund.")
    record = {
        "id": f"{'RF' if body.kind == 'refund' else 'ESC'}-{code}-{len(records) + 1:02d}",
        "kind": body.kind,
        "order_id": action["order_id"],
        "status": "pending_review" if body.kind == "refund" else "open",
        "at": at,
        **({"amount_inr": action["amount_inr"]} if body.kind == "refund" else {}),
    }
    records.append(record)
    return record
