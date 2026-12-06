import re
import unittest

from server.speech import accept_tidy, live_config, needs_tidy, new_words, recognition_config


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
