"""FastAPI app: `POST /chat` (SSE trace + final reply), `/auth/*` (login, logout, me),
`POST /tickets`, `GET /tickets` (admin), and the admin-only PDF knowledge base under
`/admin/docs` (DP-18).

Real Postgres/OpenAI wiring lives in `lifespan`, set on `app.state`. Route
handlers never touch `app.state` directly — they go through `Depends(get_stores)`
/ `Depends(get_chat_fn)` / `Depends(get_embed_fn)`, so `tests/test_api.py` can
override those with fakes and never trigger the real lifespan (no DB, no
OpenAI, per AGENTS.md's hermetic-suite rule) while still exercising the real
route/SSE wiring through `TestClient`.

The account on `/chat` comes from the customer's login (DP-17): the session cookie
names a user and the user names an account. It is never read from the request, which
is what matters for the prompt-injection defense: `deskpilot.agent`'s
`get_account`/`create_ticket` tools only ever see `AgentDeps.session_account_id`,
never anything from the model's tool-call arguments.
"""

import json
import logging
import os
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from deskpilot.accounts_store import AccountStore, InMemoryAccountStore
from deskpilot.agent import AgentDeps, AgentResult, ChatFn, run_turn_events
from deskpilot.auth import (
    ADMIN,
    COOKIE_NAMES,
    CUSTOMER,
    SESSION_LIFETIME,
    AuthService,
    TooManyAttempts,
)
from deskpilot.auth_store import User
from deskpilot.config import database_url
from deskpilot.conversations_store import ConversationStore
from deskpilot.embeddings import embed_texts
from deskpilot.knowledge_base import (
    KbDocument,
    KbStore,
    clean_filename,
    process_document,
    title_from_filename,
)
from deskpilot.llm import chat_completion
from deskpilot.pg_auth_store import PgAuthStore
from deskpilot.pg_conversation_store import PgConversationStore
from deskpilot.pg_kb_store import PgKbStore
from deskpilot.pg_ticket_store import PgTicketStore
from deskpilot.pgvector_store import PgVectorStore
from deskpilot.retrieval import EmbedFn, VectorStore
from deskpilot.seed.accounts import ACCOUNTS, SUBSCRIPTIONS
from deskpilot.tickets_store import Ticket, TicketStore


@asynccontextmanager
async def lifespan(app: FastAPI):  # pragma: no cover - real DB, exercised by running the app
    vector_store = PgVectorStore(database_url())
    vector_store.ensure_schema()  # adds doc_chunks.page to a table made before DP-18
    app.state.vector_store = vector_store
    kb_store = PgKbStore(database_url())
    kb_store.ensure_schema()
    # An upload that was still being read when the server stopped will never finish.
    kb_store.fail_unfinished("The server restarted before this file was added. Upload it again.")
    app.state.kb_store = kb_store
    app.state.account_store = InMemoryAccountStore(ACCOUNTS, SUBSCRIPTIONS)
    ticket_store = PgTicketStore(database_url())
    ticket_store.ensure_schema()
    app.state.ticket_store = ticket_store
    conversation_store = PgConversationStore(database_url())
    conversation_store.ensure_schema()
    app.state.conversation_store = conversation_store
    auth_store = PgAuthStore(database_url())
    auth_store.ensure_schema()
    app.state.auth_service = AuthService(auth_store)
    yield


logger = logging.getLogger(__name__)

app = FastAPI(title="DeskPilot", lifespan=lifespan)


def cors_allow_origins() -> list[str]:
    # The Next.js dev server (frontend/) runs on a different origin than the
    # API, same as the deployed frontend (S3+CloudFront) does. Logins use a cookie,
    # so CORS must name each origin (a wildcard cannot be combined with credentials).
    # 3001 covers `next dev` falling back when 3000 is already taken on the dev
    # machine. FRONTEND_ORIGIN is set by infra/ (DP-8) to the deployed frontend's
    # domain; unset locally, where only the dev-server origins apply.
    origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]
    if frontend_origin := os.environ.get("FRONTEND_ORIGIN"):
        origins.append(frontend_origin)
    return origins


app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_allow_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@dataclass(frozen=True)
class Stores:
    vector_store: VectorStore
    account_store: AccountStore
    ticket_store: TicketStore
    conversation_store: ConversationStore
    kb_store: KbStore


