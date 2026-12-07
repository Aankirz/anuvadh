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

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .crm import PENDING, CallLog, CrmEvidence, attach, call_entry, file_case_action, file_ticket
from .enterprises import DEFAULT, ENTERPRISES, enterprise, enterprise_id
from .evidence import GoogleEvidence, SampleEvidence, VertexPolicies
from .guidance import advise, record_case_action
from .insights import insights
from .metrics import Meter, add_usage
from .intents import LANGUAGES
from .lookup import keyword_search, lookup
from .privacy import GoogleMasker, masked_record, masked_texts, regex_mask, regex_masker
from .sessions import (
    FirestoreSessions, MemorySessions, append_turn, attach_translation, authorize, complete_lookup, join_session,
    languages, listener_language, new_session, now, release_customer, set_language, signal_voice, voice_view,
)
from .speech import stream_captions, stream_gemini_captions, tidy_caption
from .translate import BUSY_RETRY_SECONDS, at_capacity, interpret, translate_turn, voice_target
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
TURN_FIELDS = ("id", "speaker", "language", "text", "at", "translation")
# Google ends a live speech session after about five minutes, so the browser reopens the stream before that.
STREAM_SECONDS = 270
MAX_CHUNK_BYTES = 15000
# Audio held for a translation session that is reconnecting; older audio is dropped rather than interpreted late.
MAX_QUEUED_CHUNKS = 50
BUSY_MESSAGE = "Live captions are at capacity right now. Retrying in 10 seconds; you can type meanwhile."
TokenHeader = Annotated[str | None, Header(alias="Authorization")]


def env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Set {name} in cloud mode.")
    return value


def use_evidence(state, evidence, fallback, classify=None):
    """Where lookups read customers, orders, claims and policies. A CRM source also receives refunds and tickets.
    `classify` picks a health insurance topic when no keyword matched (Gemini in the cloud, none locally)."""
    state.evidence = evidence
    state.crm = evidence if isinstance(evidence, CrmEvidence) else None
    state.call_log = CallLog(state.crm, crm_call_entry) if state.crm else None
    state.lookup = partial(lookup, evidence, fallback, classify=classify)


async def crm_call_entry(code):
    """The call for the CRM's call log. While it is live each turn gets the regex mask (instant, no extra
    requests); after wrap-up the CRM gets the saved record's DLP + Gemini masked words."""
    session = await app.state.sessions.get(code)
    if not session:
        return None
    customer = await app.state.evidence.customer(session["customer_id"])
    names = [(customer or {}).get("name")]
    translations = [((turn.get("translation") or {}).get("text") or "") for turn in session["turns"]]
    record = session.get("wrapup")
    if record and "masked_by" in record:
        texts = [turn["text"] for turn in record["turns"]]
        translations, _ = await masked_texts(translations, app.state.mask, names)
    else:
        texts = [regex_mask(turn["text"], names) for turn in session["turns"]]
        translations = [regex_mask(text, names) for text in translations]
    return call_entry(session, texts, translations, session.get("created_at") or now().isoformat())


def log_call(code):
    if app.state.call_log:
        app.state.call_log.push(code)


def crm_evidence(policies):
    """The CRM sandbox when CRM_URL is set, else None."""
    url = os.getenv("CRM_URL")
    return CrmEvidence(url, env("CRM_API_KEY"), policies) if url else None


def local_services(state):
    state.mode = "local"
    state.sessions = MemorySessions()
    use_evidence(state, crm_evidence(SampleEvidence()) or SampleEvidence(), keyword_search)
    state.captions = None
    state.tidy = None
    state.interpret = None
    state.translate_turn = None
    state.mask = regex_masker
    state.support_key = None


