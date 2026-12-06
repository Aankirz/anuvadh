"""Live captions: stream one side of the voice call to Speech-to-Text and hand back each finished phrase."""
import asyncio
import logging
import re

from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from .intents import LANGUAGES

logger = logging.getLogger(__name__)

# Google ends a streaming recognition after about five minutes, so the browser reopens the stream before that.
STREAM_SECONDS = 270
MAX_CHUNK_BYTES = 15000
# Google has no Rajasthani speech model; it is written in Devanagari and the Hindi model follows it best.
SPEECH_LANGUAGE = {"raj-IN": "hi-IN"}
BASE_HINTS = ("QuickBite", "refund", "supervisor", "delivery", "order")
TIDY_SECONDS = 3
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


async def stream_captions(
    socket: WebSocket, language: str, rate: int, on_phrase, *, project: str, location: str, model: str, hints=(),
) -> None:
    from google.cloud import speech_v2
    from google.cloud.speech_v2.types import cloud_speech as speech

    options = None if location == "global" else {"api_endpoint": f"{location}-speech.googleapis.com"}
    client = speech_v2.SpeechAsyncClient(client_options=options)
    config = speech.StreamingRecognitionConfig(
        config=recognition_config(language, rate, model, hints),
        streaming_features=speech.StreamingRecognitionFeatures(interim_results=True),
    )
    byte_limit = rate * 2 * (STREAM_SECONDS + 5)

    async def requests():
        yield speech.StreamingRecognizeRequest(
            recognizer=f"projects/{project}/locations/{location}/recognizers/_", streaming_config=config,
        )
        bytes_seen = 0
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()
            if message.get("text") == "stop":
                return
            chunk = message.get("bytes")
            if not chunk:
                continue
            bytes_seen += len(chunk)
            if len(chunk) > MAX_CHUNK_BYTES or len(chunk) % 2:
                raise HTTPException(422, "The microphone sent audio in an unexpected format.")
            if bytes_seen > byte_limit:
                return
            yield speech.StreamingRecognizeRequest(audio=chunk)

    try:
        stream = await client.streaming_recognize(requests=requests(), timeout=STREAM_SECONDS + 15)
        async for response in stream:
            for item in response.results:
                text = item.alternatives[0].transcript.strip() if item.alternatives else ""
                if not text:
                    continue
                if item.is_final:
                    await on_phrase(text)
                else:
                    await socket.send_json({"type": "interim", "text": text})
    finally:
        await client.transport.close()