def get_stores(request: Request) -> Stores:  # pragma: no cover - always overridden in tests
    return Stores(
        vector_store=request.app.state.vector_store,
        account_store=request.app.state.account_store,
        ticket_store=request.app.state.ticket_store,
        conversation_store=request.app.state.conversation_store,
        kb_store=request.app.state.kb_store,
    )


def get_auth_service(request: Request) -> AuthService:  # pragma: no cover - overridden in tests
    return request.app.state.auth_service


def get_chat_fn() -> ChatFn:  # pragma: no cover - always overridden in tests
    return chat_completion


def get_embed_fn() -> EmbedFn:  # pragma: no cover - always overridden in tests
    return embed_texts


# Enough for a follow-up question without the prompt growing with the chat.
MAX_HISTORY_MESSAGES = 10


class HistoryMessage(BaseModel):
    # No "system" or "tool": history comes from the browser, so it must not be
    # able to pose as instructions or as a tool result.
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    query: str
    history: list[HistoryMessage] = []
    # One per chat (DP-17): the browser sends it back so later turns join the same
    # conversation; without one the server starts a new conversation.
    conversation_id: uuid.UUID | None = None


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TicketRequest(BaseModel):
    subject: str
    summary: str
    priority: str


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and origin not in cors_allow_origins():
        raise HTTPException(status_code=403, detail="origin not allowed")


def require_our_frontend_origin(request: Request) -> None:
    """For routes that change something but take no JSON (a PDF upload, a delete)."""
    _check_origin(request)


def require_json_from_our_frontend(request: Request) -> None:
    """For routes that change something: JSON bodies only, and a browser's Origin, if
    it sent one, must be one of ours. The cookie is SameSite=Lax as well, so a page on
    another site cannot make a signed-in browser post here."""
    _check_origin(request)
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(status_code=415, detail="send JSON")


def _signed_in(kind: str):
    def dependency(request: Request, auth: AuthService = Depends(get_auth_service)) -> User:
        user = auth.authenticate(request.cookies.get(COOKIE_NAMES[kind]), kind)
        if user is None:
            raise HTTPException(status_code=401, detail="sign in first")
        return user

    return dependency


current_customer = _signed_in(CUSTOMER)
current_admin = _signed_in(ADMIN)


