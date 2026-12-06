"""What the rep sees on a health insurance call: one next step, a reply in plain words, the money that can still
come back, and the case action allowed (raise a claim review, or escalate to the grievance cell).

Like guidance.py for food orders, it is computed on every read, so a recorded review changes the advice at once.
"""
from .insurance import (
    ESCALATE, EXTRA_KINDS, FIVE_YEARS_MONTHS, REVIEW, SENIOR_SCHEME_AGE, audit, day, long_day, months_between, rupees,
)
from .intents import Intent

GRIEVANCE_REPLY_DAYS = 30
DECISION_TOPICS = {Intent.CLAIM_SUMMARY, Intent.WRONG_CUT, Intent.GRIEVANCE}
# The rep asks about each bill the hospital papers point to, in this order, before giving its amount.
ASK_ABOUT = {
    "pre": "Before {she} was admitted, were any tests or scans done?",
    "outside": "Did you buy any medicines outside the hospital?",
    "ambulance": "And did {she} come to the hospital by ambulance?",
    "post": "Is {she} still having treatment after coming home?",
}
ASK_AMOUNT = {
    "pre": "Those are covered too, from 30 days before admission. How much did you pay for them in total?",
    "outside": "Those are covered too. How much did you pay for them?",
    "ambulance": "The ambulance is covered too. How much did you pay for it?",
    "post": "Yes. Treatment for 60 days after discharge is covered. How much have you spent since {she} came home?",
}
SHE = {"Mother", "Wife", "Daughter", "Sister", "Grandmother", "Mother-in-law"}


def she(row):
    return "she" if row["claim"]["patient"]["relation"] in SHE else "he"


def ask(kind, row):
    return ASK_ABOUT[kind].format(she=she(row))


def next_bill(money, after=None):
    """The next unclaimed bill the rep should ask about: the first one, or the one after `after`."""
    kinds = [item["kind"] for item in money["extras"]]
    position = kinds.index(after) + 1 if after in kinds else 0
    return kinds[position] if position < len(kinds) else None


def amount_back(bill, co_pay):
    if bill["kind"] == "ambulance":
        return (f"The policy pays up to {rupees(bill['eligible_inr'])} for an ambulance, so after your share that is "
                f"{rupees(bill['back_inr'])}.")
    if bill["kind"] == "pre":
        return f"After your {co_pay}% share, that is {rupees(bill['back_inr'])} more for you."
    return f"After your share, that is {rupees(bill['back_inr'])}."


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
            f"I understand, this is a big amount for your family. I have claim {row['id']} open. Some cuts follow "
            "your policy, but some may not. Let me go through them with you, one by one.", REVIEW)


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
            f"Your policy pays room rent up to {claim['room_rent_cap']}. The room cost more, so the extra rent and "
            f"some charges linked to it were cut: {rupees(room)}. That part is as per the policy, I'm sorry.", None)


def wrong_cut_step(row, money):
    ratio = [item for item in money["wrong_cuts"] if item["rule"] == "no-ratio-cut"]
    if not ratio:
        return ("Medicines and tests were paid in full on this claim.",
                "The medicine and test bills were not cut on this claim.", None)
    back = sum(item["back_inr"] for item in ratio)
    return (f"This cut is wrong: IRDAI does not allow the room-ratio cut on medicines and tests. Raise a claim review "
            f"for {rupees(back)}.",
            "That cut is wrong. Under IRDAI rules, medicines and tests cannot be cut because of the room. That is "
            f"{rupees(back)} for you, after your {row['claim']['co_pay_pct']}% share. I will add it to a claim review."
            + (f" {ask(first, row)}" if (first := next_bill(money)) else ""), REVIEW)


