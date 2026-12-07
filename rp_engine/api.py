import asyncio
import json
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .acc import (
    cognition_acc_hash,
    default_acc_config,
    load_acc_presets,
    normalize_acc_config,
    preview_acc_context,
)
from .action_queue import ActionQueueConfig
from .assets import delete_asset, get_asset_file, list_assets, register_asset
from .config import load_engine_config, policy_versions_summary
from .contracts import (
    AccPreviewRequest,
    AccUpdateRequest,
    AssetCreateRequest,
    CommunityInstallRequest,
    EditTurnRequest,
    GenreUpdateRequest,
    ModelProfilesUpdate,
    PackageVersion,
    PluginActionRequest,
    PluginsUpdateRequest,
    RetryRequest,
    SessionCreate,
    SessionImportRequest,
    SessionRenameRequest,
    SwitchRequest,
    TurnRequest,
    WorldCompileRequest,
    WorldCreateRequest,
    WorldImportRequest,
    WorldPublishRequest,
)
from .decision_provider import DecisionProvider
from .entities import EntityProposalError, validate_imported_entities
from .knowledge import get_knowledge_status, is_valid_genre
from .memory import embedding_status
from .plugins import ensure_gameplay_state, execute_plugin_action, normalize_plugins_config
from .presentation import build_presentation_view, build_replay_frames
from .providers import (
    COGNITION_MODELS,
    COGNITION_REASONING,
    DECISION_MODELS,
    EXPRESSION_MODELS,
    HostedProvider,
    ModelProfile,
    active_model_profiles,
    build_provider,
    configured_decision_model,
    configured_model_profiles,
    expression_selection,
    provider_key,
    resolve_prompt_versions,
)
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
from .worlds import (
    WorldCompileError,
    compile_native_world,
    delete_custom_world,
    export_world_pack,
    import_world_or_card,
    install_community_world,
    list_community_worlds,
    list_worlds,
    publish_world_package,
    resolve_world_for_scenario,
    save_custom_world,
    world_for_state,
)

SAFE_JSON = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_REQUEST_BODY_LIMITS = {"/api/v1/assets": 512_000, "/api/v1/models/profiles": 512}
LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1", "[::1]") for port in (3000, 8000)
}
_SCOPE_RANK: dict[str, int] = {"player": 0, "author": 1, "debug": 2}


def _max_client_scope() -> Literal["player", "author", "debug"]:
    raw = os.getenv("RP_MAX_CLIENT_SCOPE", "debug").strip().lower()
    if raw == "author":
        return "author"
    if raw == "debug":
        return "debug"
    return "player"


def _scope_allowed(requested: Literal["player", "author", "debug"]) -> bool:
    return _SCOPE_RANK[requested] <= _SCOPE_RANK[_max_client_scope()]


def error_response(code: str, status: int) -> JSONResponse:
    return JSONResponse({"detail": {"code": code}}, status_code=status, headers=SAFE_JSON)