def cloud_services(state):
    from .gemini import classify_claim_topic, gemini_fallback

    project = env("GOOGLE_CLOUD_PROJECT")
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
    state.mode = "cloud"
    state.sessions = FirestoreSessions(project)
    search = {"serving_config": env("SEARCH_SERVING_CONFIG"), "search_location": os.getenv("SEARCH_LOCATION", "global")}
    evidence = crm_evidence(VertexPolicies(**search)) if os.getenv("CRM_URL") else GoogleEvidence(
        instance=env("CLOUD_SQL_INSTANCE"), user=env("CLOUD_SQL_USER"), database=env("CLOUD_SQL_DATABASE"), **search,
    )
    text_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    use_evidence(state, evidence, partial(gemini_fallback, model=text_model), partial(classify_claim_topic, model=text_model))
    # Speech models measured on noisy Indian English, Hindi, Kannada and Telugu test calls:
    # - "long" (global) garbled most phrases ("hay my on D tube bi 4 thousand...").
    # - "chirp_3" (us) got them right, but its first preview came about 6 s into a sentence.
    # - Gemini transcribe-live (default) is as accurate, writes QB-2048 itself and previews word by word from about 1 s.
    speech_model = os.getenv("SPEECH_MODEL", "gemini-3.5-transcribe-live")
    state.captions = (
        partial(stream_gemini_captions, model=speech_model) if speech_model.startswith("gemini")
        else partial(stream_captions, project=project, location=os.getenv("SPEECH_LOCATION", "us"), model=speech_model)
    )
    # Chirp 3 sometimes writes order numbers as words; Gemini transcription writes QB-2048 itself.
    state.tidy = None if speech_model.startswith("gemini") else partial(tidy_caption, model=text_model)
    voice_model = os.getenv("TRANSLATE_MODEL", "gemini-3.5-live-translate-preview")
    # Live Translate's own voice (a copy of the speaker's) by default. TRANSLATE_VOICE=Charon reads its text in one
    # male voice instead; real calls found that word by word and 1.5-2 s slower, so it is off.
    voice = os.getenv("TRANSLATE_VOICE") or None
    state.interpret = partial(interpret, model=voice_model, voice=voice) if voice_model else None
    state.translate_turn = partial(translate_turn, model=text_model)
    # Masking of the saved record, measured in bench/results/pii.md: "google" (DLP + Gemini), "dlp" or "regex".
    masker = os.getenv("PII_MASKER", "google")
    state.mask = regex_masker if masker == "regex" else GoogleMasker(
        project, os.getenv("DLP_LOCATION", "global"), text_model if masker == "google" else None)
    # Optional: with no SUPPORT_DEMO_KEY anyone can start a rep call (open demo for judges).
    state.support_key = os.getenv("SUPPORT_DEMO_KEY") or None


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
        "languages": languages(session),
        "customer_joined": "customer" in session["tokens"],
        "turns": [{key: turn[key] for key in TURN_FIELDS if key in turn} for turn in session["turns"]],
        "voice": voice_view(session, role),
        "closed": closed_view(session),
        "enterprise": session.get("enterprise", DEFAULT),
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
        "needs_key": app.state.support_key is not None,
        "languages": LANGUAGES,
        "enterprises": ENTERPRISES,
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
        session = {**new_session(customer["id"], customer["language"], token, enterprise_id(customer)),
                   "created_at": now().isoformat()}
        if await app.state.sessions.create(code, session):
            log_call(code)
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
    if request is not None:
        log_call(code)
    return turn["id"], request


async def run_lookup(code, turn_id, request):
    if request is None:
        return
    customer_id, turns, company = request
    try:
        async with asyncio.timeout(LOOKUP_SECONDS):
            result = await app.state.lookup(customer_id, turns, company)
    except Exception:
        logger.exception("Evidence lookup failed")
        result = {"status": "error"}
    await app.state.sessions.change(code, lambda session: complete_lookup(session, turn_id, result))


async def run_translation(code, turn_id, request):
    """Translate a new turn into the listener's language for their screen."""
    if request is None or app.state.translate_turn is None:
        return
    session = await app.state.sessions.get(code)
    turn = next((turn for turn in session["turns"] if turn["id"] == turn_id), None) if session else None
    if turn is None or (target := listener_language(session, turn["speaker"])) == turn["language"]:
        return
    result = await app.state.translate_turn(turn["text"], turn["language"], target, session.get("orders", []))
    await app.state.sessions.change(code, lambda current: attach_translation(current, turn_id, result))
    log_call(code)


