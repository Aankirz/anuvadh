import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import app
from server.sessions import MemorySessions


class WrapUpFlow(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        app.state.sessions = MemorySessions()

    def open_call(self, customer_id):
        rep = self.client.post("/api/calls", json={"customer_id": customer_id}).json()
        customer = self.client.post("/api/join", json={"code": rep["code"]}).json()
        return rep, customer

    def say(self, call, actor, text, language="en-IN"):
        response = self.client.post(f"/api/calls/{call['code']}/turns", headers=self.auth(actor),
                                    json={"id": str(uuid4()), "language": language, "text": text})
        self.assertEqual(response.status_code, 200, response.text)

    def auth(self, actor):
        return {"Authorization": f"Bearer {actor['token']}"}

    def view(self, rep):
        return self.client.get(f"/api/calls/{rep['code']}", headers=self.auth(rep)).json()

    def wrapup(self, rep, outcome=None, notes=""):
        if outcome is None:
            return self.client.get(f"/api/calls/{rep['code']}/wrapup", headers=self.auth(rep))
        return self.client.post(f"/api/calls/{rep['code']}/wrapup", headers=self.auth(rep),
                                json={"outcome": outcome, "notes": notes})

    def refund_call(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, rep, "Hello, thank you for calling QuickBite. How can I help?")
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        action = self.view(rep)["lookup"]["available_actions"][0]
        response = self.client.post(f"/api/calls/{rep['code']}/actions", headers=self.auth(rep), json={
            "kind": action["kind"], "order_id": action["order_id"], "turn_id": self.view(rep)["lookup"]["turn_id"],
            "delivery_verified": True, "payment_verified": True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.say(rep, rep, "I'm sorry about order QB-1042. I've submitted the refund and you'll get an update within 48 hours.")
        return rep, customer


class Draft(WrapUpFlow):
    def test_refund_call_is_drafted_as_refund_with_a_refunds_ticket(self):
        rep, _ = self.refund_call()
        draft = self.wrapup(rep).json()
        self.assertEqual((draft["outcome"], draft["intent"]), ("refund_requested", "CHECK_REFUND"))
        self.assertEqual((draft["ticket"]["team"], draft["ticket"]["orders"]), ("Refunds", ["QB-1042"]))
        self.assertIn("Lakshmi Rao", draft["summary"])

    def test_a_well_handled_call_passes_every_qa_check(self):
        rep, _ = self.refund_call()
        qa = self.wrapup(rep).json()["qa"]
        self.assertEqual([item["key"] for item in qa["checks"] if not item["passed"]], [])
        self.assertEqual(qa["score"], 100)

    def test_skipping_the_recommended_action_costs_score_and_leaves_follow_up(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order never arrived, can I get a refund?")
        draft = self.wrapup(rep).json()
        self.assertEqual((draft["outcome"], draft["reason"]), ("follow_up", "Next step not taken on the call"))
        failed = {item["key"]: item["tip"] for item in draft["qa"]["checks"] if not item["passed"]}
        self.assertIn("action", failed)
        self.assertTrue(failed["action"])

    def test_a_withdrawn_refund_needs_no_action(self):
        rep, customer = self.open_call("QB-C102")
        self.say(rep, customer, "My order QB-2207 is missing, please refund")
        self.say(rep, customer, "Oh wait, my neighbour had it. No refund needed")
        checks = {item["key"]: item["passed"] for item in self.wrapup(rep).json()["qa"]["checks"]}
        self.assertTrue(checks["action"])

    def test_food_safety_is_escalated_urgently(self):
        rep, customer = self.open_call("QB-C103")
        self.say(rep, customer, "There was a cockroach in my paneer thali, order QB-3107")
        ticket = self.wrapup(rep).json()["ticket"]
        self.assertEqual((ticket["team"], ticket["priority"], ticket["sla_hours"]), ("Food safety", "urgent", 4))

    def test_live_checklist_shows_gaps_during_the_call_to_the_rep_only(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order never arrived, can I get a refund?")
        checklist = {item["key"]: item["passed"] for item in self.view(rep)["checklist"]}
        self.assertFalse(checklist["action"])
        self.assertEqual(len(checklist), 7)
        self.assertNotIn("checklist", self.client.get(f"/api/calls/{rep['code']}", headers=self.auth(customer)).json())

    def test_only_the_rep_can_wrap_up(self):
        rep, customer = self.open_call("QB-C101")
        self.assertEqual(self.wrapup(customer).status_code, 403)


    def test_over_limit_refund_is_filed_as_refund_not_a_supervisor_request(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order QB-4410 never arrived. I want my money back.")
        self.say(rep, rep, "Your case is with a supervisor. I'll share an update.")
        draft = self.wrapup(rep, "escalated").json()
        self.assertEqual((draft["intent"], draft["reason"]), ("CHECK_REFUND", "Refund needs supervisor approval"))

    def test_customer_asking_for_a_supervisor_is_recorded_as_such(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "Order QB-4410 is missing, please escalate this to a supervisor")
        self.assertEqual(self.wrapup(rep, "escalated").json()["reason"], "Customer asked for a supervisor")


class Save(WrapUpFlow):
    def test_saving_records_the_rep_decision_and_feeds_insights(self):
        rep, _ = self.refund_call()
        saved = self.wrapup(rep, "refund_requested", "Customer prefers a call back").json()
        self.assertEqual((saved["saved"], saved["ticket"]["notes"]), (True, "Customer prefers a call back"))
        totals = self.client.get("/api/insights").json()["totals"]
        self.assertEqual((totals["calls"], totals["resolved_share"], totals["open_tickets"]), (1, 100, 1))

    def test_overriding_to_resolved_drops_the_ticket_and_is_flagged(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order never arrived, can I get a refund?")
        saved = self.wrapup(rep, "resolved").json()
        self.assertEqual((saved["ticket"], saved["overridden"], saved["reason"]), (None, True, None))

    def test_saving_twice_keeps_the_first_record(self):
        rep, _ = self.refund_call()
        first = self.wrapup(rep, "refund_requested").json()
        second = self.wrapup(rep, "resolved").json()
        self.assertEqual(second["outcome"], first["outcome"])

    def test_unknown_outcome_is_rejected(self):
        rep, _ = self.refund_call()
        self.assertEqual(self.wrapup(rep, "made_up").status_code, 422)


class Insights(WrapUpFlow):
    def test_unresolved_calls_are_explained_by_reason(self):
        for customer_id in ("QB-C104", "QB-C105"):
            rep, customer = self.open_call(customer_id)
            self.say(rep, customer, "My order never arrived, can I get a refund?")
            self.wrapup(rep, "follow_up")
        data = self.client.get("/api/insights").json()
        self.assertEqual(data["totals"]["resolved_share"], 0)
        self.assertEqual(data["unresolved_reasons"][0], {"label": "Next step not taken on the call", "count": 2, "share": 100})

    def test_empty_history_returns_zeroes_and_no_averages(self):
        totals = self.client.get("/api/insights").json()["totals"]
        self.assertEqual((totals["calls"], totals["avg_qa_score"], totals["avg_wrapup_seconds"]), (0, 0, None))

    def test_after_call_work_time_is_measured(self):
        rep, _ = self.refund_call()
        self.assertGreaterEqual(self.wrapup(rep, "refund_requested").json()["wrapup_seconds"], 0)
        self.assertIsNotNone(self.client.get("/api/insights").json()["totals"]["avg_wrapup_seconds"])


class SlidingExpiryTest(unittest.TestCase):
    def test_using_a_call_extends_it_but_an_expired_call_stays_closed(self):
        from datetime import timedelta
        from server.sessions import now, touch

        live = {"expires_at": now() + timedelta(seconds=5)}
        touch(live)
        self.assertGreater(live["expires_at"], now() + timedelta(minutes=29))
        expired = {"expires_at": now() - timedelta(seconds=1)}
        touch(expired)
        self.assertLess(expired["expires_at"], now())


class CodexReviewFixes(WrapUpFlow):
    def test_a_retracted_food_safety_report_is_not_filed_as_an_escalation(self):
        rep, customer = self.open_call("QB-C102")
        self.say(rep, customer, "मेरे खाने में कॉकरोच मिले।", "hi-IN")
        self.say(rep, customer, "मैं मजाक कर रहा था, खाना अच्छा था। एस्केलेट करना नहीं है।", "hi-IN")
        draft = self.wrapup(rep).json()
        self.assertEqual(draft["outcome"], "resolved")
        self.assertIsNone(draft["ticket"])

    def test_saving_waits_for_a_pending_lookup(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order never arrived")
        app.state.sessions.sessions[rep["code"]]["pending_lookup"] = {"turn_id": "x", "speaker": "customer"}
        self.assertEqual(self.wrapup(rep, "follow_up").status_code, 409)

    def test_a_saved_record_keeps_the_outcome_list(self):
        rep, _ = self.refund_call()
        self.assertEqual(self.wrapup(rep, "refund_requested").status_code, 200)
        reopened = self.wrapup(rep).json()
        self.assertTrue(reopened["saved"])
        self.assertIn("resolved", reopened["outcomes"])


class FoodSafetyAfterEscalation(WrapUpFlow):
    def test_food_safety_on_an_open_case_is_called_out(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order QB-4410 never arrived. I want my money back.")
        lookup = self.view(rep)["lookup"]
        self.client.post(f"/api/calls/{rep['code']}/actions", headers=self.auth(rep), json={
            "kind": "escalate", "order_id": "QB-4410", "turn_id": lookup["turn_id"]})
        self.say(rep, customer, "There was a cockroach in my paneer thali, order QB-4410")
        self.assertIn("Food safety", self.view(rep)["lookup"]["suggestion"])


class RetractionKeepsEarlierComplaint(WrapUpFlow):
    """The production call: missing order, escalated, a cockroach report, then 'I was joking, but the order never came'."""

    def call(self):
        rep, customer = self.open_call("QB-C104")
        self.say(rep, customer, "My order QB-4410 never arrived. I want my money back.")
        self.client.post(f"/api/calls/{rep['code']}/actions", headers=self.auth(rep), json={
            "kind": "escalate", "order_id": "QB-4410", "turn_id": self.view(rep)["lookup"]["turn_id"]})
        self.say(rep, customer, "मेरे पनीर थाली में कॉकरोच मिला, ऑर्डर QB-4410 वाला।", "hi-IN")
        self.say(rep, customer, "सॉरी, मैं मज़ाक कर रहा था। खाना ठीक था, बस ऑर्डर नहीं आया।", "hi-IN")
        return rep

    def test_advice_returns_to_the_open_refund_case(self):
        lookup = self.view(self.call())["lookup"]
        self.assertNotIn("withdrew", lookup["suggestion"])
        self.assertNotIn("like about your order", lookup["reply_draft"])

    def test_the_call_is_not_filed_as_food_safety(self):
        draft = self.wrapup(self.call()).json()
        self.assertEqual(draft["intent"], "CHECK_REFUND")
        self.assertNotEqual(draft["ticket"]["team"], "Food safety")


class InsightLanguages(WrapUpFlow):
    def test_languages_are_shown_by_name(self):
        rep, _ = self.refund_call()
        self.wrapup(rep, "refund_requested")
        self.assertEqual(self.client.get("/api/insights").json()["languages"][0]["label"], "English")


class CustomerSeesTheEnd(WrapUpFlow):
    def test_saving_tells_the_customer_the_call_ended_and_which_ticket_follows(self):
        rep, customer = self.refund_call()
        self.assertIsNone(self.view(customer)["closed"])
        self.wrapup(rep, "refund_requested", "internal note")
        closed = self.view(customer)["closed"]
        self.assertEqual(set(closed["ticket"]), {"id", "team", "sla_hours"})


class RegionalRefundWords(unittest.TestCase):
    def test_kannada_and_telugu_money_back_are_refund_requests(self):
        from server.intents import keyword_intent
        for text in ("ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು", "నాకు డబ్బు తిరిగి కావాలి"):
            self.assertEqual(keyword_intent(text), "CHECK_REFUND", text)


class CustomerListNeedsKey(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.saved, app.state.support_key = app.state.support_key, "right-key"
        self.addCleanup(setattr, app.state, "support_key", self.saved)

    def test_public_config_has_no_customer_names(self):
        self.assertNotIn("customers", self.client.get("/api/config").json())

    def test_customers_need_the_support_key(self):
        self.assertEqual(self.client.get("/api/customers").status_code, 403)
        listed = self.client.get("/api/customers", headers={"X-Support-Key": "right-key"})
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(listed.json())


class UnknownOrder(WrapUpFlow):
    def test_another_customers_order_is_named_as_not_on_this_account(self):
        rep, customer = self.open_call("QB-C102")
        self.say(rep, customer, "Check order QB-4410 and refund it to me")
        lookup = self.view(rep)["lookup"]
        self.assertIn("QB-4410 is not on this customer's account", lookup["suggestion"])
        self.assertNotIn("order", [item["kind"] for item in lookup["evidence"]])


class ReadableValidationErrors(WrapUpFlow):
    def test_a_too_long_turn_gets_one_sentence_without_the_input(self):
        rep, customer = self.open_call("QB-C101")
        response = self.client.post(f"/api/calls/{rep['code']}/turns", headers=self.auth(customer),
                                    json={"id": str(uuid4()), "language": "en-IN", "text": "a" * 5000})
        self.assertEqual(response.status_code, 422)
        self.assertIsInstance(response.json()["detail"], str)
        self.assertNotIn("aaaa", response.text)


class ClosingThanksKeepsTheCase(WrapUpFlow):
    """Production call: a Telugu refund request nobody acted on, then the customer said 'Okay thanks.'"""

    def call(self):
        rep, customer = self.open_call("QB-C102")
        self.say(rep, customer, "నా ఆర్డర్ QB-2048 రాలేదు. నాకు డబ్బు తిరిగి కావాలి.", "te-IN")
        self.say(rep, customer, "Okay thanks.")
        return self.wrapup(rep).json()

    def test_the_ticket_keeps_the_order(self):
        draft = self.call()
        self.assertEqual(draft["ticket"]["orders"], ["QB-2048"])
        self.assertIn("QB-2048", draft["summary"])

    def test_skipping_the_action_still_costs_score(self):
        failed = [item["key"] for item in self.call()["qa"]["checks"] if not item["passed"]]
        self.assertIn("action", failed)


class ProductionMatrixFindings(WrapUpFlow):
    """Cases found by running fresh calls on production for every customer and request type."""

    def test_an_order_still_out_for_delivery_is_not_a_refund_case(self):
        rep, customer = self.open_call("QB-C105")
        self.say(rep, customer, "Order QB-5021 has not come. Refund please.")
        lookup = self.view(rep)["lookup"]
        self.assertIn("still out for delivery", lookup["suggestion"])
        self.assertEqual(lookup["available_actions"], [])
        self.assertEqual(self.wrapup(rep).json()["suggested_outcome"], "resolved")

    def test_summary_reads_as_a_sentence(self):
        rep, customer = self.open_call("QB-C105")
        self.say(rep, customer, "What is the weather today?")
        self.assertIn("called. Reason: General question.", self.wrapup(rep).json()["summary"])

    def test_no_turns_after_the_call_is_saved(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "Where is QB-1042?")
        self.assertEqual(self.wrapup(rep, "follow_up").status_code, 200)
        response = self.client.post(f"/api/calls/{rep['code']}/turns", headers=self.auth(customer),
                                    json={"id": str(uuid4()), "language": "en-IN", "text": "Refund it now"})
        self.assertEqual(response.status_code, 409)

    def test_an_answered_order_number_question_is_resolved(self):
        rep, customer = self.open_call("QB-C103")
        self.say(rep, customer, "What is my order number?")
        self.assertEqual(self.wrapup(rep).json()["suggested_outcome"], "resolved")

    def test_delivery_questions_and_pleasantries_skip_the_model(self):
        from server.intents import is_pleasantry, keyword_intent
        for text in ("Where is my order QB-5021?", "The app says delivered but I never got it",
                     "I don't want a refund, just tell me where QB-4410 is"):
            self.assertEqual(keyword_intent(text), "CHECK_DELIVERY", text)
        self.assertEqual(keyword_intent("QB-4410 never came, refund"), "CHECK_REFUND")
        self.assertTrue(all(is_pleasantry(text) for text in ("Hello", "Okay thanks.", "धन्यवाद")))
        self.assertFalse(is_pleasantry("Okay, where is my order?"))


class OrderCorrection(WrapUpFlow):
    def test_a_corrected_order_number_replaces_the_slip(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "QB-1042 never arrived, refund please")
        self.say(rep, customer, "Sorry, I meant QB-0936")
        self.assertEqual(self.wrapup(rep).json()["ticket"]["orders"], ["QB-0936"])

    def test_two_real_complaints_keep_both_orders(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "QB-1042 never arrived, refund please")
        self.say(rep, customer, "Also QB-0936 never arrived, refund that too")
        self.assertEqual(self.wrapup(rep).json()["ticket"]["orders"], ["QB-0936", "QB-1042"])


class CustomerCanRejoin(WrapUpFlow):
    """Production report: after one device joined, every other device saw "already joined" with no way out."""

    def join(self, code):
        return self.client.post("/api/join", json={"code": code})

    def test_leaving_frees_the_place_for_another_device(self):
        rep, customer = self.open_call("QB-C101")
        self.assertEqual(self.join(rep["code"]).status_code, 409)
        self.assertEqual(self.client.post(f"/api/calls/{rep['code']}/leave", headers=self.auth(customer)).status_code, 200)
        phone = self.join(rep["code"])
        self.assertEqual(phone.status_code, 200)
        self.assertEqual(self.client.get(f"/api/calls/{rep['code']}", headers=self.auth(customer)).status_code, 403)
        self.assertEqual(self.client.get(f"/api/calls/{rep['code']}", headers=self.auth(phone.json())).status_code, 200)

    def test_support_can_let_the_customer_rejoin(self):
        rep, customer = self.open_call("QB-C101")
        self.client.post(f"/api/calls/{rep['code']}/leave", headers=self.auth(rep))
        self.assertFalse(self.view(rep)["customer_joined"])
        self.assertEqual(self.join(rep["code"]).status_code, 200)

    def test_a_stranger_cannot_free_the_place(self):
        rep, customer = self.open_call("QB-C101")
        response = self.client.post(f"/api/calls/{rep['code']}/leave", headers={"Authorization": "Bearer " + "x" * 40})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.join(rep["code"]).status_code, 409)


class TurnLimit(WrapUpFlow):
    def test_a_call_takes_200_turns_then_asks_for_a_new_call(self):
        rep, customer = self.open_call("QB-C101")
        for index in range(200):
            self.say(rep, rep if index % 2 else customer, f"turn {index}")
        response = self.client.post(f"/api/calls/{rep['code']}/turns", headers=self.auth(customer),
                                    json={"id": str(uuid4()), "language": "en-IN", "text": "one more"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("turn limit", response.json()["detail"])

    def test_a_call_too_large_to_store_asks_for_a_new_call(self):
        rep, customer = self.open_call("QB-C101")
        for index in range(125):
            self.say(rep, customer, "ಬ" * 1200, "kn-IN")
        response = self.client.post(f"/api/calls/{rep['code']}/turns", headers=self.auth(customer),
                                    json={"id": str(uuid4()), "language": "kn-IN", "text": "ಬ" * 1200})
        self.assertEqual(response.status_code, 409)


class NewLanguages(WrapUpFlow):
    def test_odia_marathi_and_rajasthani_turns_are_accepted(self):
        rep, customer = self.open_call("QB-C103")
        for language, text in (("mr-IN", "माझी ऑर्डर QB-3107 आली नाही, पैसे परत हवे"),
                               ("or-IN", "ମୋ ଅର୍ଡର QB-3107 ଆସିନାହିଁ"), ("raj-IN", "म्हारो ऑर्डर कोनी आयो")):
            self.say(rep, customer, text, language)
        self.assertEqual(len(self.view(rep)["turns"]), 3)
