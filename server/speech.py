"""Live captions: stream one side of the voice call to a speech model and hand back each finished phrase."""
import asyncio
import contextlib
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
FLUSH_SECONDS = 3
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


async def browser_audio(socket: WebSocket, rate: int):
    """Microphone chunks from the browser (16-bit mono PCM) until it says stop or the stream is due to roll over."""
    byte_limit = rate * 2 * (STREAM_SECONDS + 5)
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
        yield chunk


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

    async def requests():
        yield speech.StreamingRecognizeRequest(
            recognizer=f"projects/{project}/locations/{location}/recognizers/_", streaming_config=config,
        )
        async for chunk in browser_audio(socket, rate):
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


def new_words(heard, final):
    """Gemini repeats the whole session in every finished caption; keep only what follows the part already saved."""
    if final.startswith(heard):
        return final[len(heard):].strip()
    # Smart formatting may re-punctuate earlier words, so fall back to skipping as many words as were saved.
    return " ".join(final.split()[len(heard.split()):])


def live_config(language, hints=()):
    from google.genai import types

    return types.LiveConnectConfig(response_modalities=["TEXT"], input_audio_transcription=types.AudioTranscriptionConfig(
        language_codes=[SPEECH_LANGUAGE.get(language, language)],
        custom_vocabulary=[*BASE_HINTS, *hints],
        mode="SMART",  # removes "um", false starts and stutters, and writes order numbers as QB-2048
    ))


async def stream_gemini_captions(socket: WebSocket, language: str, rate: int, on_phrase, *, model: str, hints=()) -> None:
    """Gemini Live transcription: word-by-word previews from about 1 s in, finished phrases 1.4-1.9 s after a pause."""
    from google import genai
    from google.genai import types

    closing = asyncio.Event()
    speaking = asyncio.Event()  # a preview is on screen and its finished phrase has not arrived yet
    mime = f"audio/pcm;rate={rate}"
    async with genai.Client().aio.live.connect(model=model, config=live_config(language, hints)) as session:

        async def send():
            # ponytail: no pause check of our own. Measured: splitting at our own pauses saved ~0.3 s but made
            # Gemini drop, repeat and invent Telugu words; its own pause detection was word-perfect in all languages.
            async for chunk in browser_audio(socket, rate):
                await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=mime))

        async def receive():
            heard = ""
            while True:
                got_any = False
                async for message in session.receive():
                    got_any = True
                    content = message.server_content
                    interim = content and content.interim_input_transcription
                    if interim and interim.text.strip():
                        speaking.set()
                        await socket.send_json({"type": "interim", "text": interim.text.strip()})
                    final = content and content.input_transcription
                    if final and final.text.strip():
                        speaking.clear()
                        text, heard = new_words(heard, final.text.strip()), final.text.strip()
                        if text:
                            await on_phrase(text)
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
            sender.result()  # browser disconnected or sent bad audio: raise it
            # The browser stopped or the stream is rolling over: finish the last phrase before closing.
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
