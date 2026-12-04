import asyncio
import json
import os
import re

from .settings import DATA, env


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


CUSTOMERS = load("customers")
ORDERS = load("orders")
POLICIES = load("policies")
ORDER_ID = re.compile(r"\bQB[- ]?\d{4}\b", re.IGNORECASE)


def order_id(text):
    return "QB-" + re.sub(r"\D", "", text) if ORDER_ID.fullmatch(text.strip()) else None


class SampleEvidence:
    async def customer(self, customer_id):
        return next((row for row in CUSTOMERS if row["id"] == customer_id), None)

    async def order(self, customer_id, requested=None):
        rows = [row for row in ORDERS if row["customer_id"] == customer_id]
        if requested:
            return next((row for row in rows if row["id"] == requested), None)
        return max(rows, key=lambda row: row["placed_at"], default=None)

    async def policies(self, query):
        def score(row):
            terms = set(row["keywords"].casefold().split())
            return sum(term in query.casefold() for term in terms)

        ranked = sorted(POLICIES, key=score, reverse=True)
        return [policy_fields(row) for row in ranked if score(row)][:2]


def policy_fields(row):
    return {key: str(row[key]) for key in ("id", "title", "section", "body")}


class GoogleEvidence:
    def __init__(self):
        from google.cloud import discoveryengine_v1
        from google.cloud.sql.connector import create_async_connector

        self.engine = discoveryengine_v1
        location = os.getenv("SEARCH_LOCATION", "global")
        options = None if location == "global" else {
            "api_endpoint": f"{location}-discoveryengine.googleapis.com"
        }
        self.search = self.engine.SearchServiceAsyncClient(client_options=options)
        self.serving_config = env("SEARCH_SERVING_CONFIG")
        self.connect = create_async_connector
        self.connector = None
        self.lock = asyncio.Lock()

    async def fetch(self, sql, *args):
        async with self.lock:
            if self.connector is None:
                self.connector = await self.connect(refresh_strategy="LAZY")
        connection = await self.connector.connect_async(
            env("CLOUD_SQL_INSTANCE"), "asyncpg",
            user=env("CLOUD_SQL_USER"), db=env("CLOUD_SQL_DATABASE"),
            enable_iam_auth=True,
        )
        try:
            row = await connection.fetchrow(sql, *args)
            return dict(row) if row else None
        finally:
            await connection.close()

    async def customer(self, customer_id):
        return await self.fetch(
            "SELECT id, name, city, tier, language FROM customers WHERE id = $1",
            customer_id,
        )

    async def order(self, customer_id, requested=None):
        order = await self.fetch(
            """SELECT id, customer_id, placed_at, status, status_at, amount_inr, item
               FROM orders WHERE customer_id = $1 AND ($2::text IS NULL OR id = $2)
               ORDER BY placed_at DESC LIMIT 1""",
            customer_id, requested,
        )
        if order:
            for key in ("placed_at", "status_at"):
                order[key] = order[key].isoformat()
        return order

    async def policies(self, query):
        request = self.engine.SearchRequest(
            serving_config=self.serving_config, query=query, page_size=3,
        )
        response = await self.search.search(request=request, retry=None, timeout=6)
        policies = []
        async for item in response:
            row = dict(item.document.struct_data)
            if all(row.get(key) for key in ("title", "section", "body")):
                policies.append(policy_fields({**row, "id": item.document.id}))
            if len(policies) == 3:
                break
        return policies
