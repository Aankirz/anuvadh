"""Load the demo rows and grant the runtime read-only database access."""
import argparse
import asyncio
import re
import subprocess
import sys
from pathlib import Path

from google.cloud.sql.connector import create_async_connector


async def seed(instance: str, database: str, runtime_user: str, password: str) -> None:
    for value in (database, runtime_user):
        if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,63}", value):
            raise ValueError("Invalid database or runtime role name.")
    seed_file = Path(__file__).with_name("seed.py")
    statements = subprocess.check_output([sys.executable, str(seed_file), "sql"], encoding="utf-8")
    async with await create_async_connector(refresh_strategy="LAZY", timeout=15) as connector:
        connection = await connector.connect_async(
            instance, "asyncpg", user="postgres", db=database, password=password,
        )
        try:
            await connection.execute(statements)
            async with connection.transaction():
                await connection.execute(f'GRANT CONNECT ON DATABASE "{database}" TO "{runtime_user}"')
                await connection.execute(f'GRANT USAGE ON SCHEMA public TO "{runtime_user}"')
                await connection.execute(f'GRANT SELECT ON customers, orders TO "{runtime_user}"')
            customers = await connection.fetchval("SELECT count(*) FROM customers")
            orders = await connection.fetchval("SELECT count(*) FROM orders")
            print(f"Seeded {customers} customers and {orders} orders. Runtime role granted read access.")
        finally:
            await connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance")
    parser.add_argument("database")
    parser.add_argument("runtime_user")
    parser.add_argument("--password-file", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(seed(args.instance, args.database, args.runtime_user, args.password_file.read_text().strip()))
