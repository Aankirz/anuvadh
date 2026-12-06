"""What the rep sees on a health insurance call: one next step, a reply in plain words, the money that can still
come back, and the case action allowed (raise a claim review, or escalate to the grievance cell).

Like guidance.py for food orders, it is computed on every read, so a recorded review changes the advice at once.
"""
from .insurance import (
    ESCALATE, EXTRA_KINDS, FIVE_YEARS_MONTHS, REVIEW, SENIOR_SCHEME_AGE, audit, day, months_between, rupees,
)
from .intents import Intent

GRIEVANCE_REPLY_DAYS = 30
DECISION_TOPICS = {Intent.CLAIM_SUMMARY, Intent.WRONG_CUT, Intent.GRIEVANCE}


def claim_in(evidence):
    return next((item["data"] for item in evidence if item["kind"] == "order"), None)


def summary_step(row, money):
    claim = row["claim"]
    if claim["pending_documents"]:
        papers = " and ".join(claim["pending_documents"]).lower()
        return (f"Claim {row['id']} is waiting for {papers}. The hospital holds them; under IRDAI rules the insurer "
                "collects them itself. Escalate so the claims team fetches them today.",
                f"Your claim is not rejected. It is only waiting for the {papers}, and the hospital has them. "
                "We will collect them from the hospital ourselves. You don't need to run anywhere.", ESCALATE)
    if moratorium_cut(row, money):
        years = months_between(claim["policy_start"], row["placed_at"]) // 12
        return (f"Rejected for an earlier illness not declared, but the policy has run {years} years without a break. "
                f"After five years this reason cannot be used. Raise a claim review for {rupees(money['recoverable_inr'])}.",
                "I've checked your claim. It was turned down because diabetes was not declared, but your policy is "
                f"more than {years} years old. After five years we cannot refuse a claim for this reason. "
                "I'm sending it back for review today.", REVIEW)
    wrong = sum(item["back_inr"] for item in money["wrong_cuts"])
    extra = sum(item["back_inr"] for item in money["extras"])
    paid = f"Paid {rupees(money['paid_inr'])} of {rupees(money['billed_inr'])}."
    if not money["recoverable_inr"]:
        return (f"{paid} Every cut follows the policy. Explain them one by one.",
                f"I've checked your claim {row['id']}. We paid {rupees(money['paid_inr'])}. Let me explain each cut "
                "simply, one at a time.", None)
    parts = [f"{rupees(wrong)} was cut against the rules" if wrong else "",
             f"{rupees(extra)} in bills is not claimed yet" if extra else ""]
    return (f"{paid} {' and '.join(filter(None, parts)).capitalize()}. Raise a claim review for {rupees(money['recoverable_inr'])}.",
            f"I've checked your claim {row['id']}. We paid {rupees(money['paid_inr'])} of your "
            f"{rupees(money['billed_inr'])} bill. Some cuts are as per your policy, but I can see about "
            f"{rupees(money['recoverable_inr'])} more that you can still get. Let me explain step by step.", REVIEW)


def moratorium_cut(row, money):
    return any(cut["rule"] == "moratorium" for cut in money["wrong_cuts"]) and months_between(
        row["claim"]["policy_start"], row["placed_at"]) >= FIVE_YEARS_MONTHS


def room_step(row, money):
    claim = row["claim"]
    room = sum(cut["inr"] for cut in money["kept_cuts"] if cut["rule"] == "room-rent")
    if not room:
        return ("This policy made no room-rent cut. Say so and move to the next question.",
                "There was no cut for the room on this claim.", None)
    return (f"Explain the room cap: {claim['room_rent_cap']}. {rupees(room)} was cut for the room and the charges tied "
            "to it. This part is as per the policy.",
            f"Your policy pays room rent up to {claim['room_rent_cap']}. The room taken cost more, so the extra rent "
            "is not paid, and doctor and nursing charges are reduced in the same ratio. Next time, please ask the "
            "hospital for a room within this limit.", None)


