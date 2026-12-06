"""Live orders: each order keeps when it was placed and a status timeline, and its status is read off the clock.

Nothing runs in the background. Reading an order at a later time gives a later status, so an order moves from
placed to delivered while a demo call is going on.
"""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
PLACED, PREPARING, ON_THE_WAY = "Placed", "Preparing", "Out for delivery"
DELIVERED, MARKED_DELIVERED = "Delivered", "Marked delivered"
FILED = "Filed"
PREPARING_AFTER_MINUTES = 2
RIDE_MINUTES = 15
REFUND_REVIEW_MINUTES = 3

# Each scenario: how many minutes ago the new order was placed, then (status, minutes after placing) steps.
SCENARIOS = {
    # Placed now; reaches the door about eight minutes later.
    "new_order": (0, [(PLACED, 0), (PREPARING, 1), (ON_THE_WAY, 3), (DELIVERED, 8)]),
    # On the road now; delivered about four minutes later.
    "on_the_way": (12, [(PLACED, 0), (PREPARING, 2), (ON_THE_WAY, 10), (DELIVERED, 16)]),
    # The rider marked it delivered two minutes ago; the customer says it never came.
    "delivered_missing": (32, [(PLACED, 0), (PREPARING, 2), (ON_THE_WAY, 12), (MARKED_DELIVERED, 30)]),
    # Out for delivery for forty minutes and never arrives.
    "late": (55, [(PLACED, 0), (PREPARING, 5), (ON_THE_WAY, 15)]),
}
DEFAULT_ITEM = ("Veg thali", 249)


def now():
    return datetime.now(timezone.utc)


def steps(pairs):
    return [{"status": status, "after_minutes": minutes} for status, minutes in pairs]


def seeded_order(row):
    """A fixture order: its timeline ends at the fixture's status and time, so it reads the same as before.
    An insurance claim (it has a `claim` block) goes from filed to its decision and keeps the block."""
    placed = datetime.fromisoformat(row["placed_at"])
    if "claim" in row:
        total = int((datetime.fromisoformat(row["status_at"]) - placed).total_seconds() // 60)
        kept = {key: row[key] for key in ("id", "customer_id", "placed_at", "amount_inr", "item", "claim")}
        return kept | {"timeline": steps([(FILED, 0), (row["status"], total)])}
    total = int((datetime.fromisoformat(row["status_at"]) - placed).total_seconds() // 60)
    pairs = [(PLACED, 0), (PREPARING, min(PREPARING_AFTER_MINUTES, total))]
    if row["status"] != ON_THE_WAY:
        pairs.append((ON_THE_WAY, max(PREPARING_AFTER_MINUTES, total - RIDE_MINUTES)))
    pairs.append((row["status"], total))
    return {key: row[key] for key in ("id", "customer_id", "placed_at", "amount_inr", "item")} | {"timeline": steps(pairs)}


def scenario_order(order_id, customer_id, scenario, at, item=None, amount_inr=None):
    started, pairs = SCENARIOS[scenario]
    return {
        "id": order_id, "customer_id": customer_id,
        "placed_at": (at - timedelta(minutes=started)).astimezone(IST).isoformat(),
        "amount_inr": amount_inr or DEFAULT_ITEM[1], "item": item or DEFAULT_ITEM[0],
        "scenario": scenario, "timeline": steps(pairs),
    }


def order_view(order, at):
    """The order as it stands at `at`: the latest status reached, when it was reached, and the steps so far."""
    placed = datetime.fromisoformat(order["placed_at"])
    reached = [
        {"status": step["status"], "at": (placed + timedelta(minutes=step["after_minutes"])).isoformat()}
        for step in order["timeline"] if placed + timedelta(minutes=step["after_minutes"]) <= at
    ] or [{"status": order["timeline"][0]["status"], "at": order["placed_at"]}]
    return {
        **{key: order[key] for key in ("id", "customer_id", "placed_at", "amount_inr", "item", "claim") if key in order},
        "status": reached[-1]["status"], "status_at": reached[-1]["at"], "timeline": reached,
    }


def refund_view(refund, at):
    """Refunds wait for review, then are approved a few minutes later."""
    approved_at = datetime.fromisoformat(refund["created_at"]) + timedelta(minutes=REFUND_REVIEW_MINUTES)
    status = "approved" if approved_at <= at else "pending_review"
    return {**refund, "status": status, "status_at": approved_at.isoformat() if status == "approved" else refund["created_at"]}