def _set_session_cookie(request: Request, response: Response, kind: str, token: str) -> None:
    secure = os.environ.get("COOKIE_SECURE") == "1" or request.url.scheme == "https"
    response.set_cookie(
        COOKIE_NAMES[kind],
        token,
        max_age=int(SESSION_LIFETIME[kind].total_seconds()),
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def _login(kind: str):
    def route(
        login_request: LoginRequest,
        request: Request,
        response: Response,
        auth: AuthService = Depends(get_auth_service),
        _: None = Depends(require_json_from_our_frontend),
    ) -> dict:
        try:
            token = auth.login(login_request.email, login_request.password, kind)
        except TooManyAttempts:
            raise HTTPException(status_code=429, detail="too many attempts, try again later")
        if token is None:
            raise HTTPException(status_code=401, detail="incorrect email or password")
        _set_session_cookie(request, response, kind, token)
        user = auth.authenticate(token, kind)
        return {"email": user.email, "role": user.role}

    return route


def _logout(kind: str):
    def route(
        request: Request,
        response: Response,
        auth: AuthService = Depends(get_auth_service),
        _: None = Depends(require_json_from_our_frontend_if_body),
    ) -> dict:
        auth.logout(request.cookies.get(COOKIE_NAMES[kind]))
        response.delete_cookie(COOKIE_NAMES[kind], path="/")
        return {"ok": True}

    return route


def require_json_from_our_frontend_if_body(request: Request) -> None:
    """Logout posts no body, so only the Origin check applies."""
    _check_origin(request)


app.post("/auth/login")(_login(CUSTOMER))
app.post("/auth/admin/login")(_login(ADMIN))
app.post("/auth/logout")(_logout(CUSTOMER))
app.post("/auth/admin/logout")(_logout(ADMIN))


@app.get("/auth/me")
def me(user: User = Depends(current_customer), stores: Stores = Depends(get_stores)) -> dict:
    return {
        "email": user.email,
        "role": user.role,
        "account": stores.account_store.get_account(user.account_id),
    }


@app.get("/auth/admin/me")
def admin_me(user: User = Depends(current_admin)) -> dict:
    return {"email": user.email, "role": user.role}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _stream_chat(
    query: str,
    chat_fn: ChatFn,
    deps: AgentDeps,
    history: list[dict],
    conversation_store: ConversationStore,
    conversation_id: str,
) -> Iterator[str]:
    trace: list[dict] = []
    for event in run_turn_events(query, chat_fn, deps, history=history):
        if event.kind == "final":
            result: AgentResult = event.data
            final = {
                "reply": result.answer,
                "tool_calls": result.tool_calls,
                "cited_doc_ids": result.cited_doc_ids,
                "ticket_id": result.ticket_id,
                "sources": result.sources,
            }
            # Saved before the final event goes out, so a customer who closes the page
            # right after the answer is still recorded. A failed save must never cost
            # the customer their answer.
            try:
                conversation_store.save_turn(
                    conversation_id,
                    deps.session_account_id,
                    query,
                    result.answer,
                    [*trace, {"kind": "final", **final}],
                    result.ticket_id,
                )
            except Exception:
                logger.exception("could not save conversation %s", conversation_id)
            yield _sse("final", {**final, "conversation_id": conversation_id})
        else:
            trace.append({"kind": event.kind, **event.data})
            yield _sse(event.kind, event.data)


def _ticket_dict(ticket: Ticket) -> dict:
    return {
        "id": ticket.id,
        "account_id": ticket.account_id,
        "subject": ticket.subject,
        "summary": ticket.summary,
        "priority": ticket.priority,
        "status": ticket.status,
    }


@app.post("/chat")
def chat(
    chat_request: ChatRequest,
    user: User = Depends(current_customer),
    _: None = Depends(require_json_from_our_frontend),
    stores: Stores = Depends(get_stores),
    chat_fn: ChatFn = Depends(get_chat_fn),
    embed_fn: EmbedFn = Depends(get_embed_fn),
) -> StreamingResponse:
    deps = AgentDeps(
        vector_store=stores.vector_store,
        embed_fn=embed_fn,
        account_store=stores.account_store,
        ticket_store=stores.ticket_store,
        session_account_id=user.account_id,
    )
    history = [m.model_dump() for m in chat_request.history[-MAX_HISTORY_MESSAGES:]]
    conversation_id = str(chat_request.conversation_id or uuid.uuid4())
    try:
        existing = stores.conversation_store.get_conversation(conversation_id)
    except Exception:
        # No history to protect if the store is down; the save below fails the same way.
        logger.exception("could not look up conversation %s", conversation_id)
        existing = None
    if existing is not None and existing.account_id != user.account_id:
        raise HTTPException(status_code=403, detail="not your conversation")
    return StreamingResponse(
        _stream_chat(
            chat_request.query, chat_fn, deps, history, stores.conversation_store, conversation_id
        ),
        media_type="text/event-stream",
    )


@app.post("/tickets")
def create_ticket_endpoint(
    ticket_request: TicketRequest,
    user: User = Depends(current_customer),
    _: None = Depends(require_json_from_our_frontend),
    stores: Stores = Depends(get_stores),
) -> dict:
    ticket = stores.ticket_store.create_ticket(
        account_id=user.account_id,
        subject=ticket_request.subject,
        summary=ticket_request.summary,
        priority=ticket_request.priority,
    )
    return _ticket_dict(ticket)


# ---------- admin side (DP-17): what customers asked and how each answer was made ----------


def _account_name(stores: Stores, account_id: str) -> str:
    account = stores.account_store.get_account(account_id)
    return account["name"] if account else account_id


@app.get("/admin/conversations")
def admin_conversations(
    account_id: str | None = None,
    _: User = Depends(current_admin),
    stores: Stores = Depends(get_stores),
) -> list[dict]:
    return [
        {
            "id": c.id,
            "account_id": c.account_id,
            "account_name": _account_name(stores, c.account_id),
            "started_at": c.started_at.isoformat(),
            "first_question": c.first_question,
            "turn_count": c.turn_count,
            "ticket_ids": c.ticket_ids,
        }
        for c in stores.conversation_store.list_conversations(account_id)
    ]


@app.get("/admin/conversations/{conversation_id}")
def admin_conversation(
    conversation_id: uuid.UUID,
    _: User = Depends(current_admin),
    stores: Stores = Depends(get_stores),
) -> dict:
    conversation = stores.conversation_store.get_conversation(str(conversation_id))
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    return {
        "id": conversation.id,
        "account_id": conversation.account_id,
        "account_name": _account_name(stores, conversation.account_id),
        "started_at": conversation.started_at.isoformat(),
        "turns": [
            {
                "seq": t.seq,
                "user_query": t.user_query,
                "reply": t.reply,
                "events": t.events,
                "ticket_id": t.ticket_id,
                "created_at": t.created_at.isoformat(),
            }
            for t in conversation.turns
        ],
    }


@app.get("/admin/tickets")
def admin_tickets(
    account_id: str | None = None,
    _: User = Depends(current_admin),
    stores: Stores = Depends(get_stores),
) -> list[dict]:
    from_chat = stores.conversation_store.ticket_turns()
    rows = []
    for ticket in stores.ticket_store.list_tickets(account_id=account_id):
        conversation_id, turn = from_chat.get(ticket.id, (None, None))
        rows.append(
            {
                **_ticket_dict(ticket),
                "account_name": _account_name(stores, ticket.account_id),
                "conversation_id": conversation_id,
                "turn": turn,
            }
        )
    return rows


# ---------- knowledge base (DP-18): PDFs the admin uploads for the agent to search ----------

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _doc_dict(doc: KbDocument) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "filename": doc.filename,
        "status": doc.status,
        "failure_reason": doc.failure_reason,
        "page_count": doc.page_count,
        "chunk_count": doc.chunk_count,
        "size_bytes": doc.size_bytes,
        "uploaded_at": doc.uploaded_at.isoformat(),
    }