def wrong_cut_step(row, money):
    ratio = [item for item in money["wrong_cuts"] if item["rule"] == "no-ratio-cut"]
    if not ratio:
        return ("Medicines and tests were paid in full on this claim.",
                "The medicine and test bills were not cut on this claim.", None)
    back = sum(item["back_inr"] for item in ratio)
    return (f"This cut is wrong: IRDAI does not allow the room-ratio cut on medicines and tests. Raise a claim review "
            f"for {rupees(back)}.",
            "You are right to ask. Medicines and tests should not be cut because of the room. I'm raising a review "
            f"so that {rupees(back)} comes back to you.", REVIEW)


def extras_step(topic, row, money):
    bills = [item for item in money["extras"] if item["kind"] in EXTRA_KINDS[topic]]
    if not bills:
        what = {Intent.PRE_HOSPITAL: "tests or medicines before admission", Intent.OUTSIDE_BILLS: "medicines bought outside",
                Intent.POST_HOSPITAL: "treatment after discharge"}[topic]
        return (f"No {what} on record. Ask whether the customer paid for any.",
                f"Did you pay for any {what}? Those bills can be claimed too.", None)
    back = sum(item["back_inr"] for item in bills)
    listed = "; ".join(f"{item['item']} ({rupees(item['back_inr'])}, seen in: {item['source']})" for item in bills)
    suggestion = f"Not claimed yet: {listed}. Ask for photos of the bills by {day(money['file_extras_by'])}."
    reply = (f"Yes, you can claim this. Please send photos of those bills and prescriptions on WhatsApp by "
             f"{day(money['file_extras_by'])}. That is about {rupees(back)} more.")
    patient = row["claim"]["patient"]
    if topic == Intent.POST_HOSPITAL and patient["age"] >= SENIOR_SCHEME_AGE:
        ends = day(row["claim"]["post_window_ends"])
        suggestion += (f" Policy cover for this ends {ends}. She is 70+, so suggest the free Ayushman Vay Vandana "
                       "card; the hospital's Ayushman desk confirms what it covers.")
        reply += (f" This cover ends on {ends}. She is over 70, so please also get her the free Ayushman Vay Vandana "
                  "card. The hospital's Ayushman desk will tell you what it covers.")
    return suggestion, reply, REVIEW


def alcohol_step(row, money):
    claim = row["claim"]
    if "alcohol" not in claim["remarks"].casefold():
        return ("There is no alcohol remark on this claim.", "There is nothing about alcohol on your claim.", None)
    return (f"The claim note says future claims may be checked under the alcohol exclusion, but the records show the "
            f"cause is {claim['cause']}. Ask for a treating doctor's certificate naming it, with the report. To "
            "use the exclusion, the insurer must show alcohol caused the illness.",
            f"I understand. The reports show the liver problem is from {claim['cause'].split(' (')[0]}, not alcohol. "
            "Please get a letter from the doctor saying this, with the report, and send a photo. We will keep it "
            "on file.", None)


def documents_step(row, money):
    pending = row["claim"]["pending_documents"]
    waiting = f" The insurer still needs: {', '.join(pending).lower()}." if pending else ""
    return (f"The insurer must collect hospital papers from the hospital itself. The customer only sends bills they "
            f"paid; photos on WhatsApp are enough.{waiting}",
            "You don't need to go anywhere. We take the hospital papers directly from the hospital. Just send photos "
            "of the bills you paid on WhatsApp.", ESCALATE if pending else None)


def grievance_step(row, money):
    return (f"Escalate to the grievance cell. If there is no answer in {GRIEVANCE_REPLY_DAYS} days, or the answer is "
            "not acceptable, the customer can go to the Insurance Ombudsman for free, within one year of that reply.",
            f"I'm raising this with our grievance team today. If you don't get an answer in {GRIEVANCE_REPLY_DAYS} days, "
            "you can go to the Insurance Ombudsman. It is free.", ESCALATE)


