"""Health insurance calls: what the customer is asking about their claim, and what the rep should say and do.

The claim audit is fixed arithmetic over the claim record (data/claims.json), never a model's guess, so the same
claim always gives the same answer on a live demo. Gemini only helps pick the topic when no keyword matched.
"""
import json
import re
from datetime import date
from pathlib import Path

from .intents import Intent, is_pleasantry, last_order_id

DATA = Path(__file__).resolve().parents[1] / "data"
RULES = {row["id"]: row for row in json.loads((DATA / "insurance-rules.json").read_text(encoding="utf-8"))}
TOPICS = (
    Intent.CLAIM_SUMMARY, Intent.ROOM_RENT, Intent.WRONG_CUT, Intent.PRE_HOSPITAL, Intent.OUTSIDE_BILLS,
    Intent.POST_HOSPITAL, Intent.ALCOHOL_NOTE, Intent.CLAIM_DOCUMENTS, Intent.GRIEVANCE, Intent.SCHEMES,
)
SENIOR_SCHEME_AGE = 70
FIVE_YEARS_MONTHS = 60
REVIEW, ESCALATE = "refund", "escalate"  # case action kinds shared with food orders; the desk labels them per company

# Words customers use, in Marathi, Hindi, Telugu and English. Checked in this order: the first topic that matches wins,
# so the narrow ones ("alcohol", "every month") come before the broad "why so little" question.
MEDICINE_OR_TEST = ("औषध", "दवा", "दवाई", "medicine", "pharmacy", "तपासण", "जांच", "test", "మందు", "పరీక్ష")
CUT = ("कापल", "कापले", "काटा", "काटे", "कटौती", "cut", "deduct", "कमी", "less", "తగ్గ", "కోత")
TOPIC_WORDS = (
    (Intent.ALCOHOL_NOTE, ("दारू", "daru", "दारु", "शराब", "sharab", "alcohol", "liquor", "मद्य", "మద్యం")),
    (Intent.GRIEVANCE, ("तक्रार", "शिकायत", "complaint", "ombudsman", "लोकपाल", "ऐकलं नाही", "नाही ऐकलं", "नाहीच ऐकलं",
                        "escalat", "supervisor", "senior", "वरिष्ठ", "grievance", "ఫిర్యాదు")),
    (Intent.CLAIM_DOCUMENTS, ("कागद", "कागज", "document", "पाठवू", "भेजूं", "भेजू", "ऑनलाइन", "online", "whatsapp",
                              "व्हॉट्सॲप", "పత్రాలు")),
    (Intent.SCHEMES, ("ayushman", "आयुष्मान", "योजना", "yojana", "scheme", "सरकारी", "government", "jan arogya", "జన")),
    (Intent.POST_HOSPITAL, ("दर महिन्याला", "हर महीने", "every month", "पाणी काढ", "after discharge", "घरी आल्यावर",
                            "physio", "फिजिओ", "ఫిజియో", "డిశ్చార్జ్ తర్వాత", "follow-up", "पुढचा खर्च")),
    (Intent.OUTSIDE_BILLS, ("बाहेरून", "बाहर से", "outside", "पावत्या", "पावती", "receipt", "इंजेक्शन", "injection",
                            "albumin", "अल्ब्युमिन", "ambulance", "म्ब्युलन्स", "रुग्णवाहिका", "एम्बुलेंस")),
    (Intent.PRE_HOSPITAL, ("दाखल करण्याआधी", "आधी", "before admission", "भर्ती से पहले", "सोनोग्राफी",
                           "sonography", "endoscopy", "एंडोस्कोपी", "ముందు")),
    (Intent.ROOM_RENT, ("रूम", "room", "खोली", "भाडं", "भाडे", "किराया", "icu", "आयसीयू", "గది")),
    (Intent.CLAIM_SUMMARY, ("claim", "क्लेम", "विमा", "बीमा", "insurance", "बिल", "bill", "पैसे", "पैसा", "money",
                            "reject", "रिजेक्ट", "नामंजूर", "status", "కాలేదు", "క్లెయిమ్", "బీమా", "డబ్బు",
                            "why", "क्यों", "किती", "कितना", "query", "pending")),
)
EXTRA_KINDS = {
    Intent.PRE_HOSPITAL: ("pre",), Intent.OUTSIDE_BILLS: ("outside", "ambulance"), Intent.POST_HOSPITAL: ("post",),
}


def keyword_topic(text):
    said = text.casefold()
    if any(word in said for word in MEDICINE_OR_TEST) and any(word in said for word in CUT):
        return Intent.WRONG_CUT
    if last_order_id(text):
        return Intent.CLAIM_SUMMARY
    return next((topic for topic, words in TOPIC_WORDS if any(word in said for word in words)), None)


