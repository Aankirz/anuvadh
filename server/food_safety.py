import re


HAZARD = re.compile(
    r"(?P<roach>\b(?:cockroach(?:es)?|roach(?:es)?)\b|कॉकरोच|कॉक्रोच|तिलचट्ट|ಜಿರಳೆ|బొద్దింక)"
    r"|(?P<mould>\bmou?ld\b)|(?P<foreign>\bforeign objects?\b)|(?P<glass>\bglass in\b)"
    r"|(?P<worm>\bworms? in\b)|(?P<insect>\binsects? in\b)"
)
CLAUSE = re.compile(r"[,;.!?।]+|\b(?:but|however|lekin)\b|लेकिन")
DENIAL = re.compile(
    r"\b(?:no (?:sign of |trace of |evidence of )?|not (?:a |any )|"
    r"(?:didn't|did not|never) (?:see|find|spot|notice)(?: any| a)? )\s*$"
)
RETRACTION = re.compile(
    r"\b(?:was (?:just )?joking|just (?:joking|kidding)|it was a joke|"
    r"(?:my|the) (?:complaint|report|allegation) was (?:just )?a joke|"
    r"i (?:made (?:it|that) up|take (?:it|that|my complaint) back|retract (?:it|that|my complaint)))\b"
    r"|मजाक|मज़ाक|\b(?:mazaak|mazak|majak) (?:kar raha tha|kar rahi thi|tha)\b"
)
RETRACTION_DENIAL = re.compile(
    r"\b(?:not joking|wasn't joking|was not joking|wasn't (?:a |just a )joke|"
    r"mazaak nahi|mazak nahi)\b|मजाक नहीं|मज़ाक नहीं"
)


def food_safety_signal(text):
    text = text.casefold().replace("’", "'")
    reported, denied = set(), set()
    retracted = False
    for clause in CLAUSE.split(text):
        if RETRACTION.search(clause) and not RETRACTION_DENIAL.search(clause):
            retracted = True
            continue
        for hazard in HAZARD.finditer(clause):
            after = clause[hazard.end():]
            if (
                DENIAL.search(clause[:hazard.start()])
                or re.match(r"\s*(?:नहीं|nahi\b|nahin\b)", after)
                or re.match(r"\s+(?:in (?:the|my) food\s+)?(?:wasn't|weren't|was not|were not)\s+(?:there|present)", after)
            ):
                denied.add(hazard.lastgroup)
            else:
                reported.add(hazard.lastgroup)
    confirmed = re.search(
        r"\b(?:complaint|report|allegation) (?:is|was) (?:real|true|genuine)\b", text,
    )
    return reported, denied, retracted and not confirmed


def food_safety_context(turns):
    """Find the active report and whether the latest customer turn closed it."""
    report_index = None
    signal = None
    active_hazards = set()
    for index, turn in enumerate(turns):
        if turn["speaker"] != "customer":
            signal = None
            continue
        reported, denied, retracted = food_safety_signal(turn["text"])
        signal = "denied" if denied else None
        if reported or (not (denied or retracted) and turn.get("model_food_report")):
            if report_index is None:
                report_index = index
            active_hazards.update(reported)
        elif report_index is not None and (retracted or (active_hazards and active_hazards <= denied)):
            report_index = None
            active_hazards.clear()
            signal = "retracted"
        else:
            active_hazards.difference_update(denied)
    return report_index, signal
