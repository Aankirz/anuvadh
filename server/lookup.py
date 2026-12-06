"""Turn a conversation into lookup facts: the intent, the evidence found, and whether the order was missing.

What the rep is told about those facts lives in guidance.py.
"""
import asyncio

from .enterprises import DEFAULT, is_insurance
from .food_safety import food_safety_context, food_safety_signal
from .insurance import insurance_lookup
from .intents import ORDER_ID, REFUND_INTENTS, Intent, Policy, current_intent, is_pleasantry, keyword_intent, last_order_id

FOOD_SAFETY_QUERY = "food safety contamination cockroach foreign object supervisor"
DIRECT_POLICY = {
    Intent.CHECK_REFUND: (Policy.REFUNDS, "missing delivery refund gold policy"),
    Intent.REFUND_STATUS: (Policy.REFUNDS, "missing delivery refund gold policy"),
    Intent.REVIEW_ESCALATION: (Policy.ESCALATION, "supervisor review escalation missing delivery"),
    Intent.CHECK_DELIVERY: (Policy.MISSING_DELIVERY, "missing delivery"),
}
NOT_YET_DUE = {Intent.CHECK_DELIVERY, Intent.CHECK_REFUND, Intent.REFUND_STATUS}
FOLLOWUPS = {"why", "what next", "what about that order"}
ORDER_TERMS = ("order", "delivery", "ఆర్డర్", "ಆರ್ಡರ್", "ऑर्डर")
PROFILE_TERMS = ("profile", "customer tier", "member")


def facts(evidence, missing_order=False, intent=None):
    return {
        "status": "ready" if evidence or missing_order else "no_match",
        "evidence": evidence, "intent": intent, "missing_order": missing_order,
    }


def withdrawn(intent=Intent.WITHDRAW_ESCALATION):
    return {"status": "ready", "evidence": [], "intent": intent, "missing_order": False}


def earlier_case_intent(turns):
    """A refund or escalation the customer raised before their first food-safety report."""
    earlier = None
    for turn in turns:
        if turn["speaker"] != "customer":
            continue
        if food_safety_signal(turn["text"])[0] or turn.get("food_report"):
            return earlier
        if (intent := keyword_intent(turn["text"])) in DIRECT_POLICY:
            earlier = intent
    return None


def mentioned_order(turns):
    return last_order_id(turns[-1]["text"]) or last_order_id(" ".join(turn["text"] for turn in turns[:-1]))


async def lookup(store, fallback, customer_id, turns, enterprise=DEFAULT, classify=None):
    """Evidence for the latest turn; an order number not on this customer's account is named, never fetched.
    Health insurance calls use their own topics (insurance.py); `classify` is their Gemini topic picker."""
    if is_insurance(enterprise):
        return await insurance_lookup(store, customer_id, turns, classify)
    result = await find_evidence(store, fallback, customer_id, turns)
    order = next((item["data"] for item in result.get("evidence", []) if item["kind"] == "order"), None)
    # A missing-order complaint about an order still on its way is a status question, not a refund.
    if order and order.get("status") == "Out for delivery" and result.get("intent") in NOT_YET_DUE:
        result = {**result, "intent": Intent.ORDER_IN_TRANSIT}
    requested = last_order_id(turns[-1]["text"])
    if result.get("missing_order") and requested:
        return {**result, "unknown_order": requested}
    return result


async def find_evidence(store, fallback, customer_id, turns):
    report_index, signal = food_safety_context(turns)
    if report_index is not None:
        return await food_safety_lookup(store, customer_id, turns, report_index)
    if signal == "retracted":
        # Taking back a food-safety report does not drop an earlier refund or delivery complaint.
        if earlier := earlier_case_intent(turns):
            return await direct_lookup(store, customer_id, turns, earlier)
        return withdrawn(Intent.FOOD_SAFETY_RETRACTED)
    if turns[-1]["speaker"] == "customer" and is_pleasantry(turns[-1]["text"]):
        return facts([])
    intent = current_intent(turns)
    if intent == Intent.WITHDRAW_ESCALATION:
        return withdrawn()
    if intent is None and signal == "denied":
        return facts([])
    if intent in DIRECT_POLICY or intent == Intent.ORDER_NUMBER:
        return await direct_lookup(store, customer_id, turns, intent)
    return await fallback(store, customer_id, turns)


async def direct_lookup(store, customer_id, turns, intent):
    policy_id, query = DIRECT_POLICY.get(intent, (None, None))
    order, policies, customer = await asyncio.gather(
        store.order(customer_id, mentioned_order(turns)),
        store.policies(query) if query else asyncio.sleep(0, []),
        store.customer(customer_id) if intent in REFUND_INTENTS else asyncio.sleep(0, None),
    )
    evidence = [{"kind": "customer", "data": customer}] if customer else []
    if order:
        evidence.append({"kind": "order", "data": order})
    evidence.extend({"kind": "policy", "data": policy} for policy in policies if policy["id"] == policy_id)
    return facts(evidence, order is None, intent)


async def food_safety_lookup(store, customer_id, turns, report_index):
    requested = last_order_id(" ".join(turn["text"] for turn in turns[:report_index + 1]))
    order, policies = await asyncio.gather(
        store.order(customer_id, requested), store.policies(FOOD_SAFETY_QUERY),
    )
    if not order:
        corrected = last_order_id(" ".join(
            turn["text"] for turn in turns[report_index + 1:] if turn["speaker"] == "customer"
        ))
        if corrected and corrected != requested:
            order = await store.order(customer_id, corrected)
    evidence = [{"kind": "order", "data": order}] if order else []
    evidence.extend({"kind": "policy", "data": policy} for policy in policies if policy["id"] == Policy.FOOD_SAFETY)
    return facts(evidence, order is None, Intent.FOOD_SAFETY)


async def keyword_search(store, customer_id, turns):
    """Local stand-in for Gemini: match policies and order mentions by keyword."""
    if turns[-1]["speaker"] == "rep":
        return facts([])
    current = turns[-1]["text"]
    prior = " ".join(turn["text"] for turn in turns[:-1] if turn["speaker"] == "customer")
    query = prior if current.strip(" ?!.").casefold() in FOLLOWUPS else current
    policies = await store.policies(query)
    is_order = bool(ORDER_ID.search(current)) or any(term in query.casefold() for term in ORDER_TERMS)
    profile_requested = any(term in query.casefold() for term in PROFILE_TERMS)
    if not (policies or is_order or profile_requested):
        return facts([])
    profile = await store.customer(customer_id)
    evidence = [{"kind": "customer", "data": profile}] if profile else []
    missing_order = False
    if policies or is_order:
        order = await store.order(customer_id, last_order_id(current) or last_order_id(prior))
        if order:
            evidence.append({"kind": "order", "data": order})
        else:
            missing_order = True
    evidence.extend({"kind": "policy", "data": policy} for policy in policies)
    return facts(evidence, missing_order)
