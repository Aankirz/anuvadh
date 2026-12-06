import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import app


class Call(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.rep = self.client.post("/api/calls", json={"customer_id": "QB-C101"}).json()
        self.customer = self.client.post("/api/join", json={"code": self.rep["code"]}).json()

    def auth(self, actor):
        return {"Authorization": f"Bearer {actor['token']}"}

    def view(self, actor):
        return self.client.get(f"/api/calls/{self.rep['code']}", headers=self.auth(actor)).json()

    def signal(self, actor, kind, sdp=None):
        return self.client.post(
            f"/api/calls/{self.rep['code']}/voice", headers=self.auth(actor), json={"kind": kind, "sdp": sdp},
        )


class VoiceSignalling(Call):
    def test_offer_reaches_customer_and_answer_reaches_rep(self):
        self.assertEqual(self.signal(self.rep, "offer", "rep-offer").status_code, 200)
        incoming = self.view(self.customer)["voice"]
        self.assertEqual((incoming["state"], incoming["offer"]), ("ringing", "rep-offer"))
        self.assertNotIn("offer", self.view(self.rep)["voice"])
        self.assertEqual(self.signal(self.customer, "answer", "customer-answer").status_code, 200)
        outgoing = self.view(self.rep)["voice"]
        self.assertEqual((outgoing["state"], outgoing["answer"]), ("active", "customer-answer"))

    def test_only_the_rep_can_ring_and_only_a_ringing_call_can_be_answered(self):
        self.assertEqual(self.signal(self.customer, "offer", "x").status_code, 403)
        self.assertEqual(self.signal(self.customer, "answer", "x").status_code, 409)

    def test_either_side_can_hang_up_and_the_rep_can_call_again(self):
        self.signal(self.rep, "offer", "first")
        self.signal(self.customer, "answer", "reply")
        self.signal(self.customer, "hangup")
        ended = self.view(self.rep)["voice"]
        self.assertEqual((ended["state"], ended["ended_by"]), ("ended", "customer"))
        self.signal(self.rep, "offer", "second")
        again = self.view(self.customer)["voice"]
        self.assertEqual((again["state"], again["attempt"], again["offer"]), ("ringing", 2, "second"))

    def test_offer_without_connection_details_is_rejected(self):
        self.assertEqual(self.signal(self.rep, "offer").status_code, 422)


class LiveCaptions(Call):
    def captions(self, stub):
        return patch.object(app.state, "captions", stub)

    def start(self, socket, actor):
        socket.send_json({"token": actor["token"], "language": "kn-IN", "rate": 48000})

    def test_each_finished_phrase_becomes_a_turn_with_a_lookup(self):
        async def stub(audio, language, rate, on_interim, on_phrase, hints):
            self.assertEqual((language, rate), ("kn-IN", 48000))
            self.assertEqual(await anext(audio), bytes(2048))
            await on_phrase("Hello")
            await on_phrase("My order never arrived")

        with self.captions(stub), self.client.websocket_connect(f"/api/calls/{self.rep['code']}/audio") as socket:
            self.start(socket, self.customer)
            self.assertEqual(socket.receive_json()["type"], "ready")
            socket.send_bytes(bytes(2048))
            self.assertEqual([socket.receive_json()["type"] for _ in range(2)], ["saved", "saved"])
            socket.send_text("stop")
        state = self.view(self.rep)
        self.assertEqual([(turn["speaker"], turn["text"]) for turn in state["turns"]],
                         [("customer", "Hello"), ("customer", "My order never arrived")])
        self.assertEqual(state["lookup"]["status"], "ready")
        self.assertIn("QB-1042", {item["data"]["id"] for item in state["lookup"]["evidence"]})

    def test_captions_at_capacity_tell_the_browser_to_wait_longer(self):
        async def stub(audio, language, rate, on_interim, on_phrase, hints):
            raise RuntimeError("1011 RESOURCE_EXHAUSTED: Maximum concurrent sessions exceeded.")

        with self.captions(stub), self.client.websocket_connect(f"/api/calls/{self.rep['code']}/audio") as socket:
            self.start(socket, self.customer)
            self.assertEqual(socket.receive_json()["type"], "ready")
            error = socket.receive_json()
        self.assertEqual((error["type"], error["final"], error["retry_ms"]), ("error", False, 10000))
        self.assertIn("at capacity", error["message"])

    def test_unauthorized_socket_never_starts_captions(self):
        stub = AsyncMock()
        with self.captions(stub), self.client.websocket_connect(f"/api/calls/{self.rep['code']}/audio") as socket:
            socket.send_json({"token": "this-token-is-not-valid", "language": "kn-IN", "rate": 48000})
            self.assertEqual(socket.receive_json()["type"], "error")
        stub.assert_not_called()

    def test_local_mode_explains_that_captions_need_cloud(self):
        with self.client.websocket_connect(f"/api/calls/{self.rep['code']}/audio") as socket:
            self.start(socket, self.customer)
            self.assertIn("Google Cloud", socket.receive_json()["message"])

    def test_disconnected_captions_leave_the_call_usable(self):
        async def stub(audio, language, rate, on_interim, on_phrase, hints):
            async for _ in audio:
                pass

        with self.captions(stub), self.client.websocket_connect(f"/api/calls/{self.rep['code']}/audio") as socket:
            self.start(socket, self.customer)
            self.assertEqual(socket.receive_json()["type"], "ready")
        response = self.client.post(
            f"/api/calls/{self.rep['code']}/turns", headers=self.auth(self.customer),
            json={"id": str(uuid4()), "language": "kn-IN", "text": "Order missing"},
        )
        self.assertEqual(response.status_code, 200)
