import asyncio
import json
import unittest
from pathlib import Path

from server.app import app
from server.privacy import GoogleMasker, regex_mask
from tests.test_wrapup import WrapUpFlow

CASES = json.loads((Path(__file__).parent / "data/pii_cases.json").read_text(encoding="utf-8"))
# Names and addresses need DLP or Gemini; the regex pass covers the fixed formats.
REGEX_TYPES = {"PHONE", "EMAIL", "UPI", "AADHAAR", "PAN", "CARD", "BANK_ACCOUNT"}


class RegexMask(unittest.TestCase):
    def test_order_numbers_amounts_and_times_survive(self):
        text = "Order QB-1042 and QB 2048 cost ₹1,250 at 7:30 pm; refunds take 5 to 7 working days."
        self.assertEqual(regex_mask(text), text)

    def test_phone_numbers_in_any_script_are_masked(self):
        for text in ("Call 98450 12345", "Call +91 98450-12345", "कॉल ९८४५० १२३४५", "ಕರೆ ೯೮೪೫೦ ೧೨೩೪೫"):
            self.assertEqual(regex_mask(text).split()[-1], "[PHONE_NUMBER]", text)

    def test_email_upi_and_aadhaar_are_masked(self):
        masked = regex_mask("Mail ravi.k@outlook.com, pay ravi@okhdfcbank, Aadhaar 2345 6789 0123.")
        self.assertEqual(masked, "Mail [EMAIL_ADDRESS], pay [UPI_ID], Aadhaar [INDIA_AADHAAR_INDIVIDUAL].")

    def test_the_callers_own_name_is_masked(self):
        self.assertEqual(regex_mask("Lakshmi Rao called about QB-1042.", ["Lakshmi Rao"]), "[PERSON_NAME] [PERSON_NAME] called about QB-1042.")

    def test_labelled_lines_keep_every_must_keep_phrase(self):
        for case in CASES:
            masked = regex_mask(case["text"])
            for phrase in case["keep"]:
                self.assertIn(phrase, masked, case["id"])

    def test_labelled_fixed_format_pii_is_hidden(self):
        for case in CASES:
            masked = regex_mask(case["text"])
            for span in case["pii"]:
                if span["type"] in REGEX_TYPES:
                    self.assertNotIn(span["text"], masked, case["id"])


class GeminiFallback(unittest.TestCase):
    def test_dlp_names_are_used_when_gemini_fails(self):
        masker = object.__new__(GoogleMasker)
        masker.model, masker.structured, masker.everything = "model", "structured", "everything"
        calls = []

        async def dlp(texts, config):
            calls.append(config)
            return ["[PERSON_NAME] called" if config == "everything" else "Asha called"]

        async def people(texts):
            raise TimeoutError

        masker.dlp, masker.people = dlp, people
        self.assertEqual(asyncio.run(masker(["Asha called"])), ["[PERSON_NAME] called"])
        self.assertEqual(calls, ["structured", "everything"])


class SavedRecord(WrapUpFlow):
    def personal_call(self):
        rep, customer = self.refund_call()
        self.say(rep, customer, "Call me on 98450 12345 or pay back to lakshmi@okhdfcbank, order QB-1042.")
        return rep

    def test_saved_record_and_history_are_masked_but_the_live_call_is_not(self):
        rep = self.personal_call()
        saved = self.wrapup(rep, "refund_requested", "Customer gave 98450 12345 for a callback").json()
        texts = [turn["text"] for turn in saved["turns"]] + [saved["summary"], saved["notes"], saved["ticket"]["notes"]]
        for text in texts:
            self.assertNotIn("98450 12345", text)
            self.assertNotIn("lakshmi@okhdfcbank", text)
        self.assertIn("Call me on [PHONE_NUMBER] or pay back to [UPI_ID], order QB-1042.", texts)
        self.assertNotIn("Lakshmi", saved["summary"])
        self.assertIn("98450 12345", self.view(rep)["turns"][-1]["text"])

    def test_history_holds_the_masked_record(self):
        rep = self.personal_call()
        self.wrapup(rep, "refund_requested")
        history = app.state.sessions.history[0]
        self.assertEqual(history["masked_by"], "regex")
        self.assertNotIn("98450 12345", " ".join(turn["text"] for turn in history["turns"]))

    def test_saving_twice_returns_the_same_masked_record(self):
        rep = self.personal_call()
        first = self.wrapup(rep, "refund_requested").json()
        self.assertEqual(self.wrapup(rep, "refund_requested").json(), first)

    def test_a_masking_failure_still_saves_with_the_regex_mask(self):
        async def broken(texts, names=()):
            raise RuntimeError("DLP unavailable")

        app.state.mask = broken
        rep = self.personal_call()
        with self.assertLogs("server.privacy", "WARNING") as logs:
            response = self.wrapup(rep, "refund_requested")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["masked_by"], "regex")
        self.assertEqual(app.state.sessions.history[0]["code"], rep["code"])
        self.assertNotIn("98450", " ".join(turn["text"] for turn in response.json()["turns"]))
        self.assertNotIn("98450", "".join(logs.output))
