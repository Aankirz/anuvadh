"""Live captions: stream one side of the voice call to a speech model and hand back each finished phrase."""
import asyncio
import contextlib
import logging
import re
from difflib import SequenceMatcher

from .intents import LANGUAGES

logger = logging.getLogger(__name__)

# Google has no Rajasthani speech model; it is written in Devanagari and the Hindi model follows it best.
SPEECH_LANGUAGE = {"raj-IN": "hi-IN"}
BASE_HINTS = ("QuickBite", "refund", "supervisor", "delivery", "order")
# Gemini captions are taught the order-number format, never real numbers: given this customer's orders as hints,
# it wrote one of them in place of a different number the caller said in 12 of 20 test calls (bench, 2026-12-06).
# These describe the shape instead and got every spoken number right (20 of 20, ten languages).
ORDER_FORMAT_HINTS = ("QB order number", "order QB-", "QB hyphen four digits", "claim CL-", "CL hyphen four digits")
VOCABULARY = (*BASE_HINTS, *ORDER_FORMAT_HINTS)
# When Gemini can't make out the audio it sometimes writes its custom vocabulary back as the caption, as a quoted
# list ("'QuickBite', 'refund', 'supervisor', ..."; production, 2026-12-06). Two or more quoted entries in a row
# are that list, never something a caller said.
_QUOTED_WORD = "|".join(re.escape(word) for word in sorted(VOCABULARY, key=len, reverse=True))
VOCABULARY_ECHO = re.compile(rf"""(?:['"‘“](?:{_QUOTED_WORD})['"’”][,;]?\s*){{2,}}""", re.IGNORECASE)
TIDY_SECONDS = 3
FLUSH_SECONDS = 3
# Gemini ends a phrase at any short pause, even a breath mid-sentence (real call ZGZDJIDV saved turns starting
# "20% share. I will add it..."). A turn is saved only after the speaker has also been quiet this long, so each
# turn is a whole sentence for the translation, the agent and the CRM.
SENTENCE_GAP_SECONDS = 1.2
TIDY_PROMPT = """You correct live speech-to-text captions from a food-delivery support call.
Language: {language}. Order numbers look like QB-2048 (QB, a hyphen, four digits).{latest}
Fix only clear recognition errors: an order number heard as words, letters or bare digits (write it like QB-2048),
misspelled common words, and missing punctuation. Keep the speaker's language, script and wording.
Never translate, summarise, answer, add or remove meaning. Reply with the corrected caption only.

Caption: {text}"""


def needs_tidy(text):
    """Chirp 3 gets most phrases right; only a four-digit number not written as QB-1234 needs Gemini."""
    written = set(re.findall(r"QB-(\d{4})", text))
    return any(digits not in written for digits in re.findall(r"\d{4}", text))


def accept_tidy(original, tidied):
    """Keep the model's fix only if it is still the same caption (no answers, no rewrites)."""
    tidied = (tidied or "").strip()
    return tidied if tidied and 0.6 <= len(tidied) / max(len(original), 1) <= 1.4 else original


async def tidy_caption(text, language, latest_order, model):
    if not needs_tidy(text):
        return text
    from google import genai
    from google.genai import types

    latest = f" The customer's latest order is {latest_order}." if latest_order else ""
    prompt = TIDY_PROMPT.format(language=LANGUAGES.get(language, language), latest=latest, text=text)
    try:
        async with asyncio.timeout(TIDY_SECONDS):
            response = await genai.Client().aio.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0, max_output_tokens=600, thinking_config=types.ThinkingConfig(thinking_budget=0),
                ),
            )
        return accept_tidy(text, response.text)
    except Exception as error:  # a caption is still useful untidied; never drop the phrase
        logger.warning("Caption tidy failed (%s)", type(error).__name__)
        return text


def recognition_config(language, rate, model, hints=()):
    from google.cloud.speech_v2.types import cloud_speech as speech

    config = speech.RecognitionConfig(
        explicit_decoding_config=speech.ExplicitDecodingConfig(
            encoding=speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=rate, audio_channel_count=1,
        ),
        language_codes=[SPEECH_LANGUAGE.get(language, language)], model=model,
    )
    if model.startswith("chirp_3"):
        # Measured on noisy phone-quality audio: removes background noise and keeps order numbers as QB-2048.
        config.denoiser_config = speech.DenoiserConfig(denoise_audio=True)
        phrases = [{"value": phrase} for phrase in (*BASE_HINTS, *hints)]
        config.adaptation = speech.SpeechAdaptation(phrase_sets=[speech.SpeechAdaptation.AdaptationPhraseSet(
            inline_phrase_set=speech.PhraseSet(phrases=phrases),
        )])
    return config