def schemes_step(row, money):
    patient = row["claim"]["patient"]
    schemes = []
    if patient["age"] >= SENIOR_SCHEME_AGE:
        schemes.append("Ayushman Vay Vandana card (₹5 lakh a year, free for everyone 70+)")
    if patient["state"] == "Maharashtra":
        schemes.append("MJPJAY with PM-JAY (₹5 lakh a family a year with any ration card)")
    if not schemes:
        return ("No government scheme fits this patient's age or state. Stay with the policy.",
                "Your policy is the right cover for this. Let's make sure you claim everything in it.", None)
    return (f"For future treatment only: {'; '.join(schemes)}. Cashless at listed hospitals; they do not pay back old bills.",
            f"For future treatment, {patient['name'].split()[0]} can use the {schemes[0].split(' (')[0]}. It is free "
            "at listed hospitals. It cannot pay back bills already paid, so we still claim those from your policy.", None)


STEPS = {
    Intent.CLAIM_SUMMARY: summary_step, Intent.ROOM_RENT: room_step, Intent.WRONG_CUT: wrong_cut_step,
    Intent.ALCOHOL_NOTE: alcohol_step, Intent.CLAIM_DOCUMENTS: documents_step, Intent.GRIEVANCE: grievance_step,
    Intent.SCHEMES: schemes_step,
}


def next_claim_step(topic, row, money):
    if topic in EXTRA_KINDS:
        return extras_step(topic, row, money)
    return STEPS[topic](row, money)


def recorded(case_actions, row, kind):
    return next((record for record in case_actions if record["order_id"] == row["id"] and record["kind"] == kind), None)


def after_actions(topic, row, money, step, case_actions):
    """The step once a review or escalation already exists: point to it instead of offering it again."""
    suggestion, reply, action = step
    review, escalation = recorded(case_actions, row, REVIEW), recorded(case_actions, row, ESCALATE)
    if action == REVIEW and review and topic in EXTRA_KINDS:
        # The bill-by-bill advice is the point of these turns; only the button goes, since the review covers them.
        return f"{suggestion} These bills are part of claim review {review['id']}.", reply, None
    if action == REVIEW and review:
        return (f"Claim review {review['id']} is raised for {rupees(review['amount_inr'])}. Tell the customer which "
                f"bills to send by {day(money['file_extras_by'])}.",
                f"I've raised review {review['id']}. Please send the bill photos by {day(money['file_extras_by'])}, "
                "and we will update you on WhatsApp.", None)
    if action == ESCALATE and escalation:
        return ("The grievance case is open. Share its number and the 30-day timeline.",
                f"Your complaint {escalation['id']} is with the grievance team. You will hear back within 30 days.", None)
    return step


def claim_actions(row, money, action):
    if action == REVIEW and money["recoverable_inr"] <= 0:
        return []
    if not action:
        return []
    amount = money["recoverable_inr"] if action == REVIEW else 0
    return [{"kind": action, "order_id": row["id"], "amount_inr": amount}]


def claim_advice(lookup, case_actions):
    """The rep's view of an insurance lookup, shaped like guidance.advise() for food orders."""
    base = {"turn_id": lookup.get("turn_id"), "status": "ready", "evidence": lookup["evidence"], "domain": "insurance"}
    row = claim_in(lookup["evidence"])
    if row is None:
        unknown = lookup.get("unknown_order")
        named = f"Claim {unknown} is not on this customer's policy. " if unknown else ""
        return {**base, "intent": Intent.CONFIRM_ORDER, "suggestion": named + "Confirm the claim number.",
                "reply_draft": "Could you tell me the claim number on your letter?", "available_actions": [], "decision": False}
    topic = lookup["intent"]
    money = audit(row)
    step = after_actions(topic, row, money, next_claim_step(topic, row, money), case_actions)
    suggestion, reply, action = step
    return {**base, "intent": topic, "suggestion": suggestion, "reply_draft": reply, "recovery": money,
            "available_actions": claim_actions(row, money, action), "decision": topic in DECISION_TOPICS}
