import asyncio
import io
import logging
import os
import wave

from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from .settings import env

MAX_AUDIO_SECONDS = 90
BILINGUAL_LANGUAGES = ("hi-IN", "en-IN")
logger = logging.getLogger(__name__)


async def transcribe_bilingual(pcm: bytearray, rate: int, project: str) -> str:
    from google import genai
    from google.genai import types

    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)

    client = genai.Client(vertexai=True, project=project, location="global")
    async with client.aio as api:
        response = await api.models.generate_content(
            model="gemini-3.5-transcribe",
            contents=types.Part.from_bytes(data=audio.getvalue(), mime_type="audio/wav"),
            config=types.GenerateContentConfig(
                audio_transcription_config=types.AudioTranscriptionConfig(
                    mode="VERBATIM", language_codes=list(BILINGUAL_LANGUAGES),
                ),
            ),
        )

    if not response.candidates or not response.candidates[0].content:
        return ""
    parts = response.candidates[0].content.parts or []
    text = " ".join(part.text for part in parts if part.text).strip()
    return text or " ".join(
        part.audio_transcription.text for part in parts
        if part.audio_transcription and part.audio_transcription.text
    ).strip()


async def transcribe(socket: WebSocket, language: str, rate: int) -> str:
    from google.cloud import speech_v2
    from google.cloud.speech_v2.types import cloud_speech as speech

    project = env("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("SPEECH_LOCATION", "global")
    model = os.getenv("SPEECH_MODEL", "long")
    options = None if location == "global" else {
        "api_endpoint": f"{location}-speech.googleapis.com",
    }
    client = speech_v2.SpeechAsyncClient(client_options=options)
    config = speech.StreamingRecognitionConfig(
        config=speech.RecognitionConfig(
            explicit_decoding_config=speech.ExplicitDecodingConfig(
                encoding=speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=rate, audio_channel_count=1,
            ),
            language_codes=[language], model=model,
        ),
        streaming_features=speech.StreamingRecognitionFeatures(interim_results=True),
    )

    captured = bytearray() if language in BILINGUAL_LANGUAGES else None
    stopped = False

    async def requests():
        nonlocal stopped
        yield speech.StreamingRecognizeRequest(
            recognizer=f"projects/{project}/locations/{location}/recognizers/_",
            streaming_config=config,
        )
        bytes_seen = 0
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()
            if message.get("text") == "stop":
                stopped = True
                break
            chunk = message.get("bytes")
            if not chunk:
                continue
            bytes_seen += len(chunk)
            if len(chunk) > 15000 or len(chunk) % 2 or bytes_seen > rate * 2 * (MAX_AUDIO_SECONDS + 4):
                raise HTTPException(422, "The audio turn exceeded its limit.")
            if captured is not None:
                captured.extend(chunk)
            yield speech.StreamingRecognizeRequest(audio=chunk)

    final = []
    heard_speech = False
    try:
        stream = await client.streaming_recognize(requests=requests(), timeout=MAX_AUDIO_SECONDS + 15)
        async for response in stream:
            for item in response.results:
                if not item.alternatives:
                    continue
                text = item.alternatives[0].transcript.strip()
                heard_speech = heard_speech or bool(text)
                if item.is_final and text:
                    final.append(text)
                preview = " ".join(final + ([text] if not item.is_final and text else []))
                if preview:
                    await socket.send_json({"type": "interim", "text": preview})
    finally:
        await client.transport.close()
    transcript = " ".join(final)
    if captured and stopped and heard_speech:
        try:
            async with asyncio.timeout(12):
                bilingual = await transcribe_bilingual(captured, rate, project)
            if bilingual:
                return bilingual
        except Exception as error:
            logger.warning("Bilingual transcription failed (%s)", type(error).__name__)
        if transcript:
            await socket.send_json({
                "type": "notice",
                "message": "The bilingual transcription was unavailable. Check the saved live transcript.",
            })
    return transcript