async def stream_captions(audio, language, rate, on_interim, on_phrase, *, project, location, model, hints=()):
    from google.cloud import speech_v2
    from google.cloud.speech_v2.types import cloud_speech as speech

    options = None if location == "global" else {"api_endpoint": f"{location}-speech.googleapis.com"}
    client = speech_v2.SpeechAsyncClient(client_options=options)
    config = speech.StreamingRecognitionConfig(
        config=recognition_config(language, rate, model, hints),
        streaming_features=speech.StreamingRecognitionFeatures(interim_results=True),
    )

    async def requests():
        yield speech.StreamingRecognizeRequest(
            recognizer=f"projects/{project}/locations/{location}/recognizers/_", streaming_config=config,
        )
        async for chunk in audio:
            yield speech.StreamingRecognizeRequest(audio=chunk)

    try:
        stream = await client.streaming_recognize(requests=requests(), timeout=None)
        async for response in stream:
            for item in response.results:
                text = item.alternatives[0].transcript.strip() if item.alternatives else ""
                if not text:
                    continue
                if item.is_final:
                    await on_phrase(text)
                else:
                    await on_interim(text)
    finally:
        await client.transport.close()


def _spoken(word):
    """A word as said, ignoring punctuation, case and how numbers and rupees are written (Rs 22,134 = ₹22,134)."""
    word = re.sub(r"\W", "", word.lower())
    return "" if word == "rs" else word


def new_words(heard, final):
    """Gemini repeats the whole session in every finished caption; keep only what follows the part already saved.
    It may re-punctuate or re-format the earlier part, so the saved words are found by matching, not counting."""
    if final.startswith(heard):
        return final[len(heard):].strip()
    words = final.split()
    said = [(spoken, i) for i, word in enumerate(words) if (spoken := _spoken(word))]
    before = [spoken for word in heard.split() if (spoken := _spoken(word))]
    blocks = [b for b in SequenceMatcher(None, before, [w for w, _ in said], autojunk=False).get_matching_blocks()
              if b.size]
    if not blocks:
        return final
    return " ".join(words[said[blocks[-1].b + blocks[-1].size - 1][1] + 1:])


def without_vocabulary_echo(text):
    return VOCABULARY_ECHO.sub("", text or "").strip()


def live_config(language):
    from google.genai import types

    return types.LiveConnectConfig(response_modalities=["TEXT"], input_audio_transcription=types.AudioTranscriptionConfig(
        language_codes=[SPEECH_LANGUAGE.get(language, language)],
        custom_vocabulary=list(VOCABULARY),
        mode="SMART",  # removes "um", false starts and stutters, and writes order numbers as QB-2048
    ))


async def stream_gemini_captions(audio, language, rate, on_interim, on_phrase, *, model, hints=()):
    """Gemini Live transcription: word-by-word previews from about 1 s in, finished phrases 1.4-1.9 s after a pause.
    The customer's order numbers (hints) are not used; see ORDER_FORMAT_HINTS."""
    from google import genai
    from google.genai import types

    closing = asyncio.Event()
    speaking = asyncio.Event()  # a preview is on screen and its finished phrase has not arrived yet
    mime = f"audio/pcm;rate={rate}"
    sentence = {"text": "", "saver": None}  # finished phrases of the sentence still being spoken

    async def save_sentence():
        text, sentence["text"] = sentence["text"], ""
        if text:
            await on_phrase(text)

    async def save_after_gap():
        await asyncio.sleep(SENTENCE_GAP_SECONDS)
        await asyncio.shield(save_sentence())  # more speech arriving now must not cancel a save under way

    def keep_listening():
        if sentence["saver"]:
            sentence["saver"].cancel()
            sentence["saver"] = None

    async with genai.Client().aio.live.connect(model=model, config=live_config(language)) as session:

        async def send():
            # ponytail: no pause check of our own. Measured: splitting at our own pauses saved ~0.3 s but made
            # Gemini drop, repeat and invent Telugu words; its own pause detection was word-perfect in all languages.
            async for chunk in audio:
                await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=mime))

        async def receive():
            heard = ""
            while True:
                got_any = False
                async for message in session.receive():
                    got_any = True
                    content = message.server_content
                    interim = content and content.interim_input_transcription
                    if interim and (preview := without_vocabulary_echo(interim.text)):
                        speaking.set()
                        keep_listening()
                        await on_interim(f"{sentence['text']} {preview}".strip())
                    final = content and content.input_transcription
                    if final and (final.text or "").strip():
                        speaking.clear()
                        text, heard = new_words(heard, final.text.strip()), final.text.strip()
                        text = without_vocabulary_echo(text)
                        if text:
                            keep_listening()
                            sentence["text"] = f"{sentence['text']} {text}".strip()
                            sentence["saver"] = asyncio.create_task(save_after_gap())
                        if closing.is_set():
                            return
                if not got_any:
                    raise ConnectionError("Gemini Live closed the transcription session.")

        receiver = asyncio.create_task(receive())
        sender = asyncio.create_task(send())
        try:
            await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
            if receiver.done():
                receiver.result()
                raise ConnectionError("Gemini Live stopped sending captions.")
            sender.result()
            # The audio ended (the browser stopped or the stream is rolling over): finish the last phrase.
            closing.set()
            if not speaking.is_set():
                return
            await session.send_realtime_input(audio_stream_end=True)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(receiver), FLUSH_SECONDS)
        finally:
            for task in (sender, receiver):
                task.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)
            keep_listening()
            await save_sentence()  # the speaker stopped: the sentence so far is complete
