"""Run the approved three-model acceptance in an isolated, playable database."""

import argparse
import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path
from time import monotonic, sleep

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from rp_engine.action_queue import ActionQueueConfig
from rp_engine.api import create_app
from rp_engine.openrouter_decisions import DECISIONS_URL
from rp_engine.providers import build_provider
from rp_engine.worlds import compile_native_world

ROOT = Path(__file__).resolve().parents[1]
WORLD_SOURCE = ROOT / "scripts" / "fixtures" / "rp_live_reading_room.yaml"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
CAP = Decimal("0.15")
MODELS = {
    "z-ai/glm-5.3-flash": (CHAT_URL, 8, 28_000, 4096, Decimal("0.15"), Decimal("0.45")),
    "google/gemma-4-31b-it": (CHAT_URL, 8, 28_000, 4096, Decimal("0.20"), Decimal("0.60")),
    "typesafe/jev-1.14": (DECISIONS_URL, 32, 4_000, 0, Decimal("0.042"), Decimal(0)),
}
USER_TURNS = (
    [{"kind": "say", "target": "an", "text": "An ơi, trước lúc bàn giao ca mình còn cần chuẩn bị gì?"}],
    [{"kind": "look"}],
    [{"kind": "say", "target": "dao", "text": "Đào ơi, phần kiểm đồ đang tới đâu rồi?"}],
    [{"kind": "move", "target": "archive"}],
    [{"kind": "say", "target": "vy", "text": "Vy đã kiểm tra phần nào rồi? Mình giúp được việc gì không?"}],
    [{"kind": "wait"}],
)


class AcceptanceTransport(httpx.AsyncBaseTransport):
    def __init__(self, ledger: Path):
        self.ledger = ledger
        self.calls = Counter()
        self.generation_attempts = 0
        self.reserved = Decimal(0)
        self.cost = Decimal(0)
        self.stop_reason = None
        if ledger.exists():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event["status"] == "dispatch":
                    self.calls[event["model"]] += 1
                    self.reserved += Decimal(event["reserved_usd"])
                elif event["status"] == "response" and event["cost_usd"] is not None:
                    self.cost += Decimal(str(event["cost_usd"]))
                elif event["status"] == "generation":
                    self.generation_attempts += 1
                if event.get("stop_reason"):
                    self.stop_reason = event["stop_reason"]

    def record(self, event: dict) -> None:
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def stop(self, reason: str, request: httpx.Request) -> None:
        self.stop_reason = reason
        self.record({"status": "stopped", "stop_reason": reason})
        raise httpx.RequestError(reason, request=request)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.stop_reason:
            self.stop(self.stop_reason, request)
        body = json.loads(request.content)
        model = body.get("model")
        if model not in MODELS:
            self.stop("model_not_approved", request)
        endpoint, attempts, input_max, output_max, input_price, output_price = MODELS[model]
        if str(request.url) != endpoint or request.method != "POST":
            self.stop("endpoint_not_approved", request)
        allowance = (input_max * input_price + output_max * output_price) / 1_000_000
        if self.calls[model] >= attempts or max(self.reserved, self.cost) + allowance > CAP:
            self.stop("budget_exhausted", request)
        routing = body.setdefault("provider", {})
        routing.update(
            allow_fallbacks=False,
            max_price={"prompt": float(input_price), "completion": float(output_price), "request": 0},
        )
        content = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        framing = 1024 if endpoint == CHAT_URL else 512
        if (
            len(content) + framing > input_max
            or (endpoint == CHAT_URL and not 0 < body.get("max_completion_tokens", 0) <= output_max)
        ):
            self.stop("request_exceeds_token_reservation", request)
        headers = request.headers.copy()
        headers.pop("content-length", None)
        outbound = httpx.Request(
            "POST", request.url, headers=headers, content=content, extensions=request.extensions
        )
        self.calls[model] += 1
        self.reserved += allowance
        self.record({"status": "dispatch", "model": model, "endpoint": endpoint,
                     "reserved_usd": str(allowance), "bytes": len(content)})
        started = monotonic()
        try:
            async with httpx.AsyncHTTPTransport(retries=0) as transport:
                response = await transport.handle_async_request(outbound)
                await response.aread()
        except (httpx.RequestError, httpx.TransportError) as error:
            self.stop_reason = "transport_failure"
            self.record({"status": "failed_transport", "model": model, "error": type(error).__name__,
                         "stop_reason": self.stop_reason})
            raise
        try:
            response_payload = response.json()
        except ValueError:
            response_payload = {}
        payload = response_payload if isinstance(response_payload, dict) else {}
        usage = payload.get("usage") or {}
        usage = usage if isinstance(usage, dict) else {}
        cost = usage.get("cost")
        input_tokens = usage.get("input_tokens", usage.get("prompt_tokens"))
        output_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
        if type(cost) in {float, int} and 0 <= cost < 1:
            self.cost += Decimal(str(cost))
        if (
            (type(input_tokens) is int and input_tokens > input_max)
            or (endpoint == CHAT_URL and type(output_tokens) is int and output_tokens > output_max)
            or self.cost > CAP
        ):
            self.stop_reason = "billed_usage_over_reservation"
        if response.status_code in {401, 402, 403, 429}:
            self.stop_reason = "gateway_auth_billing_or_rate_limit"
        self.record({
            "status": "response", "model": model, "http_status": response.status_code,
            "id": payload.get("id"), "upstream": payload.get("provider"),
            "input_tokens": input_tokens, "output_tokens": output_tokens, "cost_usd": cost,
            "latency_ms": round((monotonic() - started) * 1000),
            "stop_reason": self.stop_reason,
        })
        return response


def get(client: TestClient, path: str) -> dict:
    return client.get(path).raise_for_status().json()


