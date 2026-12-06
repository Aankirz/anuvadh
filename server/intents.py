import re


class Intent:
    CHECK_DELIVERY = "CHECK_DELIVERY"
    CHECK_REFUND = "CHECK_REFUND"
    CONFIRM_ORDER = "CONFIRM_ORDER"
    FOOD_SAFETY = "FOOD_SAFETY"
    FOOD_SAFETY_RETRACTED = "FOOD_SAFETY_RETRACTED"
    NO_LOOKUP = "NO_LOOKUP"
    NONE = "NONE"
    ORDER_IN_TRANSIT = "ORDER_IN_TRANSIT"
    ORDER_NUMBER = "ORDER_NUMBER"
    REFUND_STATUS = "REFUND_STATUS"
    REVIEW_ESCALATION = "REVIEW_ESCALATION"
    WITHDRAW_ESCALATION = "WITHDRAW_ESCALATION"
    # Health insurance claims (server/insurance.py)
    CLAIM_SUMMARY = "CLAIM_SUMMARY"
    ROOM_RENT = "ROOM_RENT"
    WRONG_CUT = "WRONG_CUT"
    PRE_HOSPITAL = "PRE_HOSPITAL"
    OUTSIDE_BILLS = "OUTSIDE_BILLS"
    POST_HOSPITAL = "POST_HOSPITAL"
    ALCOHOL_NOTE = "ALCOHOL_NOTE"
    CLAIM_DOCUMENTS = "CLAIM_DOCUMENTS"
    GRIEVANCE = "GRIEVANCE"
    SCHEMES = "SCHEMES"


class Policy:
    """Ids of the Swiggy policies in the knowledge base (data/policies)."""
    REFUNDS = "refunds"
    MISSING_DELIVERY = "missing-delivery"
    ESCALATION = "escalation"
    FOOD_SAFETY = "food-safety"


LANGUAGES = {
    "kn-IN": "Kannada", "te-IN": "Telugu", "en-IN": "English", "hi-IN": "Hindi",
    "mr-IN": "Marathi", "or-IN": "Odia", "raj-IN": "Rajasthani", "bn-IN": "Bengali", "ta-IN": "Tamil",
    "ml-IN": "Malayalam", "gu-IN": "Gujarati", "pa-IN": "Punjabi", "ur-IN": "Urdu",
}
REFUND_INTENTS = {Intent.CHECK_REFUND, Intent.REFUND_STATUS}
# Food orders are QB-1042; health insurance claims are CL-7714.
ORDER_ID = re.compile(r"\b(?:QB|CL)[- ]?\d{4}\b", re.IGNORECASE)

WITHDRAW_PHRASES = (
    "don't escalate", "do not escalate", "no need to escalate", "don't want to escalate",
    "do not want to escalate", "don't want this escalated", "cancel the escalation", "withdraw my escalation",
)
HINDI_ESCALATE = ("एस्केलेट", "एस्कलेट", "इस्केलेट")
# Speech-to-Text mishearings of "escalate" in Hindi: only trusted next to a "don't" word.
HINDI_ESCALATE_MISHEARD = ("इस ग्रेट", "रेस्पिरेट")
DECLINED_REFUND = (
    "refund नहीं", "रिफंड नहीं", "रिफंड नहीं चाहिए", "don't want a refund", "do not want a refund",
    "no refund", "ಮರುಪಾವತಿ ಬೇಡ", "రీఫండ్ వద్దు",
)
# "Money back" in Kannada and Telugu too, so these requests skip the slower Gemini fallback.
REFUND_WORDS = (
    "refund", "money back", "paisa wapas", "पैसे वापस", "पैसे परत", "रिफंड", "ଟଙ୍କା ଫେରସ୍ତ", "ରିଫଣ୍ଡ", "ಮರುಪಾವತಿ", "ಹಣ ವಾಪಸ್", "ರೀಫಂಡ್",
    "రీఫండ్", "డబ్బు తిరిగి", "డబ్బులు తిరిగి",
)
ESCALATION_WORDS = ("escalat", "supervisor", "सुपरवाइजर", "सुपरवाइज़र", *HINDI_ESCALATE)
# "Sorry, I meant QB-0936": the earlier order was a slip, not a second complaint.
CORRECTION = re.compile(r"\b(?:i meant|i mean|meant to say|wrong order|not that one|sorry,? (?:it's|it is))\b")
TIMING_WORDS = ("when", "how long", "how many days", "कब", "kab", "ಯಾವಾಗ", "ఎప్పుడు")
ORDER_NUMBER_QUESTION = re.compile(
    r"\b(?:what(?:'s| is)|tell me|give me|show me|find my)\b.*\border (?:number|id)\b"
    r"|\b(?:mera|mere) order (?:number|id) (?:kya|bata)\b"
)
HINDI_ORDER_NUMBER_ASKS = ("क्या", "बताओ", "बताएं", "बताइए", "बता सकते")
# "Where is my order" and "it never came" are asked often enough to skip the slower Gemini fallback.
DELIVERY_QUESTION = re.compile(
    r"\bwhere(?:'s)?\b.*\b(?:order|food|qb)|\bnever (?:arrived|came|got|received|delivered)\b"
    r"|\b(?:not|n't|hasn't|has not|didn't|did not) (?:been )?(?:arrived?|come|came|got|get|received?|delivered)\b"
)
DELIVERY_WORDS = ("नहीं आया", "नहीं मिला", "ಬಂದಿಲ್ಲ", "రాలేదు")
# A greeting or a closing word has nothing to look up.
PLEASANTRY_WORDS = {
    "ok", "okay", "thanks", "thank", "you", "hello", "hi", "hey", "namaste", "namaskara", "yes", "no", "sure",
    "fine", "alright", "bye", "good", "great", "cool", "hmm", "haan", "ji", "dhanyavad", "shukriya", "so", "much",
    "धन्यवाद", "शुक्रिया", "ठीक", "है", "नमस्ते", "नाही", "नहीं", "ಧನ್ಯವಾದ", "ಸರಿ", "ధన్యవాదాలు", "సరే",
}
DELIVERY_FOLLOWUP = re.compile(
    r"\b(?:when (?:will i (?:get|receive) it|will it (?:arrive|come|be credited))|kab (?:tak )?mile(?:ga|gi))\b"
)