def rupees(amount):
    """Indian digit grouping: ₹1,01,866."""
    digits = str(int(amount))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(filter(None, [head, *groups, tail]))


def day(value):
    return date.fromisoformat(value).strftime("%-d %b %Y")


def long_day(value):
    """The date as the rep says it: "3 January 2027"."""
    return date.fromisoformat(value).strftime("%-d %B %Y")


# The customer gave a sum ("सोळा हजार", "2,500", "two thousand"), so the rep can work out what comes back.
AMOUNT = re.compile(r"\d|हजार|लाख|रुपय|रुपये|रुपए|thousand|lakh|rupee|₹", re.IGNORECASE)


def mentions_amount(text):
    return bool(AMOUNT.search(text))


def audit(row):
    """Money on the claim: what was paid, which cuts break a rule, and which bills were never claimed.
    Amounts that can come back are after the policy's co-pay."""
    claim = row["claim"]
    keep = (100 - claim["co_pay_pct"]) / 100
    wrong = [{**cut, "back_inr": round(cut["inr"] * keep)} for cut in claim["deductions"] if not cut["valid"]]
    extras = [{**bill, "back_inr": round(bill["eligible_inr"] * keep)} for bill in claim["unclaimed"]]
    recoverable = sum(item["back_inr"] for item in wrong + extras)
    return {
        "claim_id": row["id"], "billed_inr": row["amount_inr"], "paid_inr": claim["paid_inr"],
        "kept_cuts": [cut for cut in claim["deductions"] if cut["valid"]], "wrong_cuts": wrong, "extras": extras,
        "recoverable_inr": recoverable, "after_review_inr": claim["paid_inr"] + recoverable,
        "file_extras_by": claim["file_extras_by"],
    }


def months_between(start, end):
    start, end = date.fromisoformat(start), date.fromisoformat(end[:10])
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)


def rule_ids(topic, row):
    claim = row["claim"]
    wrong_rules = [cut["rule"] for cut in claim["deductions"] if not cut["valid"]]
    by_topic = {
        Intent.CLAIM_SUMMARY: wrong_rules + (["pre-post"] if claim["unclaimed"] else [])
        + (["documents"] if claim["pending_documents"] else []),
        Intent.ROOM_RENT: ["room-rent"], Intent.WRONG_CUT: ["no-ratio-cut"] if "no-ratio-cut" in wrong_rules else wrong_rules,
        Intent.PRE_HOSPITAL: ["pre-post"], Intent.OUTSIDE_BILLS: ["pre-post", "ambulance"],
        Intent.POST_HOSPITAL: ["pre-post"] + (["schemes"] if claim["patient"]["age"] >= SENIOR_SCHEME_AGE else []),
        Intent.ALCOHOL_NOTE: ["alcohol-exclusion"], Intent.CLAIM_DOCUMENTS: ["documents"],
        Intent.GRIEVANCE: ["grievance"], Intent.SCHEMES: ["schemes"],
    }
    return list(dict.fromkeys(by_topic.get(topic, [])))


def topic_facts(topic, customer, row):
    evidence = [{"kind": "customer", "data": customer}] if customer else []
    evidence.append({"kind": "order", "data": row})
    evidence.extend({"kind": "policy", "data": RULES[key]} for key in rule_ids(topic, row) if key in RULES)
    return {"status": "ready", "evidence": evidence, "intent": topic, "missing_order": False, "domain": "insurance"}


def previous_topic(turns):
    """The last topic the customer raised, for a follow-up like "and then?" that names none."""
    for turn in reversed(turns[:-1]):
        if turn["speaker"] == "customer" and (topic := keyword_topic(turn["text"])):
            return topic
    return None


async def insurance_lookup(store, customer_id, turns, classify=None):
    """The claim facts for the latest customer turn. Rep turns and small talk look nothing up."""
    turn = turns[-1]
    if turn["speaker"] != "customer" or is_pleasantry(turn["text"]):
        return {"status": "no_match", "evidence": [], "intent": None, "missing_order": False}
    topic = keyword_topic(turn["text"])
    if topic is None and classify:
        topic = await classify(turns)
    topic = topic if topic in TOPICS else previous_topic(turns)
    if topic is None:
        return {"status": "no_match", "evidence": [], "intent": None, "missing_order": False}
    requested = last_order_id(turn["text"])
    row = await store.order(customer_id, requested)
    if row is None or "claim" not in row:
        return {"status": "ready", "evidence": [], "intent": Intent.CONFIRM_ORDER, "missing_order": True,
                "domain": "insurance", **({"unknown_order": requested} if requested else {})}
    return {**topic_facts(topic, await store.customer(customer_id), row), "said_amount": mentions_amount(turn["text"])}
