import re


class Intent:
    CHECK_DELIVERY = "CHECK_DELIVERY"
    CHECK_REFUND = "CHECK_REFUND"
    CONFIRM_ORDER = "CONFIRM_ORDER"
    FOOD_SAFETY = "FOOD_SAFETY"
    FOOD_SAFETY_RETRACTED = "FOOD_SAFETY_RETRACTED"
    NO_LOOKUP = "NO_LOOKUP"
    NONE = "NONE"
    ORDER_NUMBER = "ORDER_NUMBER"
    REFUND_STATUS = "REFUND_STATUS"
    REVIEW_ESCALATION = "REVIEW_ESCALATION"
    WITHDRAW_ESCALATION = "WITHDRAW_ESCALATION"


LANGUAGES = {"kn-IN": "Kannada", "te-IN": "Telugu", "en-IN": "English", "hi-IN": "Hindi"}
REFUND_INTENTS = {Intent.CHECK_REFUND, Intent.REFUND_STATUS}
ORDER_ID = re.compile(r"\bQB[- ]?\d{4}\b", re.IGNORECASE)

WITHDRAW_PHRASES = (
    "don't escalate", "do not escalate", "no need to escalate", "don't want to escalate",
    "do not want to escalate", "don't want this escalated", "cancel the escalation", "withdraw my escalation",
)
# Speech-to-Text often mishears "escalate" in Hindi; the last two spellings are those mishearings.
HINDI_ESCALATE = ("एस्केलेट", "एस्कलेट", "इस्केलेट", "इस ग्रेट", "रेस्पिरेट")
DECLINED_REFUND = (
    "refund नहीं", "रिफंड नहीं", "रिफंड नहीं चाहिए", "don't want a refund", "do not want a refund",
    "no refund", "ಮರುಪಾವತಿ ಬೇಡ", "రీఫండ్ వద్దు",
)
# "Money back" in Kannada and Telugu too, so these requests skip the slower Gemini fallback.
REFUND_WORDS = (
    "refund", "money back", "paisa wapas", "पैसे वापस", "रिफंड", "ಮರುಪಾವತಿ", "ಹಣ ವಾಪಸ್", "ರೀಫಂಡ್",
    "రీఫండ్", "డబ్బు తిరిగి", "డబ్బులు తిరిగి",
)
ESCALATION_WORDS = ("escalat", "supervisor", "सुपरवाइजर", "सुपरवाइज़र", "एस्केलेट")
TIMING_WORDS = ("when", "how long", "how many days", "कब", "kab", "ಯಾವಾಗ", "ఎప్పుడు")
ORDER_NUMBER_QUESTION = re.compile(
    r"\b(?:what(?:'s| is)|tell me|give me|show me|find my)\b.*\border (?:number|id)\b"
    r"|\b(?:mera|mere) order (?:number|id) (?:kya|bata)\b"
)
HINDI_ORDER_NUMBER_ASKS = ("क्या", "बताओ", "बताएं", "बताइए", "बता सकते")
DELIVERY_FOLLOWUP = re.compile(
    r"\b(?:when (?:will i (?:get|receive) it|will it (?:arrive|come|be credited))|kab (?:tak )?mile(?:ga|gi))\b"
)


def order_id(text):
    return "QB-" + re.sub(r"\D", "", text) if ORDER_ID.fullmatch(text.strip()) else None


def last_order_id(text):
    found = ORDER_ID.findall(text)
    return order_id(found[-1]) if found else None


def keyword_intent(text):
    normalized = text.casefold().replace("’", "'")
    if any(phrase in normalized for phrase in WITHDRAW_PHRASES) or (
        ("नहीं" in normalized or "मत" in normalized) and any(word in normalized for word in HINDI_ESCALATE)
    ):
        return Intent.WITHDRAW_ESCALATION
    if ORDER_NUMBER_QUESTION.search(normalized) or (
        "ऑर्डर नंबर" in normalized and any(word in normalized for word in HINDI_ORDER_NUMBER_ASKS)
    ):
        return Intent.ORDER_NUMBER
    if any(phrase in normalized for phrase in DECLINED_REFUND):
        return None
    if any(word in normalized for word in ESCALATION_WORDS):
        return Intent.REVIEW_ESCALATION
    if any(word in normalized for word in REFUND_WORDS):
        timing = any(word in normalized for word in TIMING_WORDS)
        return Intent.REFUND_STATUS if timing else Intent.CHECK_REFUND
    return None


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
