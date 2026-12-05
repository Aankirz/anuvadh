"""Live captions: stream one side of the voice call to Speech-to-Text and hand back each finished phrase."""
from fastapi import HTTPException, WebSocket, WebSocketDisconnect

# Google ends a streaming recognition after about five minutes, so the browser reopens the stream before that.
STREAM_SECONDS = 270
MAX_CHUNK_BYTES = 15000


async def stream_captions(
    socket: WebSocket, language: str, rate: int, on_phrase, *, project: str, location: str, model: str,
) -> None:
    from google.cloud import speech_v2
    from google.cloud.speech_v2.types import cloud_speech as speech

    options = None if location == "global" else {"api_endpoint": f"{location}-speech.googleapis.com"}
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
