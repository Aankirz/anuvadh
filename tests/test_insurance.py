"""Health insurance calls: claim topics from what the customer says, the claim audit, and the desk flow end to end."""
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import app
from server.evidence import CLAIMS
from server.insurance import audit, keyword_topic, rupees
from server.intents import Intent, last_order_id

CLAIM = {row["id"]: row for row in CLAIMS}
# The demo script's customer lines (Marathi), in call order, with the topic each must raise.
SCRIPT = [
    ("आईचं बिल जवळपास दोन लाख झालं. विम्याचे पैसे मात्र एक लाखच आले. बाकीचे का नाही मिळाले?", Intent.CLAIM_SUMMARY),
    ("रूमचं भाडं कशाला कापलं? डॉक्टरांनी सांगितली तीच खोली घेतली होती.", Intent.ROOM_RENT),
    ("औषधांचे आणि तपासण्यांचे पैसेही कापलेत. ते का?", Intent.WRONG_CUT),
    ("हो, दाखल करण्याआधी तपासण्या केल्या होत्या. सोनोग्राफी आणि एंडोस्कोपी असं नाव होतं.", Intent.PRE_HOSPITAL),
    ("दवाखान्यात औषधं संपली होती. आम्ही बाहेरून इंजेक्शनं आणली. पावत्या घरी आहेत.", Intent.OUTSIDE_BILLS),
    ("आता आईला दर महिन्याला पोटातलं पाणी काढायला न्यावं लागतं. त्याचे पैसे मिळतील का?", Intent.POST_HOSPITAL),
    ("पत्रात दारूबद्दल काहीतरी लिहिलंय. माझी आई दारू पीत नाही!", Intent.ALCOHOL_NOTE),
    ("कागद कुठे पाठवू? मला ऑनलाइन जमत नाही.", Intent.CLAIM_DOCUMENTS),
    ("तरीही पैसे नाही मिळाले, तर तक्रार कुठं करायची?", Intent.GRIEVANCE),
]


class ClaimAudit(unittest.TestCase):
    def test_wrong_cuts_and_unclaimed_bills_come_back_after_co_pay(self):
        money = audit(CLAIM["CL-7714"])
        self.assertEqual(sum(item["back_inr"] for item in money["wrong_cuts"]), 22134)
        self.assertEqual(sum(item["back_inr"] for item in money["extras"]), 24880)
        self.assertEqual((money["recoverable_inr"], money["after_review_inr"]), (47014, 148880))

    def test_deductions_add_up_to_what_was_paid(self):
        for row in CLAIMS:
            cuts = sum(cut["inr"] for cut in row["claim"]["deductions"])
            if not row["claim"]["pending_documents"]:
                self.assertEqual(row["amount_inr"] - cuts, row["claim"]["paid_inr"], row["id"])

    def test_rupees_use_indian_grouping(self):
        self.assertEqual([rupees(value) for value in (349, 60454, 101866, 1000000)],
                         ["₹349", "₹60,454", "₹1,01,866", "₹10,00,000"])

    def test_claim_numbers_are_recognised_like_order_numbers(self):
        self.assertEqual(last_order_id("my claim is cl 7714"), "CL-7714")
        self.assertEqual(last_order_id("order QB-1042"), "QB-1042")


class ClaimTopics(unittest.TestCase):
    def test_every_script_line_raises_its_topic(self):
        for text, topic in SCRIPT:
            with self.subTest(text=text):
                self.assertEqual(keyword_topic(text), topic)

    def test_hindi_and_english_lines(self):
        self.assertEqual(keyword_topic("मेरा क्लेम रिजेक्ट क्यों हुआ?"), Intent.CLAIM_SUMMARY)
        self.assertEqual(keyword_topic("Why did you cut my medicine bill?"), Intent.WRONG_CUT)
        self.assertEqual(keyword_topic("Can I get the Ayushman card for her?"), Intent.SCHEMES)

    def test_ambulance_in_either_marathi_spelling(self):
        for text in ("हो, अ‍ॅम्ब्युलन्सने आणलं होतं.", "हो, ॲम्ब्युलन्सने आणलं होतं."):
            self.assertEqual(keyword_topic(text), Intent.OUTSIDE_BILLS, text)


