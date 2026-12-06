"""Anuvadh with the CRM sandbox as its evidence source and the place refunds, escalations and tickets are filed."""
import time
import unittest
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from crm.main import create_app
from crm.store import MemoryStore
from server.app import app, use_evidence
from server.crm import CrmEvidence
from server.evidence import SampleEvidence
from server.lookup import keyword_search
from server.sessions import MemorySessions
from test_crm import KEY, Clock


class DownTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request):
        raise httpx.ConnectError("CRM unreachable", request=request)


class CrmCall(unittest.TestCase):
    transport = None

    def setUp(self):
        self.clock = Clock()
        self.crm = create_app(MemoryStore(), self.clock, KEY)
        self.client = self.enterContext(TestClient(app))
        transport = self.transport or httpx.ASGITransport(app=self.crm)
        use_evidence(app.state, CrmEvidence("http://crm", KEY, SampleEvidence(), transport=transport), keyword_search)
        app.state.sessions = MemorySessions()

    def crm_get(self, path, **params):
        with TestClient(self.crm, headers={"Authorization": f"Bearer {KEY}"}) as crm:
            return crm.get(path, params=params).json()

    def crm_post(self, path, body):
        with TestClient(self.crm, headers={"Authorization": f"Bearer {KEY}"}) as crm:
            return crm.post(path, json=body).json()

    def auth(self, actor):
        return {"Authorization": f"Bearer {actor['token']}"}

    def open_call(self, customer_id):
        rep = self.client.post("/api/calls", json={"customer_id": customer_id}).json()
        customer = self.client.post("/api/join", json={"code": rep["code"]}).json()
        return rep, customer

    def say(self, rep, actor, text):
        response = self.client.post(f"/api/calls/{rep['code']}/turns", headers=self.auth(actor),
                                    json={"id": str(uuid4()), "language": "en-IN", "text": text})
        self.assertEqual(response.status_code, 200, response.text)

    def view(self, rep):
        return self.client.get(f"/api/calls/{rep['code']}", headers=self.auth(rep)).json()

    def act(self, rep):
        lookup = self.view(rep)["lookup"]
        action = lookup["available_actions"][0]
        response = self.client.post(f"/api/calls/{rep['code']}/actions", headers=self.auth(rep), json={
            "kind": action["kind"], "order_id": action["order_id"], "turn_id": lookup["turn_id"],
            "delivery_verified": True, "payment_verified": True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def refund_call(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        return rep, self.act(rep)


class FilesInTheCrm(CrmCall):
    def test_a_refund_is_created_in_the_crm(self):
        rep, record = self.refund_call()
        self.assertEqual(record["crm_status"], "created")
        refunds = self.crm_get("/customers/QB-C101/history")["refunds"]
        self.assertEqual([(row["id"], row["order_id"], row["call_code"]) for row in refunds],
                         [(record["crm_id"], "QB-1042", rep["code"])])
        self.assertEqual(self.view(rep)["case_actions"], [record])

    def test_an_escalation_opens_a_supervisor_ticket(self):
        rep, _ = self.open_call("QB-C102")
        self.say(rep, rep, "I will escalate the matter to my supervisor.")
        record = self.act(rep)
        tickets = self.crm_get("/tickets", call_code=rep["code"])
        self.assertEqual([(row["id"], row["team"], row["orders"]) for row in tickets],
                         [(record["crm_id"], "Supervisor desk", ["QB-2048"])])

    def test_the_confirmed_wrap_up_ticket_is_created_in_the_crm(self):
        rep, record = self.refund_call()
        saved = self.client.post(f"/api/calls/{rep['code']}/wrapup", headers=self.auth(rep),
                                 json={"outcome": "refund_requested", "notes": "Customer was calm."}).json()
        tickets = self.crm_get("/tickets", call_code=rep["code"])
        self.assertEqual([row["id"] for row in tickets], [saved["ticket"]["crm_id"]])
        self.assertEqual(saved["ticket"]["crm_status"], "created")
        self.assertIn("Customer was calm.", tickets[0]["summary"])

    def test_lookups_read_the_live_order_status(self):
        order = self.crm_post("/sandbox/orders", {"customer_id": "QB-C105", "scenario": "on_the_way"})
        rep, customer = self.open_call("QB-C105")
        self.say(rep, customer, f"Where is my order {order['id']}?")
        found = next(item["data"] for item in self.view(rep)["lookup"]["evidence"] if item["kind"] == "order")
        self.assertEqual((found["id"], found["status"]), (order["id"], "Out for delivery"))
        self.clock.advance(5)
        self.say(rep, customer, f"Is order {order['id']} here yet?")
        found = next(item["data"] for item in self.view(rep)["lookup"]["evidence"] if item["kind"] == "order")
        self.assertEqual(found["status"], "Delivered")

    def test_another_customers_order_is_not_shown(self):
        rep, customer = self.open_call("QB-C102")
        self.say(rep, customer, "Check order QB-1042.")
        evidence = self.view(rep)["lookup"].get("evidence", [])
        self.assertNotIn("QB-1042", [item["data"]["id"] for item in evidence if item["kind"] == "order"])


class CrmPage(CrmCall):
    def test_the_crm_page_lists_customers_with_orders_refunds_and_tickets(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        self.act(rep)
        accounts = self.client.get("/api/crm").json()["customers"]
        lakshmi = next(account for account in accounts if account["customer"]["id"] == "QB-C101")
        self.assertIn("QB-1042", [order["id"] for order in lakshmi["orders"]])
        self.assertEqual(len(lakshmi["refunds"]) + len(lakshmi["tickets"]), 1)

    def test_a_demo_order_becomes_the_customers_latest(self):
        created = self.client.post("/api/crm/orders", json={"customer_id": "QB-C101", "scenario": "on_the_way"})
        self.assertEqual(created.status_code, 201, created.text)
        latest = self.client.get("/api/crm").json()["customers"]
        orders = next(a for a in latest if a["customer"]["id"] == "QB-C101")["orders"]
        self.assertEqual(orders[0]["id"], created.json()["id"])

    def test_an_unknown_scenario_is_rejected(self):
        response = self.client.post("/api/crm/orders", json={"customer_id": "QB-C101", "scenario": "free_food"})
        self.assertEqual(response.status_code, 422)


class LiveCallLog(CrmCall):
    def logged(self, code, until):
        """The call's CRM log once `until(log)` holds (it is written in the background)."""
        calls = []
        for _ in range(100):
            calls = self.crm_get("/customers/QB-C101/history")["calls"]
            log = next((row for row in calls if row["code"] == code), None)
            if log and until(log):
                return log
            time.sleep(0.02)
        self.fail(f"The CRM never showed the call as expected: {calls}")

    def test_a_call_shows_in_the_crm_while_it_is_live(self):
        rep, customer = self.open_call("QB-C101")
        self.logged(rep["code"], lambda log: log["status"] == "live")
        self.say(rep, customer, "My order QB-1042 never arrived")
        log = self.logged(rep["code"], lambda log: log["turns"])
        self.assertEqual([(turn["speaker"], turn["text"]) for turn in log["turns"]],
                         [("customer", "My order QB-1042 never arrived")])

    def test_personal_data_is_hidden_in_the_crm_log(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "Call me on 98450 12345 about QB-1042")
        log = self.logged(rep["code"], lambda log: log["turns"])
        self.assertEqual(log["turns"][0]["text"], "Call me on [PHONE_NUMBER] about QB-1042")

    def test_the_wrap_up_ends_the_call_with_its_outcome_and_ticket(self):
        rep, customer = self.open_call("QB-C101")
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        saved = self.client.post(f"/api/calls/{rep['code']}/wrapup", headers=self.auth(rep),
                                 json={"outcome": "refund_requested", "notes": ""}).json()
        log = self.logged(rep["code"], lambda log: log["status"] == "ended")
        self.assertEqual((log["outcome"], log["ticket_id"]), ("refund_requested", saved["ticket"]["crm_id"]))


class CrmDown(CrmCall):
    transport = DownTransport()

    def test_the_action_is_kept_when_the_crm_is_down(self):
        rep, customer = self.open_call_offline()
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        record = self.act(rep)
        self.assertEqual((record["kind"], record["crm_status"]), ("refund", "failed"))
        self.assertNotIn("crm_id", record)
        self.assertEqual(self.view(rep)["case_actions"], [record])

    def test_the_crm_page_says_the_crm_did_not_answer(self):
        self.assertEqual(self.client.get("/api/crm").status_code, 502)

    def test_the_wrap_up_is_saved_when_the_crm_is_down(self):
        rep, customer = self.open_call_offline()
        self.say(rep, customer, "My order QB-1042 never arrived, I want a refund")
        self.act(rep)
        response = self.client.post(f"/api/calls/{rep['code']}/wrapup", headers=self.auth(rep),
                                    json={"outcome": "refund_requested"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["ticket"]["crm_status"], "failed")

    def test_a_call_runs_when_the_crm_log_cannot_be_written(self):
        rep, customer = self.open_call_offline()
        self.say(rep, customer, "My order QB-1042 never arrived")
        self.assertEqual(len(self.view(rep)["turns"]), 1)

    def open_call_offline(self):
        """With the CRM down, customers come from the local fixtures so the call can still start."""
        use_evidence(app.state, OfflineReads("http://crm", KEY, SampleEvidence(), transport=self.transport), keyword_search)
        return self.open_call("QB-C101")


class OfflineReads(CrmEvidence):
    """Reads from the local fixtures, writes to the (unreachable) CRM."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.local = SampleEvidence()

    async def customer(self, customer_id):
        return await self.local.customer(customer_id)

    async def order(self, customer_id, requested=None):
        return await self.local.order(customer_id, requested)


if __name__ == "__main__":
    unittest.main()
