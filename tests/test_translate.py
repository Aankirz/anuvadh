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

    def test_a_short_line_in_another_script_is_kept(self):
        self.assertEqual(checked_translation("OK", "ठीक है"), "ठीक है")

    def test_a_translation_that_answers_instead_is_rejected(self):
        answer = "Hello! I can help you with your refund right away. " * 3
        self.assertIsNone(checked_translation("नमस्ते", answer))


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


class InterpreterReconnects(unittest.TestCase):
    def test_audio_after_a_dropped_session_still_reaches_the_next_one(self):
        import asyncio
        from unittest.mock import patch

        from server import translate

        sent, connects = [], []

        class Session:
            def __init__(self, fail):
                self.fail = fail

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def send_realtime_input(self, audio=None, **_):
                sent.append(audio.data)

            def receive(self):
                async def messages():
                    if self.fail:
                        raise ConnectionError("dropped")
                    await asyncio.sleep(10)
                    yield None
                return messages()

        class Live:
            def connect(self, **_):
                connects.append(1)
                return Session(fail=len(connects) == 1)

        class Client:
            aio = type("Aio", (), {"live": Live()})()

        async def microphone():
            for chunk in (b"a", b"b", b"c"):
                await asyncio.sleep(0.05)
                yield chunk

        async def ignore(*_):
            pass

        async def run():
            with patch("google.genai.Client", Client), patch.object(translate, "RETRY_SECONDS", 0), \
                    patch.object(translate, "FLUSH_SECONDS", 0):
                await asyncio.wait_for(translate.interpret(microphone(), 16000, "en", ignore, ignore, model="m"), 5)

        asyncio.run(run())
        self.assertEqual(len(connects), 2)
        self.assertEqual(sent[-1], b"c")
