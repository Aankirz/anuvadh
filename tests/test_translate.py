import unittest

from server.sessions import attach_translation, languages, listener_language
from server.translate import checked_translation, voice_target


class VoiceLanguages(unittest.TestCase):
    def test_rajasthani_is_interpreted_through_hindi(self):
        self.assertEqual(voice_target("en-IN", "raj-IN"), "hi")

    def test_odia_has_no_voice_interpreter(self):
        self.assertIsNone(voice_target("en-IN", "or-IN"))

    def test_same_language_needs_no_interpreter(self):
        self.assertIsNone(voice_target("hi-IN", "raj-IN"))


class TurnTranslationCheck(unittest.TestCase):
    def test_a_translation_that_keeps_the_order_and_amount_is_shown(self):
        self.assertEqual(checked_translation("मेरा ऑर्डर QB-3107 ₹349 का था", "My order QB-3107 was for ₹349"),
                         "My order QB-3107 was for ₹349")

    def test_a_translation_that_loses_the_order_number_is_rejected(self):
        self.assertIsNone(checked_translation("मेरा ऑर्डर QB-3107 नहीं आया", "My order did not arrive"))

    def test_a_translation_that_adds_an_answer_is_rejected(self):
        self.assertIsNone(checked_translation("नमस्ते", "Hello! I can help you with your refund right away today."))


class CallLanguages(unittest.TestCase):
    def session(self):
        return {"customer_language": "hi-IN", "turns": [{"id": "t1", "speaker": "customer", "language": "hi-IN"}]}

    def test_each_side_hears_the_other_persons_language(self):
        session = {**self.session(), "languages": {"rep": "kn-IN"}}
        self.assertEqual(languages(session), {"rep": "kn-IN", "customer": "hi-IN"})
        self.assertEqual(listener_language(session, "customer"), "kn-IN")

    def test_a_translation_is_attached_to_its_turn(self):
        session = self.session()
        attach_translation(session, "t1", {"language": "en-IN", "text": "Hi", "status": "done"})
        self.assertEqual(session["turns"][0]["translation"]["text"], "Hi")
