"""Une exécution complète du pipeline ; le bilan part dans les journaux et dans pipeline_runs."""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from mcp import Client

from osint.agents.deps import Deps
from osint.agents.graph import build_graph
from osint.agents.mcp_client import ToolClient
from osint.config import Mode, Settings, get_settings
from osint.llm.factory import build_gemini
from osint.log import setup_logging
from osint.models import PipelineRun, RunStatus
from osint.replay import ReplayStore

log = logging.getLogger(__name__)

MAX_RUN_ERRORS = 10  # messages d'erreur gardés dans le bilan : les comptes, eux, restent exacts
MAX_ERROR_CHARS = 300


def summarize(
    state: dict[str, Any], *, mode: Mode, gemini_calls: int, duration_s: float
) -> dict[str, Any]:
    return {
        "run_id": state["run_id"],
        "mode": mode.value,
        "collected": len(state.get("raw_items", [])),
        "relevant": len(state.get("fused", [])),
        "assessed": len(state.get("assessed", [])),
        "indexed": len(state.get("indexed", [])),
        "merged": len(state.get("merged", [])),
        "errors": len(state.get("errors", [])),
        "gemini_calls": gemini_calls,
        "duration_s": round(duration_s, 1),
    }


def build_run(
    summary: dict[str, Any],
    state: dict[str, Any],
    *,
    started_at: datetime,
    failure: str | None = None,
) -> PipelineRun:
    """`failure` : le graphe a planté, l'état partiel est perdu et l'exception devient l'erreur."""
    messages = [failure] if failure else list(state.get("errors", []))
    status: RunStatus = "failed" if failure else "partial" if messages else "ok"
    return PipelineRun(
        **{**summary, "errors": len(messages)},
        status=status,
        started_at=started_at,
        error_messages=[message[:MAX_ERROR_CHARS] for message in messages[:MAX_RUN_ERRORS]],
    )


async def record_run(tools: ToolClient, run: PipelineRun) -> None:
    """Le bilan est utile, pas vital : s'il ne part pas, l'exécution n'échoue pas pour autant."""
    try:
        await tools.call("record_run", {"run": run.model_dump(mode="json")})
    except Exception:
        log.exception("run_record_failed", extra={"fields": {"run_id": run.run_id}})


async def run_once(settings: Settings) -> dict[str, Any]:
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:6]}"
    started_at = datetime.now(UTC)
    gemini = build_gemini(settings, ReplayStore(settings.replay_dir, settings.osint_mode))
    started = time.monotonic()
    # Serveur MCP injoignable : l'exception remonte, l'exécution échoue immédiatement.
    async with Client(settings.mcp_url) as client:
        tools = ToolClient(client)
        graph = build_graph(Deps(tools=tools, gemini=gemini, settings=settings))
        state: dict[str, Any] = {}
        crash: Exception | None = None
        try:
            state = await graph.ainvoke({"run_id": run_id, "errors": []})
        except Exception as exc:  # le bilan part quand même, puis l'exception remonte
            crash = exc
        for error in state.get("errors", []):
            log.warning("item_error", extra={"fields": {"run_id": run_id, "error": error}})
        summary = summarize(
            {**state, "run_id": run_id},
            mode=settings.osint_mode,
            gemini_calls=gemini.calls,
            duration_s=time.monotonic() - started,
        )
        failure = f"{type(crash).__name__}: {crash}" if crash else None
        run = build_run(summary, state, started_at=started_at, failure=failure)
        await record_run(tools, run)
    if crash is not None:
        raise crash
    log.info("run_finished", extra={"fields": {**summary, "status": run.status}})
    return summary


def main() -> None:
    setup_logging()
    try:
        asyncio.run(run_once(get_settings()))
    except Exception:
        log.exception("run_failed")
        raise SystemExit(1) from None
