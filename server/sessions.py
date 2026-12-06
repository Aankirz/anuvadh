import asyncio
import copy
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .enterprises import DEFAULT
from .intents import Intent, corrects_order

SESSION_SECONDS = 30 * 60
MAX_TURNS = 200
# A call is one Firestore document (1 MiB cap). Indic text is 3 bytes a character, so 150,000 characters
# stays under about 450 KB and leaves room for the lookup. A real 200-turn call is nearer 50,000.
MAX_CALL_CHARS = 150_000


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
    raise HTTPException(403, "This device is no longer on the call. Join again with the call code.")


def new_session(customer_id, language, token, enterprise=DEFAULT):
    return {
        "customer_id": customer_id,
        "enterprise": enterprise,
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
        raise HTTPException(409, "Someone has already joined this call. Leave it on the other device, or ask support to let you rejoin.")
    session["tokens"]["customer"] = token_hash(token)
    return session["customer_language"]


def release_customer(session, token):
    """Free the customer's place: the customer leaving, or support letting them rejoin from another device."""
    authorize(session, token)
    session["tokens"].pop("customer", None)
    voice = session.get("voice") or {}
    if voice.get("state") in {"ringing", "active"}:
        session["voice"] = {**voice, "state": "ended", "ended_at": now(), "ended_by": "customer"}
    return {"customer_joined": False}


def touch(session):
    """Sliding expiry: a call stays open while it is in use, so long calls can still be wrapped up."""
    session["version"] = session.get("version", 0) + 1
    if session["expires_at"] > now():
        session["expires_at"] = now() + timedelta(seconds=SESSION_SECONDS)


def languages(session):
    """Each person's current language: the last one they spoke or typed in, else where the call started."""
    return {"rep": "en-IN", "customer": session["customer_language"], **session.get("languages", {})}


def listener_language(session, speaker):
    return languages(session)["customer" if speaker == "rep" else "rep"]


def set_language(session, token, language):
    role = authorize(session, token)
    session["languages"] = {**session.get("languages", {}), role: language}
    return copy.deepcopy(session)


def attach_translation(session, turn_id, translation):
    if not session:
        return
    for turn in session["turns"]:
        if turn["id"] == turn_id:
            turn["translation"] = translation


def holds_card(lookup):
    """An unresolved food-safety report stays on the rep's screen while later turns are checked or fail."""
    return lookup.get("intent") == Intent.FOOD_SAFETY


def append_turn(session, token, turn):
    """Add the turn as said by the token's role. Returns what the lookup needs, or None for a repeated turn."""
    turn = {**turn, "speaker": authorize(session, token)}
    if session.get("wrapup"):
        raise HTTPException(409, "This call has ended.")
    if any(previous["id"] == turn["id"] for previous in session["turns"]):
        return None
    stored = sum(len(previous.get("text", "")) for previous in session["turns"])
    if len(session["turns"]) >= MAX_TURNS or stored + len(turn.get("text", "")) > MAX_CALL_CHARS:
        raise HTTPException(409, "This call reached the turn limit. Start a new call.")
    session["turns"].append(turn)
    if language := turn.get("language"):
        session["languages"] = {**session.get("languages", {}), turn["speaker"]: language}
    session["pending_lookup"] = {"turn_id": turn["id"], "speaker": turn["speaker"]}
    if turn["speaker"] == "customer" and not holds_card(session["lookup"]):
        session["lookup"] = {"status": "loading", "turn_id": turn["id"]}
    return session["customer_id"], copy.deepcopy(session["turns"]), session.get("enterprise", DEFAULT)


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
    # Every verified order stays on the call record, even after later turns move the lookup on.
    found = [item["data"]["id"] for item in result.get("evidence", []) if item["kind"] == "order"]
    said = next((turn.get("text", "") for turn in session["turns"] if turn["id"] == turn_id), "")
    if found and corrects_order(said):
        session["orders"] = []
    orders = session.setdefault("orders", [])
    for item in result.get("evidence", []):
        if item["kind"] == "order" and item["data"]["id"] not in orders:
            orders.append(item["data"]["id"])
    intent = result.get("intent")
    intents = session.setdefault("intents", [])
    if intent and intent not in intents:
        intents.append(intent)


def signal_voice(session, token, kind, sdp=None):
    """Relay the browser-to-browser call setup: the rep offers, the customer answers, either side hangs up."""
    role = authorize(session, token)
    voice = session.get("voice") or {"state": "idle", "attempt": 0}
    if kind == "offer":
        if role != "rep":
            raise HTTPException(403, "Only support can start the voice call.")
        session["voice"] = {"state": "ringing", "attempt": voice["attempt"] + 1, "offer": sdp}
    elif kind == "answer":
        if role != "customer" or voice["state"] != "ringing":
            raise HTTPException(409, "There is no incoming call to answer.")
        session["voice"] = {**voice, "state": "active", "answer": sdp, "started_at": now()}
    elif voice["state"] in {"ringing", "active"}:
        session["voice"] = {**voice, "state": "ended", "ended_at": now(), "ended_by": role}
    return {"attempt": session.get("voice", voice)["attempt"]}


def voice_view(session, role):
    voice = session.get("voice") or {"state": "idle", "attempt": 0}
    visible = {"state", "attempt", "ended_by", "offer" if role == "customer" else "answer"}
    return {key: value for key, value in voice.items() if key in visible}


MAX_HISTORY = 500


class MemorySessions:
    def __init__(self):
        self.sessions = {}
        self.history = []
        self.lock = asyncio.Lock()

    async def save_history(self, record):
        async with self.lock:
            self.history = [record] + [item for item in self.history if item["code"] != record["code"]][:MAX_HISTORY - 1]

    async def recent_history(self, limit):
        async with self.lock:
            return copy.deepcopy(self.history[:limit])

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
                touch(session)
            return result


class FirestoreSessions:
    def __init__(self, project):
        from google.cloud import firestore

        self.firestore = firestore
        self.client = firestore.AsyncClient(project=project)
        self.collection = self.client.collection("anuvadh_calls")
        self.history = self.client.collection("anuvadh_call_history")

    async def save_history(self, record):
        await self.history.document(record["code"]).set(record, timeout=5)

    async def recent_history(self, limit):
        query = self.history.order_by("saved_at", direction=self.firestore.Query.DESCENDING).limit(limit)
        return [snapshot.to_dict() async for snapshot in query.stream(timeout=10)]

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
                touch(session)
                tx.set(ref, session)
            return result

        return await transact(self.client.transaction())
