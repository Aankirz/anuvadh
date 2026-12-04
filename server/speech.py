import os

from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from .settings import env

MAX_AUDIO_SECONDS = 90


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

    async def requests():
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
                break
            chunk = message.get("bytes")
            if not chunk:
                continue
            bytes_seen += len(chunk)
            if len(chunk) > 15000 or len(chunk) % 2 or bytes_seen > rate * 2 * (MAX_AUDIO_SECONDS + 4):
                raise HTTPException(422, "The audio turn exceeded its limit.")
            yield speech.StreamingRecognizeRequest(audio=chunk)

    final = []
    try:
        stream = await client.streaming_recognize(requests=requests(), timeout=MAX_AUDIO_SECONDS + 15)
        async for response in stream:
            for item in response.results:
                if not item.alternatives:
                    continue
                text = item.alternatives[0].transcript.strip()
                if item.is_final and text:
                    final.append(text)
                preview = " ".join(final + ([text] if not item.is_final and text else []))
                if preview:
                    await socket.send_json({"type": "interim", "text": preview})
    finally:
        await client.transport.close()
    return " ".join(final)
