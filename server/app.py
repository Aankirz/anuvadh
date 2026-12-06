import asyncio
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .evidence import GoogleEvidence, SampleEvidence
from .guidance import advise, record_case_action
from .insights import insights
from .intents import LANGUAGES
from .lookup import keyword_search, lookup
from .sessions import (
    FirestoreSessions, MemorySessions, append_turn, authorize, complete_lookup, join_session, new_session, now,
    release_customer,
    signal_voice, voice_view,
)
from .speech import STREAM_SECONDS, stream_captions, stream_gemini_captions, tidy_caption
from .wrapup import OUTCOMES, draft, finalize, live_checklist

logger = logging.getLogger(__name__)
CLOUD = os.getenv("ANUVADH_MODE", "local") == "cloud"
MAX_TYPED_TURN_CHARS = 1200
MAX_SPEECH_TURN_CHARS = 4500
MAX_SDP_CHARS = 20000
INSIGHT_CALLS = 200
# The browser waits 23 seconds for a turn to be saved (web/app/api.js), so the lookup must finish sooner.
LOOKUP_SECONDS = 18
CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CODE_LENGTH = 8
CODE = re.compile(f"[{CODE_ALPHABET}]{{{CODE_LENGTH}}}")
TURN_FIELDS = ("id", "speaker", "language", "text", "at")
TokenHeader = Annotated[str | None, Header(alias="Authorization")]


def env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Set {name} in cloud mode.")
    return value


def local_services(state):
    state.mode = "local"
    state.sessions = MemorySessions()
    state.evidence = SampleEvidence()
    state.lookup = partial(lookup, state.evidence, keyword_search)
    state.captions = None
    state.tidy = None
    state.support_key = None


