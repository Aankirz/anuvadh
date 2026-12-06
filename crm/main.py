"""QuickBite CRM and order sandbox: customers, live orders, refunds and tickets behind one bearer API key.

Run locally: CRM_API_KEY=dev-crm-key uvicorn crm.main:app --port 8100
"""
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request
from pydantic import BaseModel, Field

from .orders import IST, SCENARIOS, now, order_view, refund_view, scenario_order
from .store import FirestoreStore, MemoryStore

MAX_TICKET_ORDERS = 10
MAX_NEW_ID_TRIES = 20
MAX_CALL_TURNS = 200
MAX_TURN_CHARS = 2000


class NewRefund(BaseModel):
    order_id: str = Field(max_length=20)
    # Up to ₹10 lakh: a claim review on a health insurance claim can be far larger than a food refund.
    amount_inr: int = Field(gt=0, le=1_000_000)
    reason: str = Field(min_length=1, max_length=200)
    call_code: str = Field(default="", max_length=16)


class NewTicket(BaseModel):
    customer_id: str = Field(max_length=20)
    team: str = Field(min_length=1, max_length=60)
    priority: Literal["low", "normal", "high", "urgent"]
    sla_hours: int = Field(gt=0, le=168)
    title: str = Field(min_length=1, max_length=120)
    orders: list[str] = Field(default_factory=list, max_length=MAX_TICKET_ORDERS)
    summary: str = Field(default="", max_length=4000)
    call_code: str = Field(default="", max_length=16)


class CallTurn(BaseModel):
    speaker: Literal["rep", "customer"]
    language: str = Field(max_length=12)
    text: str = Field(max_length=MAX_TURN_CHARS)
    translation: str | None = Field(default=None, max_length=MAX_TURN_CHARS)
    at: str = Field(max_length=40)


class CallLog(BaseModel):
    """One support call as the desk last saw it: live while it runs, ended with its outcome after wrap-up."""
    customer_id: str = Field(max_length=20)
    started_at: str = Field(max_length=40)
    status: Literal["live", "ended"]
    languages: list[str] = Field(default_factory=list, max_length=4)
    turns: list[CallTurn] = Field(default_factory=list, max_length=MAX_CALL_TURNS)
    outcome: str | None = Field(default=None, max_length=40)
    ticket_id: str | None = Field(default=None, max_length=20)


class NewSandboxOrder(BaseModel):
    customer_id: str = Field(max_length=20)
    scenario: Literal[tuple(SCENARIOS)]
    item: str | None = Field(default=None, max_length=80)
    amount_inr: int | None = Field(default=None, gt=0, le=100_000)


def record_id(prefix):
    return lambda: f"{prefix}-{secrets.token_hex(3).upper()}"


def new_order_id():
    """Same shape as the fixture ids (QB-1042), so the call desk recognises them when spoken."""
    return f"QB-{secrets.randbelow(9000) + 1000}"


def require_key(request: Request, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    expected = request.app.state.api_key
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "Send the CRM API key as a bearer token.", headers={"WWW-Authenticate": "Bearer"})


async def open_store():
    if os.getenv("ANUVADH_MODE", "local") != "cloud":
        return MemoryStore()
    store = FirestoreStore(os.environ["GOOGLE_CLOUD_PROJECT"])
    await store.seed()
    return store


