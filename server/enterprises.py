"""The companies the desk serves (data/enterprises.json). Each customer belongs to one; older records without one
are Swiggy's, the food-delivery brand the demo started with."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
ENTERPRISES = json.loads((DATA / "enterprises.json").read_text(encoding="utf-8"))
DEFAULT = "swiggy"
INSURANCE = "Health insurance"


def enterprise_id(record):
    return (record or {}).get("enterprise") or DEFAULT


def enterprise(key):
    return next((row for row in ENTERPRISES if row["id"] == key), None) or enterprise(DEFAULT)


def is_insurance(key):
    return enterprise(key)["industry"] == INSURANCE


def record_noun(key):
    """"order" or "claim", for sentences the rep and managers read."""
    return enterprise(key)["labels"]["record"].lower()