@app.post("/api/calls/{code}/turns")
async def add_turn(code: str, body: Turn, authorization: TokenHeader = None):
    code = validate_code(code)
    turn_id, request = await save_turn(code, bearer(authorization), body)
    await asyncio.gather(run_lookup(code, turn_id, request), run_translation(code, turn_id, request))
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
    crm = app.state.crm

    def apply(session):
        if authorize(session, token) != "rep":
            raise HTTPException(403, "Only support can record a demo action.")
        known = {record["id"] for record in session.get("case_actions", [])}
        record = record_case_action(session, code, body, created_at)
        is_new = record["id"] not in known
        if crm and is_new:
            record["crm_status"] = PENDING
        return dict(record), session["customer_id"], is_new

    record, customer_id, is_new = await app.state.sessions.change(code, apply)
    if not (crm and is_new):
        return record
    # Filed after the action is saved, outside the transaction, so a slow or failed CRM cannot lose it.
    fields = await file_case_action(crm, code, customer_id, record)

    def saved(session):
        stored = next((item for item in (session or {}).get("case_actions", []) if item["id"] == record["id"]), None)
        return dict(attach(stored, fields) or {**record, **fields})

    return await app.state.sessions.change(code, saved)


def outcomes_for(key):
    """Outcome labels in the company's words: a refund on an insurance claim is a claim review."""
    return {**OUTCOMES, "refund_requested": enterprise(key)["labels"]["refund_outcome"]}


def require_rep(session, token):
    if authorize(session, token) != "rep":
        raise HTTPException(403, "Only support can wrap up a call.")


def keep_wrapup(session, record):
    if session is not None:
        session["wrapup"] = record
    return record


@app.get("/api/calls/{code}/wrapup")
async def wrapup_draft(code: str, outcome: str | None = None, authorization: TokenHeader = None):
    """The proposed record for this call (for the chosen outcome, if any). Saved records are returned as saved."""
    code = validate_code(code)
    session = await app.state.sessions.get(code)
    require_rep(session, bearer(authorization))
    outcomes = outcomes_for(session.get("enterprise"))
    if session.get("wrapup"):
        return {**session["wrapup"], "saved": True, "outcomes": outcomes}
    customer = await app.state.evidence.customer(session["customer_id"])
    return {**draft(session, code, customer, now().isoformat(), outcome), "saved": False, "outcomes": outcomes}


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
        first = not session.get("wrapup")
        finalize(session, code, customer, ended_at, body.outcome, body.notes)
        ticket = session["wrapup"].get("ticket")
        if first and ticket and app.state.crm:
            session["wrapup"]["ticket"] = {**ticket, "crm_status": PENDING}
        return session["wrapup"], first

    record, first = await app.state.sessions.change(code, apply)
    if "masked_by" not in record:
        # Only what is kept after the call is masked; the live call's own turns stay as spoken until it expires.
        record = await masked_record(record, app.state.mask)
        await app.state.sessions.change(code, partial(keep_wrapup, record=record))
    # Only the request that saved the wrap-up files its ticket (already masked), outside the transaction.
    if first and (record.get("ticket") or {}).get("crm_status") == PENDING:
        fields = await file_ticket(app.state.crm, code, session["customer_id"], record["ticket"])
        record = await app.state.sessions.change(code, lambda current: attach_ticket(current, record, fields))
    await app.state.sessions.save_history(record)
    log_call(code)
    return {**record, "saved": True, "outcomes": outcomes_for(session.get("enterprise"))}


SupportKeyHeader = Annotated[str | None, Header(alias="X-Support-Key")]


def require_support_key(support_key, message):
    expected = app.state.support_key
    if expected is not None and not secrets.compare_digest((support_key or "").encode(), expected.encode()):
        raise HTTPException(403, "The support access key is incorrect." if support_key else message)


def attach_ticket(session, record, fields):
    """The saved wrap-up with the CRM ticket result on its ticket."""
    if not session:
        return {**record, "ticket": {**record["ticket"], **fields}}
    attach(session["wrapup"]["ticket"], fields)
    return session["wrapup"]