@app.get("/admin/docs")
def admin_docs(
    _: User = Depends(current_admin), stores: Stores = Depends(get_stores)
) -> list[dict]:
    return [_doc_dict(doc) for doc in stores.kb_store.list_documents()]


async def _read_pdf_body(request: Request) -> bytes:
    """The raw request body, refused as soon as it is known to be over the limit rather than
    after it has all been read into memory."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="that file is over 10 MB")
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="that file is over 10 MB")
    return bytes(body)


@app.post("/admin/docs", status_code=202)
async def admin_upload_doc(
    request: Request,
    background_tasks: BackgroundTasks,
    filename: str = Query(max_length=1000),
    _: User = Depends(current_admin),
    __: None = Depends(require_our_frontend_origin),
    stores: Stores = Depends(get_stores),
    embed_fn: EmbedFn = Depends(get_embed_fn),
) -> dict:
    """The body is the PDF itself (no multipart): `Content-Type: application/pdf`, the
    name in `?filename=`. The reply comes back at once with the document "processing"; a
    background task reads, chunks and embeds it, and the list shows it as ready or failed."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/pdf":
        raise HTTPException(status_code=415, detail="send the PDF as application/pdf")
    data = await _read_pdf_body(request)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="that file is not a PDF")
    name = clean_filename(filename)
    doc = await run_in_threadpool(stores.kb_store.create, title_from_filename(name), name, data)
    background_tasks.add_task(
        process_document, doc.id, stores.kb_store, stores.vector_store, embed_fn
    )
    return _doc_dict(doc)


@app.get("/admin/docs/{doc_id}/file")
def admin_doc_file(
    doc_id: uuid.UUID, _: User = Depends(current_admin), stores: Stores = Depends(get_stores)
) -> Response:
    doc = stores.kb_store.get(str(doc_id))
    content = stores.kb_store.get_file(str(doc_id))
    if doc is None or content is None:
        raise HTTPException(status_code=404, detail="document not found")
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(doc.filename)}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.delete("/admin/docs/{doc_id}")
def admin_delete_doc(
    doc_id: uuid.UUID,
    _: User = Depends(current_admin),
    __: None = Depends(require_our_frontend_origin),
    stores: Stores = Depends(get_stores),
) -> dict:
    # The document row goes first: a file still being processed checks for its row when it
    # finishes, and removes its own chunks if the row is gone (`process_document`).
    if not stores.kb_store.delete(str(doc_id)):
        raise HTTPException(status_code=404, detail="document not found")
    stores.vector_store.delete_doc(str(doc_id))
    return {"ok": True}