def create_app(
    db_path: str | Path | None = None,
    *,
    mode: str | None = None,
    backend: Backend | None = None,
    deadline: float | None = None,
    action_queue: ActionQueueConfig | None = None,
    decision_provider: DecisionProvider | None = None,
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
            adapter = build_provider("live")
        path = Path(
            db_path if db_path is not None else os.getenv("RP_DB_PATH", ".runtime/rp.sqlite3")
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        store = Store(path)
        store.recover()
        defaults = (
            (adapter.cognition, adapter.expression)
            if isinstance(adapter, HostedProvider)
            else configured_model_profiles()
        )

        default_decision = (
            adapter.decision_model if isinstance(adapter, HostedProvider)
            else configured_decision_model()
        )

        def resolve_model_profiles() -> tuple[ModelProfile, ModelProfile, str]:
            stored = store.model_selection()
            cognition, expression = active_model_profiles(defaults, stored)
            decision = stored[2] if stored and stored[2] in DECISION_MODELS else default_decision
            return cognition, expression, decision

        def backend_for_turn() -> Backend:
            cognition, expression, decision = resolve_model_profiles()
            if isinstance(adapter, HostedProvider):
                return replace(adapter, cognition=cognition, expression=expression, decision_model=decision)
            return MockBackend((cognition.model, expression.model))

        timeout = (
            deadline if deadline is not None else float(os.getenv("RP_GENERATION_DEADLINE", "65"))
        )
        if not 0 < timeout <= 300:
            raise RuntimeError("RP_GENERATION_DEADLINE must be between 0 and 300 seconds")
        queue = action_queue
        if queue is None and backend is None:
            queue = ActionQueueConfig(
                generalized=True,
                decision_timeout_seconds=float(os.getenv("RP_DECISION_TIMEOUT_SECONDS", "8")),
                max_decision_requests=int(os.getenv("RP_MAX_DECISION_REQUESTS", "8")),
            )
        app.state.mode = selected
        app.state.resolve_model_profiles = resolve_model_profiles
        app.state.service = TurnService(
            store,
            adapter,
            timeout,
            backend_for_turn=backend_for_turn
            if isinstance(adapter, HostedProvider) or backend is None
            else None,
            action_queue=queue,
            decision_provider=decision_provider,
        )
        try:
            yield
        finally:
            await app.state.service.close()

    app = FastAPI(title="RP Engine", version=__version__, lifespan=lifespan)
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
                max_bytes = _REQUEST_BODY_LIMITS.get(request.url.path, 96_000)
                length = request.headers.get("content-length")
                if length and length.isdecimal():
                    if int(length) > max_bytes:
                        return error_response("payload_too_large", 413)
                else:
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > max_bytes:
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

    @app.get(router + "/config/policies")
    async def read_config_policies():
        return {
            "versions": policy_versions_summary(),
            "embedding": embedding_status(),
            "api_budget": load_engine_config()["api_budget"],
        }

    def model_profiles_view(cognition: ModelProfile, expression: ModelProfile, decision: str) -> dict:
        prompt_versions = resolve_prompt_versions(cognition, expression)
        return {
            "mode": app.state.mode,
            "cognition": {
                "active_model": cognition.model,
                "reasoning": cognition.reasoning,
                "output_mode": cognition.output_mode,
                "prompt_version": prompt_versions["cognition"],
                "models": list(COGNITION_MODELS),
                "reasoning_support": {k: sorted(v) for k, v in COGNITION_REASONING.items()},
                "api_key_configured": bool(provider_key(cognition.provider)),
                "provider": cognition.provider,
            },
            "expression": {
                "active_model": expression.model,
                "output_mode": expression.output_mode,
                "prompt_version": prompt_versions["expression"],
                "models": list(EXPRESSION_MODELS),
                "api_key_configured": bool(provider_key(expression.provider)),
                "provider": expression.provider,
            },
            "decision": {
                "active_model": decision,
                "models": list(DECISION_MODELS),
                "api_key_configured": bool(provider_key("openrouter")),
                "provider": "openrouter",
            },
        }

    @app.get(router + "/models/profiles")
    async def read_model_profiles(scope: Literal["player", "author", "debug"] = Query("author")):
        if scope == "player" or not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        return model_profiles_view(*app.state.resolve_model_profiles())

    @app.post(router + "/models/profiles")
    async def update_model_profiles(
        body: ModelProfilesUpdate,
        scope: Literal["player", "author", "debug"] = Query("author"),
    ):
        if scope == "player" or not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        selection = (body.cognition_model, expression_selection(body.expression_model))
        if (
            body.cognition_model not in COGNITION_MODELS
            or selection[1] not in EXPRESSION_MODELS
            or (body.decision_model is not None and body.decision_model not in DECISION_MODELS)
        ):
            return error_response("invalid_model_profile", 422)
        app.state.service.store.set_model_selection(*selection, body.decision_model)
        return model_profiles_view(*app.state.resolve_model_profiles())

    @app.get(router + "/worlds")
    async def read_worlds():
        return {"worlds": list_worlds()}

    @app.post(router + "/worlds", status_code=201)
    async def create_custom_world(body: WorldCreateRequest):
        try:
            saved = save_custom_world(body.model_dump())
        except PermissionError:
            return error_response("builtin_world_protected", 403)
        except (ValueError, TypeError):
            return error_response("invalid_world_pack", 422)
        return {"world": saved}

    @app.post(router + "/worlds/compile", status_code=201)
    async def compile_world(body: WorldCompileRequest):
        try:
            source = body.payload if body.payload is not None else body.document
            saved = save_custom_world(
                compile_native_world(source, source_format=body.format), compiled=True
            )
        except PermissionError:
            return error_response("builtin_world_protected", 403)
        except WorldCompileError as exc:
            return error_response(exc.code, 422)
        return {"world": saved}

    @app.post(router + "/worlds/import", status_code=201)
    async def import_custom_world(body: WorldImportRequest):
        try:
            saved = import_world_or_card(body.payload)
        except PermissionError:
            return error_response("builtin_world_protected", 403)
        except (ValueError, TypeError):
            return error_response("invalid_world_pack", 422)
        return {"world": saved}

    @app.get(router + "/worlds/{world_id}/export")
    async def export_world(world_id: str, version: PackageVersion = "1.0.0"):
        if not _scope_allowed("author"):
            return error_response("scope_forbidden", 403)
        try:
            return export_world_pack(world_id, version)
        except ValueError:
            return error_response("unknown_world", 404)

    @app.delete(router + "/worlds/{world_id}")
    async def remove_custom_world(world_id: str):
        try:
            delete_custom_world(world_id)
        except PermissionError:
            return error_response("builtin_world_protected", 403)
        except (FileNotFoundError, ValueError):
            return error_response("unknown_world", 404)
        return {"deleted": True, "id": world_id}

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
            world, resolved_world = resolve_world_for_scenario(
                body.scenario, body.world_id or body.state.get("world_id")
            )
        except ValueError:
            return error_response("unknown_world", 422)
        imported_state = {**body.state, "world_id": resolved_world, "scenario": body.scenario}
        try:
            validate_imported_entities(world, imported_state)
        except EntityProposalError:
            return error_response("invalid_entity_registry", 422)
        return public_session(store.import_session(body.scenario, imported_state, body.messages))

    @app.get(router + "/sessions/{session_id}")
    async def read_session(session_id: str):
        return public_session(app.state.service.store.session(session_id))

    @app.delete(router + "/sessions/{session_id}")
    async def remove_session(session_id: str):
        app.state.service.store.delete_session(session_id)
        return {"deleted": True, "id": session_id}

    @app.get(router + "/sessions/{session_id}/export")
    async def export_session(
        session_id: str,
        scope: Literal["player", "author", "debug"] | None = Query(None),
    ):
        effective_scope: Literal["player", "author", "debug"] = (
            scope
            if scope is not None
            else ("player" if _max_client_scope() == "player" else "author")
        )
        if not _scope_allowed(effective_scope):
            return error_response("scope_forbidden", 403)
        if effective_scope == "player":
            session_view = app.state.service.store.session(session_id)
            return {
                "format": "rp-engine-player-export-v0.6",
                "scenario": session_view["scenario"],
                "world_id": session_view["state"].get("world_id", "house"),
                "title": session_view.get("title", ""),
                "presentation": build_presentation_view(session_view, scope="player"),
                "messages": session_view["messages"],
            }
        return app.state.service.store.export_session(session_id)

    @app.get(router + "/sessions/{session_id}/inspector")
    async def read_inspector(
        session_id: str, scope: Literal["player", "author", "debug"] = Query("debug")
    ):
        if not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        return public_inspector(app.state.service.store.inspector(session_id), scope=scope)

    @app.get(router + "/sessions/{session_id}/presentation")
    async def read_presentation(
        session_id: str, scope: Literal["player", "author", "debug"] = Query("player")
    ):
        if not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        return build_presentation_view(app.state.service.store.session(session_id), scope=scope)

    @app.get(router + "/sessions/{session_id}/events")
    async def read_session_events(
        session_id: str,
        scope: Literal["player", "author", "debug"] = Query("player"),
        branch_id: str | None = Query(None),
        limit: int = Query(50, ge=1, le=200),
    ):
        if not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        events = app.state.service.store.list_events(session_id, branch_id=branch_id, limit=limit)
        if scope == "player":
            events = [ev for ev in events if "user" in (ev.get("witnesses") or [])]
        return {"events": events, "scope": scope}

    @app.post(router + "/sessions/{session_id}/rename")
    async def rename_active_session(session_id: str, body: SessionRenameRequest):
        return public_session(app.state.service.store.rename_session(session_id, body.title))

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

    @app.post(router + "/sessions/{session_id}/generations/{gen_id}/edit", status_code=202)
    async def edit_turn(session_id: str, gen_id: str, body: EditTurnRequest):
        return public_generation(app.state.service.submit(session_id, body, edit_of=gen_id))

    @app.post(router + "/sessions/{session_id}/generations/{gen_id}/cancel")
    async def cancel_turn(session_id: str, gen_id: str):
        return public_generation(await app.state.service.cancel(session_id, gen_id))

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
    async def read_session_acc(
        session_id: str, scope: Literal["player", "author", "debug"] = Query("debug")
    ):
        if not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        data = app.state.service.store.session(session_id)
        acc = data["state"].get("acc") or default_acc_config()
        if scope == "player":
            return {
                "acc": {
                    "enabled": bool(acc.get("enabled", False)),
                    "mode": acc.get("mode", "automatic"),
                    "profile_version": int(acc.get("profile_version", 1)),
                    "entries": [],
                    "limits": acc.get("limits") or {},
                },
                "acc_runtime": {"counters": {}},
                "branch_id": data["branch_id"],
                "version": data["version"],
            }
        return {
            "acc": acc,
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
        if not _scope_allowed(body.view_scope):
            return error_response("scope_forbidden", 403)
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

    @app.get(router + "/assets")
    async def read_assets(world_id: str | None = Query(None), entity_id: str | None = Query(None)):
        return {"assets": list_assets(world_id=world_id, entity_id=entity_id)}

    @app.post(router + "/assets", status_code=201)
    async def create_asset(body: AssetCreateRequest):
        try:
            saved = register_asset(body.model_dump())
        except ValueError as exc:
            return error_response(str(exc), 422)
        return {"asset": saved}

    @app.get(router + "/assets/files/{asset_id}")
    async def read_asset_file(asset_id: str):
        try:
            data, mime = get_asset_file(asset_id)
        except (ValueError, FileNotFoundError):
            return error_response("asset_not_found", 404)
        return Response(
            content=data,
            media_type=mime,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox",
            },
        )

    @app.delete(router + "/assets/{asset_id}")
    async def remove_asset(asset_id: str):
        try:
            delete_asset(asset_id)
        except (ValueError, FileNotFoundError):
            return error_response("asset_not_found", 404)
        return {"deleted": True, "id": asset_id}

    @app.post(router + "/sessions/{session_id}/plugins")
    async def update_session_plugins(session_id: str, body: PluginsUpdateRequest):
        store = app.state.service.store

        def updater(state: dict) -> dict:
            state["plugins"] = normalize_plugins_config(
                {"enabled": body.enabled, "modules": body.modules}
            )
            ensure_gameplay_state(world_for_state(state), state)
            return state

        return public_session(
            store.update_state_fields(
                session_id, body.expected_branch_id, body.expected_state_version, updater
            )
        )

    @app.post(router + "/sessions/{session_id}/plugins/action")
    async def run_session_plugin_action(session_id: str, body: PluginActionRequest):
        store = app.state.service.store
        try:

            def updater(state: dict) -> dict:
                return execute_plugin_action(
                    world_for_state(state), state, body.action, body.target_id
                )

            return public_session(
                store.update_state_fields(
                    session_id, body.expected_branch_id, body.expected_state_version, updater
                )
            )
        except ValueError as exc:
            return error_response(str(exc), 422)

    @app.get(router + "/sessions/{session_id}/replay")
    async def read_session_replay(
        session_id: str, scope: Literal["player", "author", "debug"] = Query("player")
    ):
        if not _scope_allowed(scope):
            return error_response("scope_forbidden", 403)
        store = app.state.service.store
        data = store.session(session_id)
        state = data["state"]
        events = store.list_events(session_id, branch_id=data["branch_id"], limit=200)
        return build_replay_frames(
            world_for_state(state), state, data["messages"], events, scope=scope
        )

    @app.get(router + "/community/worlds")
    async def read_community_worlds():
        return {"packages": list_community_worlds()}

    @app.post(router + "/worlds/{world_id}/publish", status_code=201)
    async def publish_world(world_id: str, body: WorldPublishRequest):
        if not _scope_allowed("author"):
            return error_response("scope_forbidden", 403)
        try:
            pkg = publish_world_package(world_id, **body.model_dump())
        except FileExistsError as exc:
            return error_response(str(exc), 409)
        except ValueError:
            return error_response("unknown_world", 404)
        return {"package": pkg}

    @app.post(router + "/community/worlds/{package_id}/install", status_code=201)
    async def install_community(package_id: str, body: CommunityInstallRequest):
        try:
            saved = install_community_world(package_id, custom_id=body.custom_id)
        except PermissionError:
            return error_response("builtin_world_protected", 403)
        except (ValueError, TypeError):
            return error_response("invalid_world_pack", 422)
        return {"world": saved}

    return app


app = create_app()
