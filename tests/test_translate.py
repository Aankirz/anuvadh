import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from server.sessions import attach_translation, languages, listener_language
from server.translate import checked_translation, interpret, voice_target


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


class FakeTranslateSession:
    """Live Translate that sends the given (text, audio) messages, then waits for the speaker to stop."""

    def __init__(self, messages):
        self.messages = messages

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send_realtime_input(self, **kwargs):
        pass

    async def receive(self):
        for text, audio, pause in self.messages:
            await asyncio.sleep(pause)
            parts = [SimpleNamespace(inline_data=SimpleNamespace(data=audio))] if audio else []
            yield SimpleNamespace(server_content=SimpleNamespace(
                output_transcription=SimpleNamespace(text=text) if text else None,
                model_turn=SimpleNamespace(parts=parts)))
        await asyncio.sleep(3600)


def interpreted(messages, voice, speaking_seconds=1.5, slow=None):
    slow = slow or {}
    """Run the production interpreter against a fake session; return (audio played, sentences read aloud)."""
    from google import genai

    played, read = [], []

    async def audio():
        await asyncio.sleep(speaking_seconds)
        yield bytes(3200)

    async def on_audio(chunk):
        played.append(chunk)

    async def on_status(status):
        pass

    async def fake_synthesize(text, voice_name, language):
        read.append((text, voice_name))
        await asyncio.sleep(slow.get(text, 0))
        return b"male:" + text.encode()

    client = SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kwargs: FakeTranslateSession(messages))))
    with patch.object(genai, "Client", lambda: client), patch("server.translate.synthesize", fake_synthesize), \
            patch("server.translate.FLUSH_SECONDS", 0.3):
        asyncio.run(interpret(audio(), 16000, "en", on_audio, on_status, model="live-translate", voice=voice))
    return played, read


class OneFixedVoice(unittest.TestCase):
    def test_the_translation_is_read_in_the_fixed_voice_not_the_speakers(self):
        played, read = interpreted([("My order ", b"copy", 0), ("never came at all.", b"copy", 0)], "Charon")
        self.assertEqual(read, [("My order never came at all.", "Charon")])
        self.assertNotIn(b"copy", played)

    def test_a_sentence_without_an_end_mark_is_read_after_a_pause(self):
        _, read = interpreted([("I want a refund", None, 0), (" please.", None, 1.3)], "Charon", speaking_seconds=2.5)
        self.assertEqual([text for text, _ in read], ["I want a refund", "please."])

    def test_the_last_words_are_read_when_the_speaker_stops(self):
        _, read = interpreted([("Where is it", None, 0)], "Charon", speaking_seconds=0.1)
        self.assertEqual([text for text, _ in read], ["Where is it"])

    def test_clauses_are_read_in_order_as_soon_as_they_end(self):
        played, _ = interpreted([("My order QB-1042, ", None, 0), ("it never came to me. ", None, 0), ("Refund it.", None, 0)],
                                "Charon")
        self.assertEqual(played, [b"male:My order QB-1042, it never came to me.", b"male:Refund it."])

    def test_a_slow_clause_still_plays_before_the_next_one(self):
        played, _ = interpreted([("My order never came to me at all. ", None, 0), ("Please refund it now.", None, 0)],
                                "Charon", slow={"My order never came to me at all.": 0.3})
        self.assertEqual(played, [b"male:My order never came to me at all.", b"male:Please refund it now."])

    def test_a_short_clause_waits_for_more_words(self):
        _, read = interpreted([("Yes, ", None, 0), ("I paid for it online.", None, 0)], "Charon")
        self.assertEqual([text for text, _ in read], ["Yes, I paid for it online."])

    def test_without_a_voice_the_speakers_own_voice_is_played(self):
        played, read = interpreted([("Hello.", b"copy", 0)], None)
        self.assertEqual((played, read), ([b"copy"], []))


class TextTranslationRetry(unittest.TestCase):
    def translated(self, answers):
        from google import genai

        from server.translate import translate_turn

        replies = iter(answers)

        async def generate_content(**kwargs):
            answer = next(replies)
            if isinstance(answer, Exception):
                raise answer
            return SimpleNamespace(text=answer)

        client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
        with patch.object(genai, "Client", lambda: client):
            return asyncio.run(translate_turn("Mera order nahi aaya", "hi-IN", "en-IN", [], "flash-lite"))

    def test_a_timeout_is_tried_once_more(self):
        result = self.translated([TimeoutError(), "My order didn't arrive."])
        self.assertEqual((result["status"], result["text"]), ("done", "My order didn't arrive."))

    def test_two_failures_show_the_line_as_unavailable(self):
        self.assertEqual(self.translated([TimeoutError(), TimeoutError()])["status"], "failed")
