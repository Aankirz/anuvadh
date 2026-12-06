import asyncio
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
POLICY_FIELDS = ("id", "title", "section", "body")


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


CUSTOMERS = load("customers")
ORDERS = load("orders")
# Health insurance claims have the same shape as orders (filed = placed_at, billed = amount_inr) plus a `claim` block.
CLAIMS = load("claims")
POLICIES = load("policies")


def policy_fields(row):
    return {key: str(row[key]) for key in POLICY_FIELDS}


CUSTOMER_COLUMNS = "id, name, city, tier, language, enterprise"


class SampleEvidence:
    """Local stand-in for the database, read from the same fixtures the seed script loads into Cloud SQL."""

    async def customers(self):
        return sorted(CUSTOMERS, key=lambda row: row["name"])

    async def customer(self, customer_id):
        return next((row for row in CUSTOMERS if row["id"] == customer_id), None)

    async def order(self, customer_id, requested=None):
        rows = [row for row in ORDERS + CLAIMS if row["customer_id"] == customer_id]
        if requested:
            return next((row for row in rows if row["id"] == requested), None)
        return max(rows, key=lambda row: row["placed_at"], default=None)

    async def policies(self, query):
        def score(row):
            terms = set(row["keywords"].casefold().split())
            return sum(term in query.casefold() for term in terms)

        ranked = sorted(POLICIES, key=score, reverse=True)
        return [policy_fields(row) for row in ranked if score(row)][:2]

    async def close(self):
        pass


class VertexPolicies:
    """Policy passages from Vertex AI Search."""

    def __init__(self, *, serving_config, search_location):
        from google.cloud import discoveryengine_v1

        self.engine = discoveryengine_v1
        options = None if search_location == "global" else {
            "api_endpoint": f"{search_location}-discoveryengine.googleapis.com"
        }
        self.search = self.engine.SearchServiceAsyncClient(client_options=options)
        self.serving_config = serving_config

    async def policies(self, query):
        request = self.engine.SearchRequest(
            serving_config=self.serving_config, query=query, page_size=3,
        )
        response = await self.search.search(request=request, retry=None, timeout=6)
        policies = []
        async for item in response:
            row = dict(item.document.struct_data)
            if all(row.get(key) for key in POLICY_FIELDS[1:]):
                policies.append(policy_fields({**row, "id": item.document.id}))
            if len(policies) == 3:
                break
        return policies

    async def close(self):
        pass


class GoogleEvidence(VertexPolicies):
    """Customers and orders from Cloud SQL; policies from Vertex AI Search."""

    def __init__(self, *, instance, user, database, serving_config, search_location):
        super().__init__(serving_config=serving_config, search_location=search_location)
        self.database = {"instance_connection_string": instance, "user": user, "db": database}
        self.connector = None
        self.lock = asyncio.Lock()

    async def fetch_all(self, sql, *args):
        from google.cloud.sql.connector import create_async_connector

        async with self.lock:
            if self.connector is None:
                self.connector = await create_async_connector(refresh_strategy="LAZY")
        connection = await self.connector.connect_async(
            driver="asyncpg", enable_iam_auth=True, **self.database,
        )
        try:
            return [dict(row) for row in await connection.fetch(sql, *args)]
        finally:
            await connection.close()

    async def fetch(self, sql, *args):
        rows = await self.fetch_all(sql, *args)
        return rows[0] if rows else None

    async def customers(self):
        return await self.fetch_all(f"SELECT {CUSTOMER_COLUMNS} FROM customers ORDER BY name")

    async def customer(self, customer_id):
        return await self.fetch(f"SELECT {CUSTOMER_COLUMNS} FROM customers WHERE id = $1", customer_id)

    async def order(self, customer_id, requested=None):
        # ponytail: claims are not in Cloud SQL; they are read from the fixture. Add a claims table if they ever change.
        if any(row["customer_id"] == customer_id for row in CLAIMS):
            return await SampleEvidence().order(customer_id, requested)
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

    async def close(self):
        if self.connector is not None:
            await self.connector.close_async()