def create_app(store=None, clock=now, api_key=None):
    """The sandbox app. Tests pass their own store, clock and key; a deployment reads them from the environment."""

    @asynccontextmanager
    async def lifespan(app):
        if not app.state.api_key:
            app.state.api_key = os.getenv("CRM_API_KEY") or ""
            if not app.state.api_key:
                raise RuntimeError("Set CRM_API_KEY.")
        if app.state.store is None:
            app.state.store = await open_store()
        try:
            yield
        finally:
            await app.state.store.close()

    app = FastAPI(lifespan=lifespan, dependencies=[Depends(require_key)],
                  title="QuickBite CRM sandbox", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.clock, app.state.api_key = store, clock, api_key
    add_routes(app)
    return app


def add_routes(app):
    def store():
        return app.state.store

    def stamp():
        return app.state.clock().astimezone(IST).isoformat()

    async def found(kind, key, message):
        row = await store().get(kind, key)
        if row is None:
            raise HTTPException(404, message)
        return row

    async def create(kind, new_id, row):
        for _ in range(MAX_NEW_ID_TRIES):
            key = new_id()
            if await store().create(kind, key, {**row, "id": key}):
                return {**row, "id": key}
        raise HTTPException(503, "Could not pick a new id. Try again.")

    def newest_first(rows, field):
        return sorted(rows, key=lambda row: datetime.fromisoformat(row[field]), reverse=True)

    @app.get("/customers")
    async def customers():
        return sorted(await store().find("customers"), key=lambda row: row["name"])

    @app.get("/customers/{customer_id}")
    async def customer(customer_id: str):
        return await found("customers", customer_id, "No such customer.")

    @app.get("/customers/{customer_id}/orders")
    async def customer_orders(customer_id: str):
        await found("customers", customer_id, "No such customer.")
        at = app.state.clock()
        orders = [order_view(row, at) for row in await store().find("orders", "customer_id", customer_id)]
        return newest_first(orders, "placed_at")

    @app.get("/orders/{order_id}")
    async def order(order_id: str):
        return order_view(await found("orders", order_id, "No such order."), app.state.clock())

    @app.post("/refunds", status_code=201)
    async def new_refund(body: NewRefund):
        order = await found("orders", body.order_id, "No such order.")
        if body.amount_inr > order["amount_inr"]:
            raise HTTPException(422, "The refund is more than the order total.")
        refund = await create("refunds", record_id("RFD"), {
            **body.model_dump(), "customer_id": order["customer_id"], "created_at": stamp(),
        })
        return refund_view(refund, app.state.clock())

    @app.post("/tickets", status_code=201)
    async def new_ticket(body: NewTicket):
        await found("customers", body.customer_id, "No such customer.")
        for order_id in body.orders:
            order = await store().get("orders", order_id)
            if order is None or order["customer_id"] != body.customer_id:
                raise HTTPException(422, f"Order {order_id} is not on this customer's account.")
        return await create("tickets", record_id("TCK"), {**body.model_dump(), "status": "open", "created_at": stamp()})

    @app.get("/tickets")
    async def tickets(call_code: str):
        return newest_first(await store().find("tickets", "call_code", call_code), "created_at")

    @app.put("/calls/{code}")
    async def log_call(code: Annotated[str, Path(max_length=16)], body: CallLog):
        await found("customers", body.customer_id, "No such customer.")
        existing = await store().get("calls", code)
        if existing and existing["customer_id"] != body.customer_id:
            raise HTTPException(409, "This call belongs to another customer.")
        row = {**body.model_dump(), "code": code, "updated_at": stamp()}
        await store().put("calls", code, row)
        return row

    @app.get("/customers/{customer_id}/history")
    async def history(customer_id: str):
        await found("customers", customer_id, "No such customer.")
        at = app.state.clock()
        refunds = [refund_view(row, at) for row in await store().find("refunds", "customer_id", customer_id)]
        tickets = await store().find("tickets", "customer_id", customer_id)
        calls = await store().find("calls", "customer_id", customer_id)
        return {"refunds": newest_first(refunds, "created_at"), "tickets": newest_first(tickets, "created_at"),
                "calls": newest_first(calls, "started_at")}

    @app.post("/sandbox/orders", status_code=201)
    async def new_sandbox_order(body: NewSandboxOrder):
        """A fresh live order in a known state, so a demo starts from the same place every time."""
        await found("customers", body.customer_id, "No such customer.")
        at = app.state.clock()
        row = scenario_order(None, body.customer_id, body.scenario, at, body.item, body.amount_inr)
        return order_view(await create("orders", new_order_id, row), at)


app = create_app()