@app.get("/api/customers")
async def list_customers(support_key: SupportKeyHeader = None):
    """Customer names are personal data, so only reps with the support key may list them."""
    require_support_key(support_key, "Enter the support access key.")
    return await app.state.evidence.customers()


class DemoOrder(BaseModel):
    customer_id: str = Field(max_length=20)
    scenario: Literal["new_order", "on_the_way", "delivered_missing", "late"]


def connected_crm():
    if app.state.crm is None:
        raise HTTPException(404, "The CRM is not connected. Set CRM_URL to use it.")
    return app.state.crm


EnterpriseQuery = Annotated[str, Query(max_length=40)]


@app.get("/api/crm")
async def crm_accounts(support_key: SupportKeyHeader = None, enterprise: EnterpriseQuery = DEFAULT):
    """One company's customers with their live orders or claims, refunds and tickets, read from the CRM.
    The CRM key never leaves the server."""
    require_support_key(support_key, "Enter the support access key to see the CRM.")
    crm = connected_crm()
    try:
        customers = [row for row in await crm.customers() if enterprise_id(row) == enterprise]
        return {"customers": await asyncio.gather(*(crm.account(customer) for customer in customers))}
    except httpx.HTTPError as error:
        logger.warning("CRM read failed (%s)", type(error).__name__)
        raise HTTPException(502, "The CRM did not answer. Try again.") from error


@app.post("/api/crm/orders", status_code=201)
async def create_demo_order(body: DemoOrder, support_key: SupportKeyHeader = None):
    """A live order in a known situation, so a demo call can start from it."""
    require_support_key(support_key, "Enter the support access key to create orders.")
    try:
        return await connected_crm().new_order(body.customer_id, body.scenario)
    except httpx.HTTPStatusError as error:
        raise HTTPException(422, "That customer is not in the CRM.") from error
    except httpx.HTTPError as error:
        logger.warning("CRM order failed (%s)", type(error).__name__)
        raise HTTPException(502, "The CRM did not answer. Try again.") from error


@app.get("/api/insights")
async def call_insights(support_key: SupportKeyHeader = None, enterprise: EnterpriseQuery = DEFAULT):
    """Saved calls of one company. Calls saved before companies existed are Swiggy's."""
    require_support_key(support_key, "Enter the support access key to see insights.")
    calls = await app.state.sessions.recent_history(INSIGHT_CALLS)
    return insights([call for call in calls if call_enterprise(call) == enterprise], outcomes_for(enterprise))


def call_enterprise(call):
    return call.get("enterprise") or enterprise_id(call.get("customer"))


@app.post("/api/calls/{code}/voice")
async def voice_signal(code: str, body: VoiceSignal, authorization: TokenHeader = None):
    code = validate_code(code)
    token = bearer(authorization)
    if body.kind != "hangup" and not body.sdp:
        raise HTTPException(422, "The call setup is missing its connection details.")
    return await app.state.sessions.change(code, lambda session: signal_voice(session, token, body.kind, body.sdp))


async def browser_audio(socket: WebSocket, rate: int):
    """Microphone chunks from the browser (16-bit mono PCM) until it says stop or the stream is due to roll over."""
    byte_limit = rate * 2 * STREAM_SECONDS
    bytes_seen = 0
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if message.get("text") == "stop":
            return
        chunk = message.get("bytes")
        if not chunk:
            continue
        bytes_seen += len(chunk)
        if len(chunk) > MAX_CHUNK_BYTES or len(chunk) % 2:
            raise HTTPException(422, "The microphone sent audio in an unexpected format.")
        if bytes_seen > byte_limit:
            return
        yield chunk


def fan_out(source, count):
    """Feed one audio stream to several listeners. Returns the task body that reads it and one iterator per listener."""
    queues = [asyncio.Queue(MAX_QUEUED_CHUNKS) for _ in range(count)]

    async def pump():
        try:
            async for chunk in source:
                for queue in queues:
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(chunk)
        finally:
            for queue in queues:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(None)

    async def drain(queue):
        while (chunk := await queue.get()) is not None:
            yield chunk

    return pump(), [drain(queue) for queue in queues]


