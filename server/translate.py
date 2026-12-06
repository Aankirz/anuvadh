"""Translation between the rep and the customer: a spoken interpreter for what each person hears,
and a checked text translation of every saved turn for what each person reads."""
import asyncio
import base64
import contextlib
import logging
import os
import re

from .intents import LANGUAGES, ORDER_ID, order_id

logger = logging.getLogger(__name__)

# Gemini Live Translate language codes. Odia is not supported by Live Translate, so Odia calls get text only.
VOICE_LANGUAGE = {
    "en-IN": "en", "hi-IN": "hi", "kn-IN": "kn", "te-IN": "te", "mr-IN": "mr", "raj-IN": "hi",
    "bn-IN": "bn", "ta-IN": "ta", "ml-IN": "ml", "gu-IN": "gu", "pa-IN": "pa", "ur-IN": "ur",
}
TURN_SECONDS = 3
TURN_ATTEMPTS = 2
RETRY_SECONDS = 1
FLUSH_SECONDS = 3
MAX_BEHIND_CHUNKS = 30
# The project allows a fixed number of Live sessions at once (measured 2026-12-06: 16 caption, 11 translation).
BUSY_RETRY_SECONDS = 10
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?")
SETTING = (
    "You are interpreting a customer support call (food delivery or health insurance) between a customer and a support agent. "
    "Keep order numbers like QB-1234, claim numbers like CL-1234, rupee amounts and company names exactly as said. "
    "Use polite, respectful address (for example आप, not तुम). "
    "Keep family relations exactly as said: mother stays mother, never wife; father, son, daughter, husband and wife likewise."
)
# Measured on 8 clean calls: without this the interpreter kept the order number in 1 of 8, with it in 7 of 8.
# That also needs the customer's real order numbers (orders_note): without them it mangled 7 of 8 numbers, and a
# different number said by the caller was replaced by a listed one in only 2 of 16 calls, so the list stays.
SPOKEN_ORDERS = (
    " Order and claim numbers are the letters Q B or C L followed by four digits. Say them digit by digit in the target "
    "language, for example QB-3107 is 'Q B three one zero seven', and never change or drop a digit."
)
# Live Translate always speaks in a copy of the speaker's own voice (it ignores speech_config; measured 2026-12-06:
# output pitch followed the speaker's). For one fixed voice, its translated text is read out by Google's Chirp 3 HD
# voice of the same name: about 1 s a sentence and no refusals at 24 requests at once, where Gemini Flash Lite TTS
# refused 4 of 12 (429).
TTS_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
TTS_SECONDS = 10
# Read a clause out as soon as it ends (or a sentence), so the listener is never far behind.
CLAUSE_END = re.compile(r"[.?!।॥,;:،]\s*$")
MIN_CLAUSE_WORDS = 4
# Words with no end mark are read out once the interpreter has been quiet this long.
# Live Translate's text comes in bursts with pauses inside a sentence; shorter waits read it out word by word.
SENTENCE_PAUSE_SECONDS = 0.6
TURN_PROMPT = """{setting}{orders}
Translate this {source} line into {target}. Reply with the translation only.

Line: {text}"""


def at_capacity(error):
    """Gemini refused a new Live session because every one the project may open is in use."""
    return "RESOURCE_EXHAUSTED" in str(error)


def voice_target(source, target):
    """The Live Translate code to speak in, or None when there is nothing to interpret."""
    if VOICE_LANGUAGE.get(source) is None or VOICE_LANGUAGE.get(target) is None:
        return None
    return None if VOICE_LANGUAGE[source] == VOICE_LANGUAGE[target] else VOICE_LANGUAGE[target]


def orders_note(orders):
    return f" This customer's order or claim numbers: {', '.join(orders)}." if orders else ""


def numbers(text):
    """Order numbers and amounts, which must survive translation unchanged."""
    orders = {order_id(match) for match in ORDER_ID.findall(text)}
    rest = ORDER_ID.sub(" ", text)
    return orders | {amount.replace(",", "") for amount in AMOUNT.findall(rest)}


