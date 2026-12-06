import asyncio
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from server.speech import accept_tidy, live_config, needs_tidy, new_words, recognition_config, stream_gemini_captions


class CaptionTidy(unittest.TestCase):
    def test_only_a_garbled_order_number_goes_to_gemini(self):
        self.assertTrue(needs_tidy("मेरा ऑर्डर मिनट 3107 नहीं आया"))
        self.assertTrue(needs_tidy("my order Q B 4410 never arrived"))
        self.assertFalse(needs_tidy("నా ఆర్డర్ QB-2048 రాలేదు"))
        self.assertFalse(needs_tidy("I'm sorry your order hasn't arrived."))

    def test_a_rewrite_or_an_answer_is_rejected(self):
        original = "my order Q B 4410 never arrived"
        self.assertEqual(accept_tidy(original, "my order QB-4410 never arrived"), "my order QB-4410 never arrived")
        self.assertEqual(accept_tidy(original, ""), original)
        self.assertEqual(accept_tidy(original, "Sure! " + "I can help with that refund right away. " * 3), original)


class RecognitionConfig(unittest.TestCase):
    def test_chirp_3_removes_noise_and_hints_the_order_number(self):
        config = recognition_config("te-IN", 48000, "chirp_3", ("QB-2048",))
        self.assertTrue(config.denoiser_config.denoise_audio)
        phrases = [phrase.value for phrase in config.adaptation.phrase_sets[0].inline_phrase_set.phrases]
        self.assertIn("QB-2048", phrases)
        self.assertEqual(list(config.language_codes), ["te-IN"])

    def test_rajasthani_uses_the_hindi_speech_model(self):
        self.assertEqual(list(recognition_config("raj-IN", 48000, "chirp_3").language_codes), ["hi-IN"])

    def test_older_models_get_no_chirp_only_settings(self):
        config = recognition_config("en-IN", 48000, "long")
        self.assertFalse(config.denoiser_config.denoise_audio)
        self.assertEqual(len(config.adaptation.phrase_sets), 0)


class GeminiCaptions(unittest.TestCase):
    def test_only_the_new_phrase_is_saved_from_a_repeated_session_transcript(self):
        first = "Hi, my order QB-4410 never arrived."
        self.assertEqual(new_words("", first), first)
        self.assertEqual(new_words(first, first + " भैया, refund कब मिलेगा?"), "भैया, refund कब मिलेगा?")
        # Smart formatting re-punctuated the earlier phrase; the saved words are still skipped.
        self.assertEqual(new_words(first, "Hi, my order QB-4410 never arrived! Where is it?"), "Where is it?")
        self.assertEqual(new_words(first, first), "")

    def test_rajasthani_uses_hindi_and_no_real_order_number_is_hinted(self):
        config = live_config("raj-IN").input_audio_transcription
        self.assertEqual(config.language_codes, ["hi-IN"])
        self.assertIn("QuickBite", config.custom_vocabulary)
        self.assertFalse([word for word in config.custom_vocabulary if re.search(r"\d", word)])


ECHO = "'QuickBite', 'refund', 'supervisor', 'delivery', 'order', 'QB order number', 'order QB-', 'QB hyphen four digits'"


def message(interim=None, final=None):
    text = lambda value: value if value is None else SimpleNamespace(text=value)  # noqa: E731
    return SimpleNamespace(server_content=SimpleNamespace(
        interim_input_transcription=text(interim), input_transcription=text(final)))


class FakeLive:
    """A Gemini Live session that answers with the given messages, then waits for the audio to end."""

    def __init__(self, messages):
        self.messages = messages

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send_realtime_input(self, **kwargs):
        pass

    async def receive(self):
        for item in self.messages:
            yield item
        await asyncio.sleep(3600)


def caption(messages):
    """Run the production caption loop against a fake session; return (previews, saved phrases)."""
    from google import genai

    previews, saved = [], []

    async def audio():
        await asyncio.sleep(0.05)
        yield bytes(3200)

    async def on_interim(text):
        previews.append(text)

    async def on_phrase(text):
        saved.append(text)

    client = SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kwargs: FakeLive(messages))))
    with patch.object(genai, "Client", lambda: client):
        asyncio.run(stream_gemini_captions(audio(), "en-IN", 16000, on_interim, on_phrase, model="gemini"))
    return previews, saved


class GeminiUnclearAudio(unittest.TestCase):
    def test_the_vocabulary_list_written_back_as_a_caption_is_not_shown_or_saved(self):
        previews, saved = caption([message(interim=ECHO), message(final=ECHO),
                                   message(final=ECHO + " Where is my order?")])
        self.assertEqual(previews, [])
        self.assertEqual(saved, ["Where is my order?"])

    def test_a_caller_naming_a_hint_word_is_still_saved(self):
        _, saved = caption([message(final="I said 'refund', not 'replace'.")])
        self.assertEqual(saved, ["I said 'refund', not 'replace'."])

    def test_a_message_without_text_does_not_end_the_captions(self):
        _, saved = caption([message(interim=None), SimpleNamespace(server_content=SimpleNamespace(
            interim_input_transcription=SimpleNamespace(text=None), input_transcription=SimpleNamespace(text=None))),
            message(final="Hello.")])
        self.assertEqual(saved, ["Hello."])