def extras_step(topic, row, money, said_amount=False):
    """Bills never claimed. The rep first asks what the customer paid; once they say a sum, the reply gives what
    comes back after the co-pay and asks about the next bill on the hospital papers."""
    bills = [item for item in money["extras"] if item["kind"] in EXTRA_KINDS[topic]]
    if not bills:
        what = {Intent.PRE_HOSPITAL: "tests or medicines before admission", Intent.OUTSIDE_BILLS: "medicines bought outside",
                Intent.POST_HOSPITAL: "treatment after discharge"}[topic]
        return (f"No {what} on record. Ask whether the customer paid for any.",
                f"Did you pay for any {what}? Those bills can be claimed too.", None)
    listed = "; ".join(f"{item['item']} ({rupees(item['back_inr'])}, seen in: {item['source']})" for item in bills)
    suggestion = f"Not claimed yet: {listed}. Ask what they paid; bills by {day(money['file_extras_by'])}."
    if said_amount:
        reply = " ".join(amount_back(bill, row["claim"]["co_pay_pct"]) for bill in bills)
    else:
        reply = " ".join(dict.fromkeys(ASK_AMOUNT[bill["kind"]].format(she=she(row)) for bill in bills))
    patient = row["claim"]["patient"]
    if topic == Intent.POST_HOSPITAL and patient["age"] >= SENIOR_SCHEME_AGE:
        ends = row["claim"]["post_window_ends"]
        suggestion += (f" Policy cover for this ends {day(ends)}. 70+, so suggest the free Ayushman Vay Vandana "
                       "card; the hospital's Ayushman desk confirms what it covers.")
        if said_amount:
            reply += (f" This cover ends on {long_day(ends)}. {she(row).capitalize()} is over 70, so please also get "
                      f"{'her' if she(row) == 'she' else 'him'} the free Ayushman Vay Vandana card. The hospital's "
                      "Ayushman desk will tell you what it covers.")
    if said_amount and (later := next_bill(money, bills[-1]["kind"])):
        reply += f" {ask(later, row)}"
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
            "You don't need to go anywhere. We collect the hospital papers ourselves. For the bills you paid, just "
            "send photos on WhatsApp. Anyone at home can help you with that.", ESCALATE if pending else None)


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


def next_claim_step(topic, row, money, said_amount=False):
    if topic in EXTRA_KINDS:
        return extras_step(topic, row, money, said_amount)
    return STEPS[topic](row, money)


def recorded(case_actions, row, kind):
    return next((record for record in case_actions if record["order_id"] == row["id"] and record["kind"] == kind), None)


def adding_up(money):
    """What the rep says once the review is raised after the last bill: the two parts and the total."""
    wrong = sum(item["back_inr"] for item in money["wrong_cuts"])
    extra = sum(item["back_inr"] for item in money["extras"])
    parts = [f"{rupees(wrong)} for the medicines and tests" if wrong else "",
             f"{rupees(extra)} for the bills you told me about" if extra else ""]
    return (f"Adding it all up: {', and '.join(filter(None, parts))}. That is {rupees(money['recoverable_inr'])} more. "
            "I have raised one claim review for all of it.")


def closing(review, money):
    return (f"So, your review number is {review['id']}. Please send the bill photos by {long_day(money['file_extras_by'])}. "
            f"If all the bills are approved, the total paid becomes {rupees(money['after_review_inr'])} instead of "
            f"{rupees(money['paid_inr'])}. Anything else I can help with?")


def after_actions(topic, row, money, step, case_actions, said_amount=False):
    """The step once a review or escalation already exists: point to it instead of offering it again."""
    suggestion, reply, action = step
    review, escalation = recorded(case_actions, row, REVIEW), recorded(case_actions, row, ESCALATE)
    if action == REVIEW and review and topic in EXTRA_KINDS:
        # The bill-by-bill advice is the point of these turns; only the button goes, since the review covers them.
        kinds = [item["kind"] for item in money["extras"] if item["kind"] in EXTRA_KINDS[topic]]
        if said_amount and kinds and next_bill(money, kinds[-1]) is None:
            reply = adding_up(money)
        return f"{suggestion} These bills are part of claim review {review['id']}.", reply, None
    if topic == Intent.CLAIM_DOCUMENTS and review and action is None:
        return suggestion, f"{reply} {closing(review, money)}", None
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
    said_amount = lookup.get("said_amount", False)
    step = after_actions(topic, row, money, next_claim_step(topic, row, money, said_amount), case_actions, said_amount)
    suggestion, reply, action = step
    return {**base, "intent": topic, "suggestion": suggestion, "reply_draft": reply, "recovery": money,
            "available_actions": claim_actions(row, money, action), "decision": topic in DECISION_TOPICS}