def cloud_services(state):
    from .gemini import gemini_fallback

    project = env("GOOGLE_CLOUD_PROJECT")
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
    state.mode = "cloud"
    state.sessions = FirestoreSessions(project)
    state.evidence = GoogleEvidence(
        instance=env("CLOUD_SQL_INSTANCE"), user=env("CLOUD_SQL_USER"), database=env("CLOUD_SQL_DATABASE"),
        serving_config=env("SEARCH_SERVING_CONFIG"), search_location=os.getenv("SEARCH_LOCATION", "global"),
    )
    fallback = partial(gemini_fallback, model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    state.lookup = partial(lookup, state.evidence, fallback)
    # Speech models measured on noisy Indian English, Hindi, Kannada and Telugu test calls:
    # - "long" (global) garbled most phrases ("hay my on D tube bi 4 thousand...").
    # - "chirp_3" (us) got them right, but its first preview came about 6 s into a sentence.
    # - Gemini transcribe-live (default) is as accurate, writes QB-2048 itself and previews word by word from about 1 s.
    speech_model = os.getenv("SPEECH_MODEL", "gemini-3.5-transcribe-live")
    state.captions = (
        partial(stream_gemini_captions, model=speech_model) if speech_model.startswith("gemini")
        else partial(stream_captions, project=project, location=os.getenv("SPEECH_LOCATION", "us"), model=speech_model)
    )
    state.tidy = partial(tidy_caption, model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    state.support_key = env("SUPPORT_DEMO_KEY")


@asynccontextmanager
async def lifespan(app):
    (cloud_services if CLOUD else local_services)(app.state)
    try:
        yield
    finally:
        await app.state.evidence.close()


app = FastAPI(lifespan=lifespan, docs_url=None if CLOUD else "/docs", redoc_url=None)


@app.exception_handler(RequestValidationError)
async def readable_validation_error(request, error):
    """One plain sentence the screens can show, without echoing what was sent back."""
    first = error.errors()[0] if error.errors() else {}
    field = str(first.get("loc", ["", "request"])[-1]).replace("_", " ")
    return JSONResponse(status_code=422, content={"detail": f"Check the {field}: {first.get('msg', 'it is not valid')}."})


class CreateCall(BaseModel):
    customer_id: str = Field(max_length=20)
    support_key: str = Field(default="", max_length=200)


class JoinCall(BaseModel):
    code: str = Field(max_length=16)


class Turn(BaseModel):
    id: UUID
    language: str
    text: str = Field(min_length=1, max_length=MAX_TYPED_TURN_CHARS)


class SpeechTurn(Turn):
    text: str = Field(min_length=1, max_length=MAX_SPEECH_TURN_CHARS)


class VoiceSignal(BaseModel):
    kind: Literal["offer", "answer", "hangup"]
    sdp: str | None = Field(default=None, max_length=MAX_SDP_CHARS)


class WrapUp(BaseModel):
    outcome: str = Field(max_length=32)
    notes: str = Field(default="", max_length=1000)


class CaseAction(BaseModel):
    kind: Literal["refund", "escalate"]
    order_id: str = Field(max_length=20)
    turn_id: UUID
    delivery_verified: bool = False
    payment_verified: bool = False


def validate_code(code):
    code = code.strip().upper()
    if not CODE.fullmatch(code):
        raise HTTPException(404, "Enter the eight-character call code.")
    return code


def bearer(authorization):
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not 20 <= len(token) <= 80:
        raise HTTPException(401, "Join a call first.")
    return token


def closed_view(session):
    """Once the rep saves the wrap-up, both sides learn the call is over and which ticket follows (no internal notes)."""
    if not (record := session.get("wrapup")):
        return None
    ticket = record.get("ticket")
    return {"ticket": ticket and {key: ticket[key] for key in ("id", "team", "sla_hours")}}


def snapshot(session, role):
    view = {
        "version": session.get("version", 0),
        "expires_at": session["expires_at"],
        "customer_language": session["customer_language"],
        "customer_joined": "customer" in session["tokens"],
        "turns": [{key: turn[key] for key in TURN_FIELDS} for turn in session["turns"]],
        "voice": voice_view(session, role),
        "closed": closed_view(session),
    }
    if role != "rep":
        return view
    case_actions = session.get("case_actions", [])
    return {
        **view,
        "lookup": advise(session["lookup"], case_actions),
        "case_actions": case_actions,
        "assist_pending": bool(session.get("pending_lookup")),
        "checklist": live_checklist(session) if session["turns"] else [],
    }


@app.get("/api/config")
async def config():
    return {
        "mode": app.state.mode,
        "languages": LANGUAGES,
        "max_turn_chars": MAX_TYPED_TURN_CHARS,
        "code_length": CODE_LENGTH,
    }


@app.post("/api/calls", status_code=201)
async def create_call(body: CreateCall):
    expected = app.state.support_key
    if expected is not None and not secrets.compare_digest(body.support_key.encode(), expected.encode()):
        raise HTTPException(403, "Enter the support access key." if not body.support_key else "The support access key is incorrect.")
    customer = await app.state.evidence.customer(body.customer_id)
    if customer is None:
        raise HTTPException(404, "Select a demo customer.")
    token = secrets.token_urlsafe(32)
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if await app.state.sessions.create(code, new_session(customer["id"], customer["language"], token)):
            return {"code": code, "token": token, "language": "en-IN", "customer": customer}


@app.post("/api/join")
async def join_call(body: JoinCall):
    code = validate_code(body.code)
    token = secrets.token_urlsafe(32)
    language = await app.state.sessions.change(code, lambda call: join_session(call, token))
    return {"code": code, "token": token, "language": language}


@app.get("/api/calls/{code}")
async def get_call(code: str, authorization: TokenHeader = None):
    state = await app.state.sessions.get(validate_code(code))
    return snapshot(state, authorize(state, bearer(authorization)))


async def save_turn(code, token, body):
    """Record the turn. Returns its id and what run_lookup needs (None for a repeated turn)."""
    if body.language not in LANGUAGES or not body.text.strip():
        raise HTTPException(422, "Choose a supported language and enter a turn.")
    turn = {
        "id": str(body.id),
        "language": body.language, "text": body.text.strip(), "at": now().isoformat(),
    }
    request = await app.state.sessions.change(code, lambda session: append_turn(session, token, turn))
    return turn["id"], request


async def run_lookup(code, turn_id, request):
    if request is None:
        return
    customer_id, turns = request
    try:
        async with asyncio.timeout(LOOKUP_SECONDS):
            result = await app.state.lookup(customer_id, turns)
    except Exception:
        logger.exception("Evidence lookup failed")
        result = {"status": "error"}
    await app.state.sessions.change(code, lambda session: complete_lookup(session, turn_id, result))


@app.post("/api/calls/{code}/turns")
async def add_turn(code: str, body: Turn, authorization: TokenHeader = None):
    code = validate_code(code)
    turn_id, request = await save_turn(code, bearer(authorization), body)
    await run_lookup(code, turn_id, request)
    return {"id": turn_id}


@app.post("/api/calls/{code}/leave")
async def release_customer_seat(code: str, authorization: TokenHeader = None):
    """The customer leaves, or the rep frees the seat so the customer can rejoin on another device."""
    token = bearer(authorization)
    return await app.state.sessions.change(validate_code(code), lambda session: release_customer(session, token))


@app.post("/api/calls/{code}/actions")
async def add_case_action(code: str, body: CaseAction, authorization: TokenHeader = None):
    code = validate_code(code)
    token = bearer(authorization)
    created_at = now().isoformat()

    def apply(session):
        if authorize(session, token) != "rep":
            raise HTTPException(403, "Only support can record a demo action.")
        return record_case_action(session, code, body, created_at)

    return await app.state.sessions.change(code, apply)


def require_rep(session, token):
    if authorize(session, token) != "rep":
        raise HTTPException(403, "Only support can wrap up a call.")


@app.get("/api/calls/{code}/wrapup")
async def wrapup_draft(code: str, outcome: str | None = None, authorization: TokenHeader = None):
    """The proposed record for this call (for the chosen outcome, if any). Saved records are returned as saved."""
    code = validate_code(code)
    session = await app.state.sessions.get(code)
    require_rep(session, bearer(authorization))
    if session.get("wrapup"):
        return {**session["wrapup"], "saved": True, "outcomes": OUTCOMES}
    customer = await app.state.evidence.customer(session["customer_id"])
    return {**draft(session, code, customer, now().isoformat(), outcome), "saved": False, "outcomes": OUTCOMES}


@app.post("/api/calls/{code}/wrapup")
async def save_wrapup(code: str, body: WrapUp, authorization: TokenHeader = None):
    code = validate_code(code)
    token = bearer(authorization)
    session = await app.state.sessions.get(code)
    require_rep(session, token)
    customer = await app.state.evidence.customer(session["customer_id"])
    ended_at = now().isoformat()

    def apply(session):
        require_rep(session, token)
        if session.get("pending_lookup") and not session.get("wrapup"):
            raise HTTPException(409, "Agent assist is still checking the last turn. Save again in a moment.")
        return finalize(session, code, customer, ended_at, body.outcome, body.notes)

    record = await app.state.sessions.change(code, apply)
    await app.state.sessions.save_history(record)
    return {**record, "saved": True, "outcomes": OUTCOMES}


SupportKeyHeader = Annotated[str | None, Header(alias="X-Support-Key")]


def require_support_key(support_key, message):
    expected = app.state.support_key
    if expected is not None and not secrets.compare_digest((support_key or "").encode(), expected.encode()):
        raise HTTPException(403, "The support access key is incorrect." if support_key else message)


@app.get("/api/customers")
async def list_customers(support_key: SupportKeyHeader = None):
    """Customer names are personal data, so only reps with the support key may list them."""
    require_support_key(support_key, "Enter the support access key.")
    return await app.state.evidence.customers()


@app.get("/api/insights")
async def call_insights(support_key: SupportKeyHeader = None):
    require_support_key(support_key, "Enter the support access key to see insights.")
    return insights(await app.state.sessions.recent_history(INSIGHT_CALLS))


@app.post("/api/calls/{code}/voice")
async def voice_signal(code: str, body: VoiceSignal, authorization: TokenHeader = None):
    code = validate_code(code)
    token = bearer(authorization)
    if body.kind != "hangup" and not body.sdp:
        raise HTTPException(422, "The call setup is missing its connection details.")
    return await app.state.sessions.change(code, lambda session: signal_voice(session, token, body.kind, body.sdp))


async def live_captions(socket, code):
    """Caption one side of the voice call: every finished phrase becomes a turn and starts a lookup."""
    if app.state.captions is None:
        raise HTTPException(503, "Live captions need Google Cloud mode.")
    start = await asyncio.wait_for(socket.receive_json(), timeout=5)
    token = bearer("Bearer " + str(start.get("token", "")))
    session = await app.state.sessions.get(code)
    authorize(session, token)
    language = start.get("language")
    rate = start.get("rate")
    if language not in LANGUAGES or not isinstance(rate, int) or not 8000 <= rate <= 48000:
        raise HTTPException(422, "Choose a supported language and microphone sample rate.")
    lookups = set()
    latest = await app.state.evidence.order(session["customer_id"])
    latest_id = latest["id"] if latest else None

    async def on_phrase(text):
        if app.state.tidy:
            text = await app.state.tidy(text, language, latest_id)
        turn = SpeechTurn(id=uuid4(), language=language, text=text[:MAX_SPEECH_TURN_CHARS])
        turn_id, request = await save_turn(code, token, turn)
        task = asyncio.create_task(run_lookup(code, turn_id, request))
        lookups.add(task)
        task.add_done_callback(lookups.discard)
        await socket.send_json({"type": "saved", "id": turn_id})

    await socket.send_json({"type": "ready", "stream_seconds": STREAM_SECONDS})
    try:
        async with asyncio.timeout(STREAM_SECONDS + 30):
            captions = app.state.captions
            if app.state.tidy and latest_id:  # cloud mode: hint the speech model with this customer's order number
                captions = partial(captions, hints=(latest_id,))
            await captions(socket, language, rate, on_phrase)
        await socket.send_json({"type": "rollover"})
    finally:
        await asyncio.gather(*lookups, return_exceptions=True)


@app.websocket("/api/calls/{code}/audio")
async def audio(socket: WebSocket, code: str):
    await socket.accept()
    try:
        await live_captions(socket, validate_code(code))
    except WebSocketDisconnect:
        return
    except Exception as error:
        logger.warning("Live captions failed (%s)", type(error).__name__)
        try:
            await socket.send_json({
                "type": "error",
                # An HTTP error (call ended, turn limit) will not fix itself, so the browser stops retrying.
                "final": isinstance(error, HTTPException),
                "message": error.detail if isinstance(error, HTTPException)
                else "Live captions stopped. They will reconnect automatically.",
            })
        except (RuntimeError, WebSocketDisconnect):
            return
    try:
        await socket.close()
    except (RuntimeError, WebSocketDisconnect):
        pass


static = Path(os.getenv("WEB_DIR", Path(__file__).resolve().parents[1] / "web" / "out"))


@app.get("/")
async def home():
    return RedirectResponse("/support/")


if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="web")
else:
    @app.get("/support/")
    async def web_missing():
        raise HTTPException(503, "Build the web app with npm run build in the web folder.")