def order_id(text):
    text = text.strip()
    return text[:2].upper() + "-" + re.sub(r"\D", "", text) if ORDER_ID.fullmatch(text) else None


def last_order_id(text):
    found = ORDER_ID.findall(text)
    return order_id(found[-1]) if found else None


def normalized(text):
    return text.casefold().replace("’", "'")


def withdraws_escalation(text):
    text = normalized(text)
    return any(phrase in text for phrase in WITHDRAW_PHRASES) or (
        ("नहीं" in text or "मत" in text) and any(word in text for word in HINDI_ESCALATE + HINDI_ESCALATE_MISHEARD)
    )


def asks_for_supervisor(text):
    return not withdraws_escalation(text) and any(word in normalized(text) for word in ESCALATION_WORDS)


def declines_refund(text):
    return any(phrase in normalized(text) for phrase in DECLINED_REFUND)


def corrects_order(text):
    return bool(CORRECTION.search(normalized(text)))


def keyword_intent(text):
    if withdraws_escalation(text):
        return Intent.WITHDRAW_ESCALATION
    said = normalized(text)
    if ORDER_NUMBER_QUESTION.search(said) or (
        "ऑर्डर नंबर" in said and any(word in said for word in HINDI_ORDER_NUMBER_ASKS)
    ):
        return Intent.ORDER_NUMBER
    delivery = DELIVERY_QUESTION.search(said) or any(word in said for word in DELIVERY_WORDS)
    if declines_refund(text):
        return Intent.CHECK_DELIVERY if delivery else None
    if any(word in said for word in ESCALATION_WORDS):
        return Intent.REVIEW_ESCALATION
    if any(word in said for word in REFUND_WORDS):
        timing = any(word in said for word in TIMING_WORDS)
        return Intent.REFUND_STATUS if timing else Intent.CHECK_REFUND
    return Intent.CHECK_DELIVERY if delivery else None


def is_pleasantry(text):
    # Split on spaces, not \w: Indic vowel signs are not word characters.
    words = [word.strip(".,!?;:'\"।") for word in text.casefold().split()]
    words = [word for word in words if word]
    return bool(words) and all(word in PLEASANTRY_WORDS for word in words)


def current_intent(turns):
    """The latest turn's intent; a bare "when will I get it" inherits an earlier refund question."""
    turn = turns[-1]
    intent = keyword_intent(turn["text"])
    if intent or turn["speaker"] != "customer" or not DELIVERY_FOLLOWUP.search(turn["text"].casefold()):
        return intent
    for previous in reversed(turns[:-1]):
        prior = keyword_intent(previous["text"])
        if prior:
            return Intent.REFUND_STATUS if prior in REFUND_INTENTS else None
    return None
