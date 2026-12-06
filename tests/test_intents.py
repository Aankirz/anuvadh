import unittest

from server.intents import Intent, asks_for_supervisor, declines_refund, keyword_intent
from server.wrapup import draft

CUSTOMER = {"name": "Priya", "tier": "Gold", "city": "Delhi"}


def call(*customer_lines):
    turns = [{"id": str(i), "speaker": "customer", "language": "en-IN", "text": text, "at": "2026-12-06T10:00:00+00:00"}
             for i, text in enumerate(customer_lines)]
    return {"turns": turns, "lookup": {"status": "idle"}, "intents": [Intent.REVIEW_ESCALATION, Intent.CHECK_REFUND]}


class CustomerWording(unittest.TestCase):
    def test_withdrawing_an_escalation_is_not_asking_for_a_supervisor(self):
        self.assertFalse(asks_for_supervisor("Please don't escalate, I just want my refund"))
        self.assertTrue(asks_for_supervisor("Let me talk to a supervisor"))

    def test_a_curly_apostrophe_still_declines_the_refund(self):
        self.assertTrue(declines_refund("I don’t want a refund, just send the food"))
        self.assertEqual(keyword_intent("I don’t want a refund, where is my order?"), Intent.CHECK_DELIVERY)

    def test_a_withdrawn_escalation_is_filed_as_the_refund_it_came_from(self):
        record = draft(call("I want a refund", "Okay, don't escalate it"), "ABCDEFGH", CUSTOMER, "2026-12-06T10:05:00+00:00")
        self.assertEqual(record["intent"], Intent.CHECK_REFUND)
