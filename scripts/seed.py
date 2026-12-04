"""Emit SQL or Vertex AI Search JSONL from the checked-in demo fixtures."""
import argparse
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def literal(value):
    if isinstance(value, int):
        return str(value)
    return "'" + value.replace("'", "''") + "'"


def sql():
    print("""BEGIN;
CREATE TABLE IF NOT EXISTS customers (
    id text PRIMARY KEY, name text NOT NULL, city text NOT NULL,
    tier text NOT NULL, language text NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id text PRIMARY KEY, customer_id text NOT NULL REFERENCES customers(id),
    placed_at timestamptz NOT NULL, status text NOT NULL, status_at timestamptz NOT NULL,
    amount_inr integer NOT NULL, item text NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_customer_latest ON orders (customer_id, placed_at DESC);""")
    for table in ("customers", "orders"):
        for row in load(table):
            columns = ", ".join(row)
            values = ", ".join(map(literal, row.values()))
            updates = ", ".join(f"{column} = excluded.{column}" for column in row if column != "id")
            print(f"INSERT INTO {table} ({columns}) VALUES ({values}) ON CONFLICT (id) DO UPDATE SET {updates};")
    print("COMMIT;")


def policies():
    for policy in load("policies"):
        document = dict(policy)
        identifier = document.pop("id")
        print(json.dumps({"id": identifier, "structData": document}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("sql", "policies"))
    arguments = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    (sql if arguments.format == "sql" else policies)()