def checked_translation(original, translated):
    """The translation if it kept every order number and amount, else None. Scripts differ in length a lot
    ("OK" is "ठीक है"), so length only catches a reply that answers or explains instead of translating."""
    translated = (translated or "").strip()
    if not translated or len(translated) > 4 * len(original) + 80:
        return None
    return translated if numbers(original) <= numbers(translated) else None


async def translate_turn(text, source, target, orders, model):
    """A text translation for the listener's screen: {language, text, status}."""
    from google import genai
    from google.genai import types

    prompt = TURN_PROMPT.format(setting=SETTING, orders=orders_note(orders), source=LANGUAGES[source],
                                target=LANGUAGES[target], text=text)
    translated = None
    for attempt in range(TURN_ATTEMPTS):  # a slow or rejected answer gets one more try before "unavailable"
        try:
            async with asyncio.timeout(TURN_SECONDS * (attempt + 1)):
                response = await genai.Client().aio.models.generate_content(
                    model=model, contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0, max_output_tokens=800, thinking_config=types.ThinkingConfig(thinking_budget=0),
                    ),
                )
            translated = checked_translation(text, response.text)
            if translated:
                break
            logger.warning("Turn translation rejected (attempt %d)", attempt + 1)
        except Exception as error:  # the original turn is always shown; a missing translation never blocks it
            logger.warning("Turn translation failed (%s, attempt %d)", type(error).__name__, attempt + 1)
    return {"language": target, "text": translated, "status": "done" if translated else "failed"}


def live_translate_config(target, orders, transcribe=False):
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription=types.AudioTranscriptionConfig() if transcribe else None,
        system_instruction=SETTING + SPOKEN_ORDERS + orders_note(orders),
        translation_config=types.TranslationConfig(target_language_code=target, echo_target_language=False),
    )


_tts = {}


async def access_token():
    import google.auth
    import google.auth.transport.requests

    if "credentials" not in _tts:
        from google.oauth2.credentials import Credentials as UserLogin

        _tts["credentials"], project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        _tts["project"] = os.getenv("GOOGLE_CLOUD_PROJECT") or project
        _tts["user_login"] = isinstance(_tts["credentials"], UserLogin)
    credentials = _tts["credentials"]
    if not credentials.valid:
        await asyncio.to_thread(credentials.refresh, google.auth.transport.requests.Request())
    return credentials.token


async def synthesize(text, voice, language):
    """One clause in a fixed Google voice: 24 kHz 16-bit PCM, the format the browser plays."""
    import httpx

    if "http" not in _tts:
        _tts["http"] = httpx.AsyncClient(timeout=TTS_SECONDS)
    headers = {"Authorization": f"Bearer {await access_token()}"}
    # A person's own login (local runs) must name the project to bill; Cloud Run's service account needs nothing.
    if _tts["user_login"] and _tts["project"]:
        headers["x-goog-user-project"] = _tts["project"]
    response = await _tts["http"].post(TTS_URL, headers=headers, json={
        "input": {"text": text},
        "voice": {"languageCode": f"{language}-IN", "name": f"{language}-IN-Chirp3-HD-{voice}"},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
    })
    response.raise_for_status()
    wav = base64.b64decode(response.json()["audioContent"])
    return wav[wav.find(b"data") + 8:] if wav.startswith(b"RIFF") else wav