async def all_or_nothing(coroutines):
    """Run together until all finish; if one fails, stop the others and raise its error."""
    running = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        done, _ = await asyncio.wait(running, return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            task.result()
        await asyncio.gather(*running)
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def live_audio(socket, code):
    """One side of the voice call: captions (each finished phrase becomes a turn) and, when the two people speak
    different languages, the speaker's words interpreted into the listener's language."""
    if app.state.captions is None:
        raise HTTPException(503, "Live captions need Google Cloud mode.")
    start = await asyncio.wait_for(socket.receive_json(), timeout=5)
    token = bearer("Bearer " + str(start.get("token", "")))
    language = start.get("language")
    rate = start.get("rate")
    if language not in LANGUAGES or not isinstance(rate, int) or not 8000 <= rate <= 48000:
        raise HTTPException(422, "Choose a supported language and microphone sample rate.")
    session = await app.state.sessions.change(code, lambda current: set_language(current, token, language))
    listener = listener_language(session, authorize(session, token))
    target = voice_target(language, listener) if start.get("translate") and app.state.interpret else None
    tasks = set()
    meter = Meter(rate)
    latest = await app.state.evidence.order(session["customer_id"])
    orders = tuple(dict.fromkeys([*session.get("orders", []), *([latest["id"]] if latest else [])]))

    async def on_interim(text):
        meter.interim()
        await socket.send_json({"type": "interim", "text": text})

    async def on_phrase(text):
        if app.state.tidy:
            text = await app.state.tidy(text, language, orders[-1] if orders else None)
        turn = SpeechTurn(id=uuid4(), language=language, text=text[:MAX_SPEECH_TURN_CHARS])
        turn_id, request = await save_turn(code, token, turn)
        meter.phrase()
        for job in (run_lookup(code, turn_id, request), run_translation(code, turn_id, request)):
            task = asyncio.create_task(job)
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        await socket.send_json({"type": "saved", "id": turn_id})

    async def on_status(status):
        await socket.send_json({"type": "translation", "status": status})

    await socket.send_json({"type": "ready"})
    if start.get("translate") and listener != language and target is None:
        await on_status("unavailable")
    async def heard():
        async for chunk in browser_audio(socket, rate):
            meter.audio_in(chunk)
            yield chunk

    async def play(chunk):
        meter.audio_out(chunk)
        await socket.send_bytes(chunk)

    pump, streams = fan_out(heard(), 2 if target else 1)
    jobs = [pump, app.state.captions(streams[0], language, rate, on_interim, on_phrase, hints=orders)]
    if target:
        jobs.append(app.state.interpret(streams[1], rate, target, play, on_status, orders=orders))
    try:
        async with asyncio.timeout(STREAM_SECONDS + 30):
            await all_or_nothing(jobs)
    finally:
        await asyncio.gather(*tasks, return_exceptions=True)
        await save_usage(code, meter.report(translated=target is not None))


async def save_usage(code, report):
    if not report["caption_seconds"]:
        return
    try:
        await app.state.sessions.change(code, lambda session: session and add_usage(session, report))
    except Exception as error:  # noqa: BLE001 - a missed measurement must never break the call
        logger.warning("Call usage was not saved (%s)", type(error).__name__)


@app.websocket("/api/calls/{code}/audio")
async def audio(socket: WebSocket, code: str):
    await socket.accept()
    try:
        await live_audio(socket, validate_code(code))
    except WebSocketDisconnect:
        return
    except Exception as error:
        busy = at_capacity(error)
        logger.warning("Live captions failed (%s%s)", type(error).__name__, ", at capacity" if busy else "")
        try:
            await socket.send_json({
                "type": "error",
                # An HTTP error (call ended, turn limit) will not fix itself, so the browser stops retrying.
                "final": isinstance(error, HTTPException),
                "message": error.detail if isinstance(error, HTTPException)
                else BUSY_MESSAGE if busy else "Live captions stopped. They will reconnect automatically.",
                # Retrying at once only adds load while every session is in use.
                **({"retry_ms": BUSY_RETRY_SECONDS * 1000} if busy else {}),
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
