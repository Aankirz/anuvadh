"""The CRM sandbox (crm/) as the source of customers and live orders, and the place refunds and tickets go.

Lookups run during the call, so every request has a short timeout. A CRM failure while filing a refund or ticket
never loses it: the record stays in the call with crm_status "failed".
"""
import asyncio
import logging
from urllib.parse import quote

import httpx

from .intents import Intent
from .sessions import languages
from .wrapup import INTENT_LABELS, TICKET_ROUTES

logger = logging.getLogger(__name__)
CRM_TIMEOUT_SECONDS = 2
ORDER_FIELDS = ("id", "customer_id", "placed_at", "status", "status_at", "amount_inr", "item", "claim")
PENDING, CREATED, FAILED = "pending", "created", "failed"
# The CRM's own limits for a call log (crm/main.py).
MAX_LOGGED_TURNS = 200
MAX_LOGGED_CHARS = 2000


def segment(value):
    return quote(value, safe="")


class CrmEvidence:
    """Same reads as SampleEvidence and GoogleEvidence. Policies still come from `policies` (Vertex AI Search)."""

    def __init__(self, url, api_key, policies, transport=None):
        self.client = httpx.AsyncClient(
            base_url=url.rstrip("/"), headers={"Authorization": f"Bearer {api_key}"},
            timeout=CRM_TIMEOUT_SECONDS, transport=transport,
        )
        self.policy_source = policies

    async def get(self, path):
        response = await self.client.get(path)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def post(self, path, payload):
        response = await self.client.post(path, json=payload)
        response.raise_for_status()
        return response.json()

    async def put(self, path, payload):
        response = await self.client.put(path, json=payload)
        response.raise_for_status()
        return response.json()

    async def customers(self):
        return await self.get("/customers")

    async def customer(self, customer_id):
        return await self.get(f"/customers/{segment(customer_id)}")

    async def order(self, customer_id, requested=None):
        """The requested order if it is on this customer's account, else their newest. Status is as of now."""
        orders = await self.get(f"/customers/{segment(customer_id)}/orders") or []
        order = next((row for row in orders if row["id"] == requested), None) if requested else next(iter(orders), None)
        return order and {key: order[key] for key in ORDER_FIELDS if key in order}

    async def account(self, customer):
        """Everything the CRM holds for one customer, for the CRM page."""
        orders, history = await asyncio.gather(
            self.get(f"/customers/{segment(customer['id'])}/orders"), self.get(f"/customers/{segment(customer['id'])}/history"),
        )
        return {"customer": customer, "orders": orders or [], "calls": [],
                **(history or {"refunds": [], "tickets": []})}

    async def new_order(self, customer_id, scenario):
        return await self.post("/sandbox/orders", {"customer_id": customer_id, "scenario": scenario})

    async def policies(self, query):
        return await self.policy_source.policies(query)

    async def close(self):
        await self.client.aclose()
        await self.policy_source.close()


def escalation_route(intent):
    return TICKET_ROUTES.get(intent) or TICKET_ROUTES[Intent.REVIEW_ESCALATION]


async def filed(create, what):
    """Run one CRM write. Returns the fields kept on our record: the CRM id, or a failed status."""
    try:
        created = await create
        return {"crm_id": created["id"], "crm_status": CREATED}
    except Exception as error:  # Any CRM problem: keep the local record and say it was not filed.
        logger.warning("CRM %s failed (%s)", what, type(error).__name__)
        return {"crm_status": FAILED}


async def file_case_action(crm, code, customer_id, record):
    """A refund becomes a CRM refund; an escalation becomes a supervisor ticket."""
    label = INTENT_LABELS.get(record.get("intent"), "Customer follow-up")
    if record["kind"] == "refund":
        payload = {"order_id": record["order_id"], "amount_inr": record["amount_inr"], "reason": label, "call_code": code}
        return await filed(crm.post("/refunds", payload), "refund")
    team, priority, sla_hours = escalation_route(record.get("intent"))
    payload = {
        "customer_id": customer_id, "team": team, "priority": priority, "sla_hours": sla_hours, "title": label,
        "orders": [record["order_id"]], "call_code": code,
        "summary": f"Escalation {record['id']} for order {record['order_id']} recorded on the call.",
    }
    return await filed(crm.post("/tickets", payload), "escalation")


async def file_ticket(crm, code, customer_id, ticket):
    payload = {key: ticket[key] for key in ("team", "priority", "sla_hours", "title", "orders")}
    payload["summary"] = "\n\n".join(filter(None, (ticket["summary"], ticket.get("notes"))))
    return await filed(crm.post("/tickets", {**payload, "customer_id": customer_id, "call_code": code}), "ticket")


def call_entry(session, texts, translations, started_at):
    """The call as the CRM keeps it. `texts` and `translations` are the turns' words with personal data hidden."""
    record = session.get("wrapup") or {}
    turns = [
        {"speaker": turn["speaker"], "language": turn["language"], "text": text[:MAX_LOGGED_CHARS],
         "translation": (translated or None) and translated[:MAX_LOGGED_CHARS], "at": turn["at"]}
        for turn, text, translated in zip(session["turns"], texts, translations)
    ]
    spoken = languages(session)
    return {
        "customer_id": session["customer_id"], "started_at": started_at,
        "status": "ended" if record else "live",
        "languages": list(dict.fromkeys((spoken["rep"], spoken["customer"]))),
        "turns": turns[-MAX_LOGGED_TURNS:], "outcome": record.get("outcome"),
        "ticket_id": (record.get("ticket") or {}).get("crm_id"),
    }


class CallLog:
    """Keeps each call's log in the CRM current, in the background. A slow or failed CRM never touches the call.

    At most one write is in flight per call; updates that arrive meanwhile collapse into one more write of the
    latest state, so a burst of turns costs two writes, not one per turn."""

    def __init__(self, crm, read):
        self.crm, self.read = crm, read  # read(code) -> the call's entry, or None if it is gone
        self.running, self.again = {}, set()

    def push(self, code):
        if code in self.running:
            self.again.add(code)
            return
        self.running[code] = asyncio.create_task(self.write(code))

    async def write(self, code):
        try:
            while True:
                self.again.discard(code)
                try:
                    if entry := await self.read(code):
                        await self.crm.put(f"/calls/{segment(code)}", entry)
                except Exception as error:  # noqa: BLE001 - the call goes on without its CRM log
                    logger.warning("CRM call log failed (%s)", type(error).__name__)
                if code not in self.again:
                    return
        finally:
            self.running.pop(code, None)


def attach(record, fields):
    """Our record with the CRM result on it, when it is still waiting for one."""
    if record and record.get("crm_status") == PENDING:
        record.update(fields)
    return record
