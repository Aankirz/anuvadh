"""The QuickBite CRM sandbox on its own: auth, live order timelines, refunds and tickets."""
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from crm.main import create_app
from crm.store import MemoryStore

KEY = "test-crm-key-0123456789"


class Clock:
    """A clock the test moves forward by hand."""

    def __init__(self):
        self.at = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.at

    def advance(self, minutes):
        self.at += timedelta(minutes=minutes)


class CrmCase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.client = self.enterContext(TestClient(create_app(MemoryStore(), self.clock, KEY)))
        self.client.headers["Authorization"] = f"Bearer {KEY}"

    def ok(self, response, status=200):
        self.assertEqual(response.status_code, status, response.text)
        return response.json()


class Auth(CrmCase):
    def test_requests_without_the_key_are_rejected(self):
        self.assertEqual(self.client.get("/customers", headers={"Authorization": ""}).status_code, 401)

    def test_requests_with_a_wrong_key_are_rejected(self):
        self.assertEqual(self.client.get("/customers", headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_the_key_opens_the_api(self):
        self.assertIn("QB-C101", [row["id"] for row in self.ok(self.client.get("/customers"))])


class Orders(CrmCase):
    def test_seeded_orders_read_as_the_fixtures(self):
        order = self.ok(self.client.get("/orders/QB-1042"))
        self.assertEqual((order["status"], order["amount_inr"], order["customer_id"]), ("Marked delivered", 349, "QB-C101"))
        self.assertEqual(order["status_at"], "2026-12-04T19:42:00+05:30")

    def test_customer_orders_are_newest_first(self):
        orders = self.ok(self.client.get("/customers/QB-C101/orders"))
        self.assertEqual([order["id"] for order in orders], ["QB-1042", "QB-0936"])

    def test_a_sandbox_order_moves_along_its_timeline(self):
        order = self.ok(self.client.post("/sandbox/orders", json={"customer_id": "QB-C105", "scenario": "on_the_way"}), 201)
        self.assertEqual(order["status"], "Out for delivery")
        self.clock.advance(5)
        later = self.ok(self.client.get(f"/orders/{order['id']}"))
        self.assertEqual(later["status"], "Delivered")
        self.assertEqual([step["status"] for step in later["timeline"]][-2:], ["Out for delivery", "Delivered"])

    def test_a_new_sandbox_order_is_the_customers_latest(self):
        order = self.ok(self.client.post("/sandbox/orders", json={"customer_id": "QB-C101", "scenario": "new_order"}), 201)
        self.assertRegex(order["id"], r"^QB-\d{4}$")
        self.assertEqual(self.ok(self.client.get("/customers/QB-C101/orders"))[0]["id"], order["id"])

    def test_a_late_order_never_arrives(self):
        order = self.ok(self.client.post("/sandbox/orders", json={"customer_id": "QB-C105", "scenario": "late"}), 201)
        self.clock.advance(600)
        self.assertEqual(self.ok(self.client.get(f"/orders/{order['id']}"))["status"], "Out for delivery")

    def test_an_unknown_scenario_is_rejected(self):
        response = self.client.post("/sandbox/orders", json={"customer_id": "QB-C101", "scenario": "teleported"})
        self.assertEqual(response.status_code, 422)


class Records(CrmCase):
    def refund(self, **changes):
        body = {"order_id": "QB-1042", "amount_inr": 349, "reason": "Refund request", "call_code": "ABCDEFGH", **changes}
        return self.client.post("/refunds", json=body)

    def test_a_refund_is_approved_after_review(self):
        refund = self.ok(self.refund(), 201)
        self.assertEqual((refund["status"], refund["customer_id"]), ("pending_review", "QB-C101"))
        self.clock.advance(5)
        history = self.ok(self.client.get("/customers/QB-C101/history"))
        self.assertEqual([(row["id"], row["status"]) for row in history["refunds"]], [(refund["id"], "approved")])

    def test_a_refund_above_the_order_total_is_rejected(self):
        self.assertEqual(self.refund(amount_inr=5000).status_code, 422)

    def test_a_refund_for_an_unknown_order_is_rejected(self):
        self.assertEqual(self.refund(order_id="QB-9999").status_code, 404)

    def test_a_ticket_is_found_by_call_code_and_in_history(self):
        ticket = self.ok(self.client.post("/tickets", json={
            "customer_id": "QB-C102", "team": "Supervisor desk", "priority": "high", "sla_hours": 24,
            "title": "Supervisor review", "orders": ["QB-2048"], "summary": "Escalated.", "call_code": "ABCDEFGH",
        }), 201)
        self.assertEqual(self.ok(self.client.get("/tickets", params={"call_code": "ABCDEFGH"})), [ticket])
        self.assertEqual(self.ok(self.client.get("/customers/QB-C102/history"))["tickets"], [ticket])

    def test_a_ticket_for_another_customers_order_is_rejected(self):
        response = self.client.post("/tickets", json={
            "customer_id": "QB-C102", "team": "Refunds", "priority": "normal", "sla_hours": 48,
            "title": "Refund request", "orders": ["QB-1042"],
        })
        self.assertEqual(response.status_code, 422)


class Calls(CrmCase):
    def call(self, code="ABCDEFGH", **changes):
        body = {
            "customer_id": "QB-C101", "started_at": "2026-12-06T12:00:00+05:30", "status": "live",
            "languages": ["en-IN", "kn-IN"],
            "turns": [{"speaker": "customer", "language": "kn-IN", "text": "ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ",
                       "translation": "My order QB-1042 has not come", "at": "2026-12-06T12:00:05+05:30"}],
            **changes,
        }
        return self.client.put(f"/calls/{code}", json=body)

    def test_a_live_call_shows_in_the_customers_history_and_is_updated_in_place(self):
        self.ok(self.call())
        self.ok(self.call(status="ended", outcome="refund_requested", ticket_id="TCK-1A2B3C"))
        calls = self.ok(self.client.get("/customers/QB-C101/history"))["calls"]
        self.assertEqual([(row["code"], row["status"], row["outcome"]) for row in calls],
                         [("ABCDEFGH", "ended", "refund_requested")])
        self.assertEqual(calls[0]["turns"][0]["translation"], "My order QB-1042 has not come")

    def test_calls_are_newest_first(self):
        self.ok(self.call("AAAAAAAA"))
        self.ok(self.call("BBBBBBBB", started_at="2026-12-06T13:00:00+05:30"))
        calls = self.ok(self.client.get("/customers/QB-C101/history"))["calls"]
        self.assertEqual([row["code"] for row in calls], ["BBBBBBBB", "AAAAAAAA"])

    def test_a_call_for_an_unknown_customer_is_rejected(self):
        self.assertEqual(self.call(customer_id="QB-C999").status_code, 404)

    def test_a_call_cannot_move_to_another_customer(self):
        self.ok(self.call())
        self.assertEqual(self.call(customer_id="QB-C102").status_code, 409)

    def test_an_unknown_status_is_rejected(self):
        self.assertEqual(self.call(status="paused").status_code, 422)


if __name__ == "__main__":
    unittest.main()
