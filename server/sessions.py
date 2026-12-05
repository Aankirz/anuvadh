import asyncio
import copy
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .intents import Intent

SESSION_SECONDS = 30 * 60
MAX_TURNS = 50


def now():
    return datetime.now(timezone.utc)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def authorize(session, token):
    if session is None or session["expires_at"] <= now():
        raise HTTPException(404, "This call has ended. Start a new call or ask for a new code.")
    hashed = token_hash(token)
    for role in ("rep", "customer"):
        if secrets.compare_digest(session["tokens"].get(role, ""), hashed):
            return role
    raise HTTPException(403, "This device does not have access to the call.")


def new_session(customer_id, language, token):
    return {
        "customer_id": customer_id,
        "customer_language": language,
        "expires_at": now() + timedelta(seconds=SESSION_SECONDS),
        "tokens": {"rep": token_hash(token)},
        "turns": [],
        "lookup": {"status": "idle"},
        "version": 0,
    }


def join_session(session, token):
    if session is None or session["expires_at"] <= now():
        raise HTTPException(404, "That code expired or could not be found.")
    if "customer" in session["tokens"]:
        raise HTTPException(409, "A customer already joined this call.")
    session["tokens"]["customer"] = token_hash(token)
    return session["customer_language"]


def holds_card(lookup):
    """An unresolved food-safety report stays on the rep's screen while later turns are checked or fail."""
    return lookup.get("intent") == Intent.FOOD_SAFETY


def append_turn(session, token, turn, allow_simulated_customer=False):
    """Add a turn and return what the lookup needs, or None for a repeated turn.

    The speaker is the token's role. In local mode the rep may play a customer turn for the demo.
    """
    role = authorize(session, token)
    simulated = role == "rep" and allow_simulated_customer and turn.get("speaker") == "customer"
    turn = {**turn, "speaker": "customer" if simulated else role}
    if any(previous["id"] == turn["id"] for previous in session["turns"]):
        return None
    if len(session["turns"]) >= MAX_TURNS:
        raise HTTPException(409, "This call reached the turn limit. Start a new call.")
    session["turns"].append(turn)
    session["pending_lookup"] = {"turn_id": turn["id"], "speaker": turn["speaker"]}
    if turn["speaker"] == "customer" and not holds_card(session["lookup"]):
        session["lookup"] = {"status": "loading", "turn_id": turn["id"]}
    return session["customer_id"], copy.deepcopy(session["turns"])


def complete_lookup(session, turn_id, result):
    if not session or session["expires_at"] <= now():
        return
    pending = session.get("pending_lookup") or {}
    if pending.get("turn_id") == turn_id:
        session.pop("pending_lookup")
        if pending["speaker"] == "rep" and result["status"] in {"no_match", "error"}:
            return
    elif session["lookup"].get("turn_id") != turn_id or session["lookup"]["status"] != "loading":
        return
    if result.get("food_report"):
        for turn in session["turns"]:
            if turn["id"] == turn_id:
                turn["food_report"] = True
        result = {key: value for key, value in result.items() if key != "food_report"}
    if holds_card(session["lookup"]) and result["status"] == "error":
        return
    session["lookup"] = {"turn_id": turn_id, **result}


class MemorySessions:
    def __init__(self):
        self.sessions = {}
        self.lock = asyncio.Lock()

    async def create(self, code, session):
        async with self.lock:
            self.sessions = {key: value for key, value in self.sessions.items() if value["expires_at"] > now()}
            if code in self.sessions:
                return False
            self.sessions[code] = session
            return True

    async def get(self, code):
        async with self.lock:
            return copy.deepcopy(self.sessions.get(code))

    async def change(self, code, apply):
        async with self.lock:
            session = self.sessions.get(code)
            result = apply(session)
            if session is not None:
                session["version"] = session.get("version", 0) + 1
            return result


class FirestoreSessions:
    def __init__(self, project):
        from google.cloud import firestore

        self.firestore = firestore
        self.client = firestore.AsyncClient(project=project)
        self.collection = self.client.collection("anuvadh_calls")

    async def create(self, code, session):
        from google.api_core.exceptions import AlreadyExists

        try:
            await self.collection.document(code).create(session, timeout=5)
            return True
        except AlreadyExists:
            return False

    async def get(self, code):
        return (await self.collection.document(code).get(timeout=5)).to_dict()

    async def change(self, code, apply):
        ref = self.collection.document(code)

        @self.firestore.async_transactional
        async def transact(tx):
            session = (await ref.get(transaction=tx, timeout=5)).to_dict()
            result = apply(session)
            if session is not None:
                session["version"] = session.get("version", 0) + 1
                tx.set(ref, session)
            return result

        return await transact(self.client.transaction())
