"""Isolated loopback server for Playwright's recovery checks."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import uvicorn

from rp_engine.api import create_app
from rp_engine.service import MockBackend, Result

Fault = Literal["cognition_timeout", "hold_expression", "invalid_expression"]


class RecoveryBackend(MockBackend):
    fault: Fault | None = None

    def __init__(self):
        super().__init__()
        self.release = asyncio.Event()

    async def cognize(self, context: dict) -> Result:
        if self.fault == "cognition_timeout":
            self.fault = None
            await asyncio.Future()  # The real TurnService deadline cancels the provider await.
        return await super().cognize(context)

    async def express(self, context: dict) -> Result:
        fault = self.fault
        self.fault = None
        if fault == "hold_expression":
            await self.release.wait()
        if fault == "invalid_expression":
            return Result({"messages": "UNCOMMITTED_MODEL_RESPONSE"}, {"provider": "mock"})
        return await super().express(context)


def run(port: int, db_path: Path) -> None:
    backend = RecoveryBackend()
    app = create_app(db_path, mode="mock", backend=backend, deadline=20)

    @app.post("/__playwright/arm/{fault}", status_code=204)
    async def arm(fault: Fault):
        backend.release.clear()
        backend.fault = fault
        app.state.service.deadline = 4 if fault == "cognition_timeout" else 20

    @app.post("/__playwright/release", status_code=204)
    async def release():
        backend.release.set()

    @app.get("/__playwright/checkpoints/{session_id}/{generation_id}")
    async def checkpoints(session_id: str, generation_id: str):
        store = app.state.service.store
        generation = store.generation(session_id, generation_id)
        source_id = generation["retry_of"]
        source = store.generation(session_id, source_id) if source_id else None
        return {
            "base_branch_id": generation["base_branch_id"],
            "base_version": generation["base_version"],
            "committed_version": generation["committed_version"],
            "retry_of": source_id,
            "s1": store.cognition_checkpoint(session_id, generation_id) is not None,
            "s2": generation["plan"] is not None,
            "reused_s2": bool(source and source["plan"] and source["plan"] == generation["plan"]),
        }

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    with TemporaryDirectory(prefix="rp-recovery-") as temporary:
        run(parser.parse_args().port, Path(temporary) / "recovery.sqlite3")
