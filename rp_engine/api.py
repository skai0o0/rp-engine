import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .acc import (
    cognition_acc_hash,
    default_acc_config,
    load_acc_presets,
    normalize_acc_config,
    preview_acc_context,
)
from .contracts import (
    AccPreviewRequest,
    AccUpdateRequest,
    GenreUpdateRequest,
    RetryRequest,
    SessionCreate,
    SessionImportRequest,
    SwitchRequest,
    TurnRequest,
)
from .knowledge import get_knowledge_status, is_valid_genre
from .service import (
    Backend,
    MockBackend,
    TurnError,
    TurnService,
    public_generation,
    public_inspector,
    public_session,
)
from .store import Store, StoreError
from .world import initial_state
from .worlds import list_worlds, resolve_world_for_scenario

SAFE_JSON = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1", "[::1]") for port in (3000, 8000)
}


def error_response(code: str, status: int) -> JSONResponse:
    return JSONResponse({"detail": {"code": code}}, status_code=status, headers=SAFE_JSON)


def create_app(
    db_path: str | Path | None = None,
    *,
    mode: str | None = None,
    backend: Backend | None = None,
    deadline: float | None = None,
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]"),
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        selected = (mode if mode is not None else os.getenv("RP_MODE", "mock")).lower()
        if selected not in {"mock", "live"}:
            raise RuntimeError("RP_MODE must be mock or live")
        if backend is not None:
            adapter = backend
        elif selected == "mock":
            adapter = MockBackend()
        else:
            from .providers import build_provider

            adapter = build_provider("live")
        path = Path(
            db_path if db_path is not None else os.getenv("RP_DB_PATH", ".runtime/rp.sqlite3")
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        store = Store(path)
        store.recover()
        timeout = (
            deadline if deadline is not None else float(os.getenv("RP_GENERATION_DEADLINE", "65"))
        )
        if not 0 < timeout <= 300:
            raise RuntimeError("RP_GENERATION_DEADLINE must be between 0 and 300 seconds")
        app.state.mode = selected
        app.state.service = TurnService(store, adapter, timeout)
        try:
            yield
        finally:
            await app.state.service.close()

    app = FastAPI(title="RP Engine", version="0.5.0", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            allowed_origins = LOCAL_ORIGINS | {
                s.strip() for s in os.getenv("RP_ALLOWED_ORIGINS", "").split(",") if s.strip()
            }
            if (origin and origin not in allowed_origins) or request.headers.get(
                "sec-fetch-site"
            ) == "cross-site":
                return error_response("origin_not_allowed", 403)
            if request.method == "POST":
                content_type = (
                    request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                )
                if content_type != "application/json":
                    return error_response("json_required", 415)
                length = request.headers.get("content-length")
                if length and length.isdecimal():
                    if int(length) > 96_000:
                        return error_response("payload_too_large", 413)
                else:
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > 96_000:
                            return error_response("payload_too_large", 413)
                        chunks.append(chunk)
                    request._body = b"".join(chunks)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            for key, value in SAFE_JSON.items():
                response.headers.setdefault(key, value)
        return response

    @app.exception_handler(StoreError)
    async def store_error(_request: Request, exc: StoreError):
        return error_response(exc.code, exc.status_code)

    @app.exception_handler(TurnError)
    async def turn_error(_request: Request, exc: TurnError):
        return error_response(exc.code, 422)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _exc: RequestValidationError):
        # FastAPI's default error echoes invalid input; it may contain private text.
        return error_response("invalid_request", 422)

    router = "/api/v1"

    @app.get(router + "/health")
    async def health():
        return {"status": "ok", "mode": app.state.mode}

    @app.get(router + "/knowledge/status")
    async def read_knowledge_status():
        return get_knowledge_status()

    @app.get(router + "/acc/presets")
    async def read_acc_presets():
        return {"presets": load_acc_presets()}

    @app.get(router + "/worlds")
    async def read_worlds():
        return {"worlds": list_worlds()}

    @app.get(router + "/sessions")
    async def read_sessions():
        return {"sessions": app.state.service.store.list_sessions()}

    @app.post(router + "/sessions", status_code=201)
    async def new_session(body: SessionCreate):
        store = app.state.service.store
        try:
            state = initial_state(body.scenario, body.world_id, body.genre)
        except ValueError as exc:
            code = "unknown_genre" if "unknown_genre" in str(exc) else "unknown_world"
            return error_response(code, 422)
        return public_session(store.create_session(body.scenario, state))

    @app.post(router + "/sessions/import", status_code=201)
    async def import_session(body: SessionImportRequest):
        store = app.state.service.store
        try:
            _, resolved_world = resolve_world_for_scenario(
                body.scenario, body.world_id or body.state.get("world_id")
            )
        except ValueError:
            return error_response("unknown_world", 422)
        imported_state = {**body.state, "world_id": resolved_world, "scenario": body.scenario}
        return public_session(store.import_session(body.scenario, imported_state, body.messages))

    @app.get(router + "/sessions/{session_id}")
    async def read_session(session_id: str):
        return public_session(app.state.service.store.session(session_id))

    @app.delete(router + "/sessions/{session_id}")
    async def remove_session(session_id: str):
        app.state.service.store.delete_session(session_id)
        return {"deleted": True, "id": session_id}

    @app.get(router + "/sessions/{session_id}/export")
    async def export_session(session_id: str):
        return app.state.service.store.export_session(session_id)

    @app.get(router + "/sessions/{session_id}/inspector")
    async def read_inspector(session_id: str):
        return public_inspector(app.state.service.store.inspector(session_id))

    @app.post(router + "/sessions/{session_id}/turns", status_code=202)
    async def new_turn(session_id: str, body: TurnRequest):
        return public_generation(app.state.service.submit(session_id, body))

    @app.get(router + "/sessions/{session_id}/generations/{gen_id}")
    async def read_generation(session_id: str, gen_id: str):
        return public_generation(app.state.service.store.generation(session_id, gen_id))

    @app.get(router + "/sessions/{session_id}/generations/{gen_id}/stream")
    async def stream_generation(session_id: str, gen_id: str, request: Request):
        store = app.state.service.store
        store.generation(session_id, gen_id)  # return a proper 404 before starting the stream

        async def events():
            last = ""
            heartbeat = monotonic()
            while not await request.is_disconnected():
                current = public_generation(store.generation(session_id, gen_id))
                terminal = current["status"] != "running"
                # Safe SSE has no text or model payload. Reconnection resumes from durable status.
                encoded = json.dumps(current, ensure_ascii=False, separators=(",", ":"))
                if encoded != last:
                    event = "terminal" if terminal else "progress"
                    yield f"event: {event}\ndata: {encoded}\n\n"
                    last = encoded
                    heartbeat = monotonic()
                if terminal:
                    return
                if monotonic() - heartbeat > 12:
                    yield ": keep-alive\n\n"
                    heartbeat = monotonic()
                await asyncio.sleep(0.1)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post(router + "/sessions/{session_id}/generations/{gen_id}/retry", status_code=202)
    async def retry(session_id: str, gen_id: str, body: RetryRequest):
        return public_generation(app.state.service.submit(session_id, body, retry_of=gen_id))

    @app.post(router + "/sessions/{session_id}/branches/switch")
    async def switch(session_id: str, body: SwitchRequest):
        store = app.state.service.store
        return public_session(
            store.switch(
                session_id, body.branch_id, body.expected_branch_id, body.expected_state_version
            )
        )

    @app.post(router + "/sessions/{session_id}/genre")
    async def update_session_genre(session_id: str, body: GenreUpdateRequest):
        if not is_valid_genre(body.genre):
            return error_response("unknown_genre", 422)
        store = app.state.service.store
        return public_session(
            store.update_genre(
                session_id, body.genre, body.expected_branch_id, body.expected_state_version
            )
        )

    @app.get(router + "/sessions/{session_id}/acc")
    async def read_session_acc(session_id: str):
        data = app.state.service.store.session(session_id)
        return {
            "acc": data["state"].get("acc") or default_acc_config(),
            "acc_runtime": data["state"].get("acc_runtime") or {"counters": {}},
            "branch_id": data["branch_id"],
            "version": data["version"],
        }

    @app.post(router + "/sessions/{session_id}/acc")
    async def update_session_acc(session_id: str, body: AccUpdateRequest):
        store = app.state.service.store
        current = store.snapshot_state(
            session_id, body.expected_branch_id, body.expected_state_version
        )
        prev_ver = int((current.get("acc") or {}).get("profile_version", 0))
        try:
            normalized = normalize_acc_config(
                {
                    "enabled": body.enabled,
                    "mode": body.mode,
                    "entries": body.entries,
                    **({"limits": body.limits} if body.limits is not None else {}),
                },
                previous_version=prev_ver,
            )
        except (ValueError, TypeError):
            return error_response("invalid_acc_entry", 422)
        cog_hash = cognition_acc_hash(normalized)
        return public_session(
            store.update_acc(
                session_id,
                normalized,
                cog_hash,
                body.expected_branch_id,
                body.expected_state_version,
            )
        )

    @app.post(router + "/sessions/{session_id}/acc/preview")
    async def preview_session_acc(session_id: str, body: AccPreviewRequest):
        data = app.state.service.store.session(session_id)
        state = data["state"]
        from .worlds import world_for_state

        return preview_acc_context(
            world_for_state(state),
            state,
            draft_text=body.draft_text,
            view_scope=body.view_scope,
            branch_id=data["branch_id"],
        )

    return app


app = create_app()
