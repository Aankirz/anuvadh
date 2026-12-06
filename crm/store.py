"""Where the sandbox keeps its rows: Firestore collections named crm_<kind> in the cloud, a dict locally and in tests."""
import asyncio
import copy
import json
from pathlib import Path

from .orders import seeded_order

DATA = Path(__file__).resolve().parents[1] / "data"
KINDS = ("customers", "orders", "refunds", "tickets", "calls")


def seed_rows():
    """The same customers, orders and insurance claims as data/, so ids like QB-1042 and CL-7714 keep working."""
    def load(name):
        return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))

    return {"customers": load("customers"), "orders": [seeded_order(row) for row in load("orders") + load("claims")]}


class MemoryStore:
    def __init__(self):
        self.rows = {kind: {} for kind in KINDS}
        self.lock = asyncio.Lock()
        for kind, rows in seed_rows().items():
            self.rows[kind] = {row["id"]: row for row in rows}

    async def get(self, kind, key):
        return copy.deepcopy(self.rows[kind].get(key))

    async def create(self, kind, key, row):
        """Add a row under a new id. False if the id is taken."""
        async with self.lock:
            if key in self.rows[kind]:
                return False
            self.rows[kind][key] = copy.deepcopy(row)
            return True

    async def put(self, kind, key, row):
        self.rows[kind][key] = copy.deepcopy(row)

    async def find(self, kind, field=None, value=None):
        return [copy.deepcopy(row) for row in self.rows[kind].values() if field is None or row.get(field) == value]

    async def close(self):
        pass


class FirestoreStore:
    def __init__(self, project):
        from google.cloud import firestore

        self.client = firestore.AsyncClient(project=project)

    def collection(self, kind):
        return self.client.collection(f"crm_{kind}")

    async def seed(self):
        """Write the fixture customers and orders on start-up. Refunds, tickets and sandbox orders are kept."""
        batch = self.client.batch()
        for kind, rows in seed_rows().items():
            for row in rows:
                batch.set(self.collection(kind).document(row["id"]), row)
        await batch.commit(timeout=10)

    async def get(self, kind, key):
        return (await self.collection(kind).document(key).get(timeout=5)).to_dict()

    async def create(self, kind, key, row):
        from google.api_core.exceptions import AlreadyExists

        try:
            await self.collection(kind).document(key).create(row, timeout=5)
            return True
        except AlreadyExists:
            return False

    async def put(self, kind, key, row):
        await self.collection(kind).document(key).set(row, timeout=5)

    async def find(self, kind, field=None, value=None):
        from google.cloud.firestore import FieldFilter

        query = self.collection(kind)
        if field is not None:
            query = query.where(filter=FieldFilter(field, "==", value))
        return [snapshot.to_dict() async for snapshot in query.stream(timeout=10)]

    async def close(self):
        self.client.close()