class FixedVoice:
    """Collects the interpreter's translated text and reads each finished clause aloud, in order, in one voice.
    Each clause is synthesized as soon as it ends, while the one before it is still playing."""

    def __init__(self, voice, language, on_audio):
        self.voice, self.language, self.on_audio = voice, language, on_audio
        self.pending, self.timer = "", None
        self.sentences = asyncio.Queue()
        self.reader = asyncio.create_task(self.read())

    async def add(self, text):
        self.pending += text
        if self.timer:
            self.timer.cancel()
        if CLAUSE_END.search(self.pending) and len(self.pending.split()) >= MIN_CLAUSE_WORDS:
            self.flush()
        else:
            self.timer = asyncio.get_running_loop().call_later(SENTENCE_PAUSE_SECONDS, self.flush)

    def flush(self):
        if self.pending.strip():
            self.sentences.put_nowait(asyncio.create_task(synthesize(self.pending.strip(), self.voice, self.language)))
        self.pending = ""

    async def read(self):
        while (clause := await self.sentences.get()) is not None:
            try:
                await self.on_audio(await clause)
            except Exception as error:  # one lost sentence; the caller still has the captions
                logger.warning("Reading the translation aloud failed (%s)", type(error).__name__)

    async def close(self):
        """Read what is left, then stop."""
        if self.timer:
            self.timer.cancel()
        self.flush()
        self.sentences.put_nowait(None)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(asyncio.shield(self.reader), FLUSH_SECONDS * 3)
        self.reader.cancel()
        await asyncio.gather(self.reader, return_exceptions=True)


async def interpret(audio, rate, target, on_audio, on_status, *, model, orders=(), on_text=None, voice=None):
    """Speak the speaker's words in the listener's language as they talk. Reconnects until the audio ends.
    With a voice, the translation is read out in that fixed voice instead of a copy of the speaker's."""
    from google import genai
    from google.genai import types

    narrator = FixedVoice(voice, target, on_audio) if voice else None
    if narrator:
        shown = on_text

        async def on_text(text):
            await narrator.add(text)
            if shown:
                await shown(text)

    mime = f"audio/pcm;rate={rate}"
    ended = asyncio.Event()
    # The microphone is read by one long-lived task, so a session that fails mid-read never closes the audio stream.
    chunks = asyncio.Queue()

    async def relay():
        async for chunk in audio:
            if chunks.qsize() >= MAX_BEHIND_CHUNKS:  # reconnecting: drop old audio rather than interpret it late
                chunks.get_nowait()
            chunks.put_nowait(chunk)
        chunks.put_nowait(None)

    async def send(session):
        while (chunk := await chunks.get()) is not None:
            await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=mime))
        ended.set()

    async def receive(session):
        while True:
            got_any = False
            async for message in session.receive():
                got_any = True
                content = message.server_content
                spoken = content and content.output_transcription
                if on_text and spoken and spoken.text:
                    await on_text(spoken.text)
                for part in (content and content.model_turn and content.model_turn.parts) or ():
                    if part.inline_data and part.inline_data.data and not narrator:
                        await on_audio(part.inline_data.data)
            if not got_any:
                raise ConnectionError("Gemini Live closed the translation session.")

    reader = asyncio.create_task(relay())
    try:
        await connect_until_done(send, receive, ended, model, target, orders, on_text, on_status)
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        if narrator:
            await narrator.close()


async def connect_until_done(send, receive, ended, model, target, orders, on_text, on_status):
    from google import genai

    while not ended.is_set():
        try:
            async with genai.Client().aio.live.connect(model=model, config=live_translate_config(target, orders, on_text is not None)) as session:
                await on_status("on")
                sender, receiver = asyncio.create_task(send(session)), asyncio.create_task(receive(session))
                try:
                    await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
                    if receiver.done():
                        receiver.result()
                        raise ConnectionError("Gemini Live closed the translation session.")
                    sender.result()
                    # The speaker stopped: let the interpreter finish the last words.
                    await asyncio.wait({receiver}, timeout=FLUSH_SECONDS)
                finally:
                    for task in (sender, receiver):
                        task.cancel()
                    await asyncio.gather(sender, receiver, return_exceptions=True)
        except Exception as error:
            if ended.is_set():
                return
            busy = at_capacity(error)
            logger.warning("Voice translation stopped (%s%s)", type(error).__name__, ", at capacity" if busy else "")
            await on_status("busy" if busy else "paused")
            await asyncio.sleep(BUSY_RETRY_SECONDS if busy else RETRY_SECONDS)
