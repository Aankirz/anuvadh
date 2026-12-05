import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import app
from server.speech import MAX_AUDIO_SECONDS


class AudioTransport(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.rep = self.client.post("/api/calls", json={"customer_id": "QB-C101"}).json()
        self.customer = self.client.post("/api/join", json={"code": self.rep["code"]}).json()
        self.path = f"/api/calls/{self.rep['code']}/audio"

    def microphones(self, transcribe):
        return patch.object(app.state, "transcribe", transcribe)

    def start(self, socket, token):
        socket.send_json({"token": token, "language": "kn-IN", "rate": 48000, "id": str(uuid4())})

    def test_audio_protocol_saves_a_customer_turn_and_triggers_lookup(self):
        async def stub_transcribe(socket, language, rate):
            self.assertEqual((language, rate), ("kn-IN", 48000))
            self.assertEqual(await socket.receive_bytes(), bytes(2048))
            self.assertEqual(await socket.receive_text(), "stop")
            await socket.send_json({"type": "interim", "text": "Order missing"})
            return "Order missing"

        with self.microphones(stub_transcribe):
            with self.client.websocket_connect(self.path) as socket:
                self.start(socket, self.customer["token"])
                self.assertEqual(socket.receive_json(), {
                    "type": "ready", "speaker": "customer", "max_seconds": MAX_AUDIO_SECONDS,
                })
                socket.send_bytes(bytes(2048))
                socket.send_text("stop")
                self.assertEqual(socket.receive_json()["type"], "interim")
                self.assertEqual(socket.receive_json()["type"], "saved")
                self.assertEqual(socket.receive()["type"], "websocket.close")
        state = self.client.get(
            f"/api/calls/{self.rep['code']}",
            headers={"Authorization": f"Bearer {self.rep['token']}"},
        ).json()
        self.assertEqual(state["turns"][0]["text"], "Order missing")
        self.assertEqual(state["lookup"]["status"], "ready")

    def test_saves_voice_transcript_longer_than_the_typed_turn_limit(self):
        transcript = "Mera order status please. " * 55 + "Check the delivery time."
        self.assertGreater(len(transcript), 1200)

        async def stub_transcribe(socket, language, rate):
            await socket.receive_text()
            return transcript

        with self.microphones(stub_transcribe):
            with self.client.websocket_connect(self.path) as socket:
                self.start(socket, self.customer["token"])
                self.assertEqual(socket.receive_json()["type"], "ready")
                socket.send_text("stop")
                self.assertEqual(socket.receive_json()["type"], "saved")
                self.assertEqual(socket.receive()["type"], "websocket.close")
        state = self.client.get(
            f"/api/calls/{self.rep['code']}",
            headers={"Authorization": f"Bearer {self.rep['token']}"},
        ).json()
        self.assertEqual(state["turns"][0]["text"], transcript)

    def test_unauthorized_socket_never_starts_transcription(self):
        transcribe = AsyncMock()
        with self.microphones(transcribe):
            with self.client.websocket_connect(self.path) as socket:
                self.start(socket, "this-token-is-not-valid")
                self.assertEqual(socket.receive_json()["type"], "error")
            transcribe.assert_not_called()

    def test_disconnected_audio_leaves_the_session_usable(self):
        async def stub_transcribe(socket, language, rate):
            await socket.receive_bytes()

        with self.microphones(stub_transcribe):
            with self.client.websocket_connect(self.path) as socket:
                self.start(socket, self.customer["token"])
                self.assertEqual(socket.receive_json()["type"], "ready")
        response = self.client.post(
            f"/api/calls/{self.rep['code']}/turns",
            headers={"Authorization": f"Bearer {self.customer['token']}"},
            json={"id": str(uuid4()), "language": "kn-IN", "text": "Order missing"},
        )
        self.assertEqual(response.status_code, 200)