def post(client: TestClient, path: str, data: dict) -> dict:
    return client.post(path, json=data).raise_for_status().json()


def play(client: TestClient, session: dict, transport: AcceptanceTransport) -> list[dict]:
    base = f"/api/v1/sessions/{session['id']}"
    results = []
    retries = 0
    for index, segments in enumerate(USER_TURNS):
        if transport.stop_reason:
            break
        head = get(client, base)
        claim = post(client, f"{base}/turns", {
            "client_request_id": f"acceptance-{index}", "expected_state_version": head["version"],
            "branch_id": head["branch_id"], "segments": segments,
        })
        while True:
            path = f"{base}/generations/{claim['id']}"
            expires = monotonic() + 180
            while (result := get(client, path))["status"] == "running":
                if monotonic() > expires:
                    raise TimeoutError("acceptance_poll_timeout")
                sleep(0.3)
            inspector = get(client, f"{base}/inspector?scope=debug")
            results.append({"generation": result, "inspector": inspector, "user_input": segments})
            print(json.dumps({"generation": result["id"], "status": result["status"],
                              "error": result.get("error"), "api_calls": result["api_calls"]}),
                  flush=True)
            if result["status"] != "failed" or retries >= 2 or transport.stop_reason:
                break
            # Retry an actual failed attempt only. Each retry is still inside the approved limits.
            retries += 1
            live = get(client, base)
            claim = post(client, f"{path}/retry", {
                "client_request_id": f"acceptance-retry-{retries}",
                "expected_state_version": live["version"], "branch_id": live["branch_id"],
                "mode": "full",
            })
    return results


def configured_app(output: Path):
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    os.environ.update({
        "RP_CUSTOM_WORLDS_DIR": str(output / "worlds"),
        "RP_MAX_CLIENT_SCOPE": "debug",
        "RP_EMBEDDING_MODE": "local",
        "RP_COGNITION_MODEL": "z-ai/glm-5.3-flash",
        "RP_COGNITION_ROUTE": "",
        "RP_COGNITION_REASONING": "low",
        "RP_COGNITION_OUTPUT": "json",
        "RP_DECISION_MODEL": "typesafe/jev-1.14",
        "RP_EXPRESSION_PROVIDER": "openrouter",
        "RP_EXPRESSION_MODEL": "google/gemma-4-31b-it",
        "RP_EXPRESSION_OUTPUT": "json",
        "RP_PROVIDER_TIMEOUT_SECONDS": "45",
    })
    transport = AcceptanceTransport(output / "openrouter.jsonl")
    backend = build_provider(openrouter_transport=transport, decision_transport=transport)
    queue = ActionQueueConfig(generalized=True, max_decision_requests=4, decision_timeout_seconds=12)
    app = create_app(output / "playtest.sqlite3", mode="live", backend=backend, deadline=150,
                     action_queue=queue)

    @app.middleware("http")
    async def generation_limit(request: Request, call_next):
        parts = request.url.path.strip("/").split("/")
        if (
            request.method == "POST" and parts[:3] == ["api", "v1", "sessions"]
            and (
                (len(parts) == 5 and parts[4] == "turns")
                or (len(parts) == 7 and parts[4] == "generations" and parts[6] in {"retry", "edit"})
            )
        ):
            if (
                transport.generation_attempts >= 8 or transport.stop_reason
                or parts[3] != app.state.acceptance_session
            ):
                return JSONResponse({"detail": {"code": "acceptance_budget_closed"}}, status_code=429)
            transport.generation_attempts += 1
            transport.record({"status": "generation", "session_id": parts[3]})
        return await call_next(request)

    return app, transport


def main() -> None:
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--execute", action="store_true")
    modes.add_argument("--serve", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--port", type=int, default=8077)
    args = parser.parse_args()
    world = compile_native_world(WORLD_SOURCE.read_text(encoding="utf-8"))
    if world.get("reactions"):
        raise ValueError("acceptance_world_contains_preset_reactions")
    if not args.execute and not args.serve:
        print(json.dumps({"world": world["id"], "models": list(MODELS), "cap_usd": str(CAP)}))
        return
    if args.output is None:
        parser.error("--output is required for execution or handoff")
    output = args.output.resolve()
    if args.serve:
        import uvicorn

        session_id = (output / "session-id.txt").read_text(encoding="utf-8").strip()
        if not (output / "evidence.json").is_file() or not (output / "playtest.sqlite3").is_file():
            parser.error("--serve requires a completed acceptance run")
        lock = output / ".handoff.lock"
        with lock.open("x", encoding="utf-8"):
            pass
        try:
            app, _ = configured_app(output)
            app.state.acceptance_session = session_id
            uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
        finally:
            lock.unlink()
        return

    output.mkdir(parents=True, exist_ok=False)
    app, transport = configured_app(output)
    with TestClient(app, base_url="http://localhost") as client:
        post(client, "/api/v1/worlds/compile", {"document": WORLD_SOURCE.read_text(encoding="utf-8")})
        session = post(client, "/api/v1/sessions", {
            "world_id": world["id"], "scenario": "afternoon_shift",
        })
        app.state.acceptance_session = session["id"]
        (output / "session-id.txt").write_text(session["id"], encoding="utf-8")
        print(json.dumps({"session": session["id"], "output": str(output)}), flush=True)
        results = play(client, session, transport)
        base = f"/api/v1/sessions/{session['id']}"
        evidence = {
            "session": get(client, base), "events": get(client, f"{base}/events?scope=debug"),
            "generations": results, "attempts": dict(transport.calls),
            "reported_cost_usd": str(transport.cost), "reserved_usd": str(transport.reserved),
            "stop_reason": transport.stop_reason,
        }
        (output / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
