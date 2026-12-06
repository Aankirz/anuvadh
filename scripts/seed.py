"""Print SQL that creates and loads the demo customer and order tables from the checked-in fixtures."""
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SCHEMA = """CREATE TABLE IF NOT EXISTS customers (
    id text PRIMARY KEY, name text NOT NULL, city text NOT NULL,
    tier text NOT NULL, language text NOT NULL, enterprise text NOT NULL DEFAULT 'swiggy'
);
ALTER TABLE customers ADD COLUMN IF NOT EXISTS enterprise text NOT NULL DEFAULT 'swiggy';
CREATE TABLE IF NOT EXISTS orders (
    id text PRIMARY KEY, customer_id text NOT NULL REFERENCES customers(id),
    placed_at timestamptz NOT NULL, status text NOT NULL, status_at timestamptz NOT NULL,
    amount_inr integer NOT NULL, item text NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_customer_latest ON orders (customer_id, placed_at DESC);"""


def literal(value):
    if isinstance(value, int):
        return str(value)
    return "'" + value.replace("'", "''") + "'"


def upserts(table):
    rows = json.loads((DATA / f"{table}.json").read_text(encoding="utf-8"))
    for row in rows:
        columns = ", ".join(row)
        values = ", ".join(map(literal, row.values()))
        updates = ", ".join(f"{column} = excluded.{column}" for column in row if column != "id")
        yield f"INSERT INTO {table} ({columns}) VALUES ({values}) ON CONFLICT (id) DO UPDATE SET {updates};"


def sql():
    return "\n".join(["BEGIN;", SCHEMA, *upserts("customers"), *upserts("orders"), "COMMIT;"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(sql())
