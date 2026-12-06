"""Translation between the rep and the customer: a spoken interpreter for what each person hears,
and a checked text translation of every saved turn for what each person reads."""
import asyncio
import logging
import re

from .intents import LANGUAGES, ORDER_ID, order_id

logger = logging.getLogger(__name__)

# Gemini Live Translate language codes. Odia is not supported by Live Translate, so Odia calls get text only.
VOICE_LANGUAGE = {
    "en-IN": "en", "hi-IN": "hi", "kn-IN": "kn", "te-IN": "te", "mr-IN": "mr", "raj-IN": "hi",
    "bn-IN": "bn", "ta-IN": "ta", "ml-IN": "ml", "gu-IN": "gu", "pa-IN": "pa", "ur-IN": "ur",
}
TURN_SECONDS = 3
RETRY_SECONDS = 1
FLUSH_SECONDS = 3
MAX_BEHIND_CHUNKS = 30
# The project allows a fixed number of Live sessions at once (measured 2026-12-06: 16 caption, 11 translation).
BUSY_RETRY_SECONDS = 10
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?")
SETTING = (
    "You are interpreting a customer support call (food delivery or health insurance) between a customer and a support agent. "
    "Keep order numbers like QB-1234, claim numbers like CL-1234, rupee amounts and company names exactly as said. "
    "Use polite, respectful address (for example आप, not तुम)."
)
# Measured on 8 clean calls: without this the interpreter kept the order number in 1 of 8, with it in 7 of 8.
# That also needs the customer's real order numbers (orders_note): without them it mangled 7 of 8 numbers, and a
# different number said by the caller was replaced by a listed one in only 2 of 16 calls, so the list stays.
SPOKEN_ORDERS = (
    " Order and claim numbers are the letters Q B or C L followed by four digits. Say them digit by digit in the target "
    "language, for example QB-3107 is 'Q B three one zero seven', and never change or drop a digit."
)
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
    try:
        async with asyncio.timeout(TURN_SECONDS):
            response = await genai.Client().aio.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0, max_output_tokens=800, thinking_config=types.ThinkingConfig(thinking_budget=0),
                ),
            )
        translated = checked_translation(text, response.text)
    except Exception as error:  # the original turn is always shown; a missing translation never blocks it
        logger.warning("Turn translation failed (%s)", type(error).__name__)
        translated = None
    return {"language": target, "text": translated, "status": "done" if translated else "failed"}


def live_translate_config(target, orders, transcribe=False):
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription=types.AudioTranscriptionConfig() if transcribe else None,
        system_instruction=SETTING + SPOKEN_ORDERS + orders_note(orders),
        translation_config=types.TranslationConfig(target_language_code=target, echo_target_language=False),
    )


async def interpret(audio, rate, target, on_audio, on_status, *, model, orders=(), on_text=None):
    """Speak the speaker's words in the listener's language as they talk. Reconnects until the audio ends."""
    from google import genai
    from google.genai import types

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
                    if part.inline_data and part.inline_data.data:
                        await on_audio(part.inline_data.data)
            if not got_any:
                raise ConnectionError("Gemini Live closed the translation session.")

    reader = asyncio.create_task(relay())
    try:
        await connect_until_done(send, receive, ended, model, target, orders, on_text, on_status)
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)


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