class InsuranceDesk(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def pair(self, customer_id):
        rep = self.client.post("/api/calls", json={"customer_id": customer_id}).json()
        customer = self.client.post("/api/join", json={"code": rep["code"]}).json()
        return rep, customer

    def say(self, actor, text):
        response = self.client.post(f"/api/calls/{actor['code']}/turns", headers={"Authorization": f"Bearer {actor['token']}"},
                                    json={"id": str(uuid4()), "text": text, "language": actor["language"]})
        self.assertEqual(response.status_code, 200)

    def view(self, actor):
        return self.client.get(f"/api/calls/{actor['code']}", headers={"Authorization": f"Bearer {actor['token']}"}).json()

    def test_config_lists_both_companies_and_customers_carry_theirs(self):
        names = {row["id"]: row["name"] for row in self.client.get("/api/config").json()["enterprises"]}
        self.assertEqual(names, {"swiggy": "Swiggy", "star-health": "Star Health Insurance"})
        companies = {row["id"]: row["enterprise"] for row in self.client.get("/api/customers").json()}
        self.assertEqual((companies["QB-C101"], companies["SH-C201"]), ("swiggy", "star-health"))

    def test_marathi_customer_gets_claim_advice_and_a_claim_review(self):
        rep, customer = self.pair("SH-C201")
        self.assertEqual((rep["language"], customer["language"]), ("en-IN", "mr-IN"))
        self.assertEqual(self.view(customer)["enterprise"], "star-health")
        self.say(customer, SCRIPT[2][0])
        lookup = self.view(rep)["lookup"]
        self.assertEqual(lookup["intent"], Intent.WRONG_CUT)
        self.assertIn("IRDAI", lookup["suggestion"])
        self.assertEqual(lookup["recovery"]["recoverable_inr"], 47014)
        self.assertIn("no-ratio-cut", {item["data"]["id"] for item in lookup["evidence"] if item["kind"] == "policy"})
        action = lookup["available_actions"][0]
        self.assertEqual((action["kind"], action["order_id"], action["amount_inr"]), ("refund", "CL-7714", 47014))
        recorded = self.client.post(f"/api/calls/{rep['code']}/actions", headers={"Authorization": f"Bearer {rep['token']}"},
                                    json={**action, "turn_id": lookup["turn_id"], "delivery_verified": True, "payment_verified": True})
        self.assertEqual(recorded.status_code, 200)
        self.assertTrue(recorded.json()["id"].startswith("CR-"))
        self.assertIn("is raised", self.view(rep)["lookup"]["suggestion"])
        # Bills discussed after the review keep their own advice, so the rest of the demo still shows the money.
        self.say(customer, SCRIPT[3][0])
        later = self.view(rep)["lookup"]
        self.assertIn("₹12,800", later["suggestion"])
        self.assertIn(recorded.json()["id"], later["suggestion"])
        self.assertEqual(later["available_actions"], [])
        self.say(rep, "Your claim number is CL-7714. I'm sorry about this. I will send the review today.")
        saved = self.client.post(f"/api/calls/{rep['code']}/wrapup", headers={"Authorization": f"Bearer {rep['token']}"},
                                 json={"outcome": "refund_requested"}).json()
        self.assertEqual((saved["enterprise"], saved["ticket"]["team"]), ("star-health", "Claims review"))
        self.assertIn("about claim CL-7714", saved["summary"])
        self.assertIn("claim review raised", saved["summary"])
        self.assertEqual(saved["outcomes"]["refund_requested"], "Claim review raised")
        insights = self.client.get("/api/insights", params={"enterprise": "star-health"}).json()
        self.assertIn(rep["code"], {call["code"] for call in insights["calls"]})
        food = self.client.get("/api/insights", params={"enterprise": "swiggy"}).json()
        self.assertNotIn(rep["code"], {call["code"] for call in food["calls"]})

    def test_old_policy_rejection_is_sent_for_review(self):
        rep, customer = self.pair("SH-C202")
        self.say(customer, "मेरा क्लेम रिजेक्ट क्यों हुआ?")
        lookup = self.view(rep)["lookup"]
        self.assertIn("6 years", lookup["suggestion"])
        self.assertEqual(lookup["available_actions"][0]["amount_inr"], 148500)

    def test_pending_documents_are_fetched_from_the_hospital(self):
        rep, customer = self.pair("SH-C204")
        self.say(customer, "Why is my son's claim still pending?")
        lookup = self.view(rep)["lookup"]
        self.assertIn("insurer collects them itself", lookup["suggestion"])
        self.assertEqual(lookup["available_actions"][0]["kind"], "escalate")

    def test_small_talk_looks_nothing_up(self):
        rep, customer = self.pair("SH-C201")
        self.say(customer, "नमस्ते")
        self.assertNotEqual(self.view(rep)["lookup"].get("status"), "ready")

    def test_amount_answers_keep_the_bill_topic(self):
        # In the demo the rep asks what the customer paid; a bare amount must not move the panel off that bill.
        rep, customer = self.pair("SH-C201")
        for line, amount_answer in [(SCRIPT[3][0], "सगळं मिळून सोळा हजार रुपये झाले."),
                                    ("हो, अ‍ॅम्ब्युलन्सने आणलं होतं. अडीच हजार दिले.", "अडीच हजार."),
                                    (SCRIPT[5][0], "आतापर्यंत तेरा हजार शंभर रुपये गेले.")]:
            with self.subTest(answer=amount_answer):
                self.say(customer, line)
                topic = self.view(rep)["lookup"]["intent"]
                self.say(customer, amount_answer)
                self.assertEqual(self.view(rep)["lookup"]["intent"], topic)

    def test_suggested_replies_follow_the_demo_script(self):
        rep, customer = self.pair("SH-C201")
        reply = lambda: self.view(rep)["lookup"]["reply_draft"]
        self.say(customer, SCRIPT[2][0])
        self.assertTrue(reply().endswith("Before she was admitted, were any tests or scans done?"))
        self.say(customer, SCRIPT[3][0])
        self.assertIn("How much did you pay for them in total?", reply())
        self.say(customer, "सगळं मिळून सोळा हजार रुपये झाले.")
        self.assertEqual(reply(), "After your 20% share, that is ₹12,800 more for you. "
                                  "And did she come to the hospital by ambulance?")
        self.say(customer, SCRIPT[5][0])
        self.say(customer, "आतापर्यंत तेरा हजार शंभर रुपये गेले.")
        lookup = self.view(rep)["lookup"]
        self.client.post(f"/api/calls/{rep['code']}/actions", headers={"Authorization": f"Bearer {rep['token']}"},
                         json={**lookup["available_actions"][0], "turn_id": lookup["turn_id"],
                               "delivery_verified": True, "payment_verified": True})
        self.assertIn("That is ₹47,014 more. I have raised one claim review", reply())
        self.say(customer, SCRIPT[7][0])
        self.assertIn("the total paid becomes ₹1,48,880 instead of ₹1,01,866", reply())

    def test_the_closing_thank_you_looks_nothing_up(self):
        rep, customer = self.pair("SH-C201")
        self.say(customer, SCRIPT[7][0])
        self.say(customer, "नाही, धन्यवाद.")
        self.assertNotEqual(self.view(rep)["lookup"].get("intent"), Intent.CLAIM_DOCUMENTS)
