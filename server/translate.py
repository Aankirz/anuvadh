"""Translation between the rep and the customer: a spoken interpreter for what each person hears,
and a checked text translation of every saved turn for what each person reads."""
import asyncio
import logging
import re

from .intents import LANGUAGES, ORDER_ID

logger = logging.getLogger(__name__)

# Gemini Live Translate language codes. Odia is not supported by Live Translate, so Odia calls get text only.
VOICE_LANGUAGE = {"en-IN": "en", "hi-IN": "hi", "kn-IN": "kn", "te-IN": "te", "mr-IN": "mr", "raj-IN": "hi"}
TURN_SECONDS = 3
RETRY_SECONDS = 1
FLUSH_SECONDS = 3
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?")
SETTING = (
    "You are interpreting a QuickBite food-delivery support call between a customer and a support agent. "
    "Keep order numbers like QB-1234, rupee amounts and the name QuickBite exactly as said. "
    "Use polite, respectful address (for example आप, not तुम)."
)
TURN_PROMPT = """{setting}{orders}
Translate this {source} line into {target}. Reply with the translation only.

Line: {text}"""


def voice_target(source, target):
    """The Live Translate code to speak in, or None when there is nothing to interpret."""
    if VOICE_LANGUAGE.get(source) is None or VOICE_LANGUAGE.get(target) is None:
        return None
    return None if VOICE_LANGUAGE[source] == VOICE_LANGUAGE[target] else VOICE_LANGUAGE[target]


def orders_note(orders):
    return f" This customer's order numbers: {', '.join(orders)}." if orders else ""


def numbers(text):
    """Order numbers and amounts, which must survive translation unchanged."""
    orders = {"QB-" + re.sub(r"\D", "", match) for match in ORDER_ID.findall(text)}
    rest = ORDER_ID.sub(" ", text)
    return orders | {amount.replace(",", "") for amount in AMOUNT.findall(rest)}


def checked_translation(original, translated):
    """The translation if it kept every order number and amount and is about as long as the original, else None."""
    translated = (translated or "").strip()
    if not translated or not 0.5 <= len(translated) / max(len(original), 1) <= 2:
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


def live_translate_config(target, orders):
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=SETTING + orders_note(orders),
        translation_config=types.TranslationConfig(target_language_code=target, echo_target_language=False),
    )


async def interpret(audio, rate, target, on_audio, on_status, *, model, orders=()):
    """Speak the speaker's words in the listener's language as they talk. Reconnects until the audio ends."""
    from google import genai
    from google.genai import types

    mime = f"audio/pcm;rate={rate}"
    ended = asyncio.Event()

    async def send(session):
        async for chunk in audio:
            await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=mime))
        ended.set()

    async def receive(session):
        while True:
            async for message in session.receive():
                content = message.server_content
                for part in (content and content.model_turn and content.model_turn.parts) or ():
                    if part.inline_data and part.inline_data.data:
                        await on_audio(part.inline_data.data)

    while not ended.is_set():
        try:
            async with genai.Client().aio.live.connect(model=model, config=live_translate_config(target, orders)) as session:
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
            logger.warning("Voice translation stopped (%s)", type(error).__name__)
            await on_status("paused")
            await asyncio.sleep(RETRY_SECONDS)
