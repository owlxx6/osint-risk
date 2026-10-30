"""Une exécution complète du pipeline ; le bilan part dans les journaux."""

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
from osint.replay import ReplayStore

log = logging.getLogger(__name__)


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
        "errors": len(state.get("errors", [])),
        "gemini_calls": gemini_calls,
        "duration_s": round(duration_s, 1),
    }


async def run_once(settings: Settings) -> dict[str, Any]:
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:6]}"
    gemini = build_gemini(settings, ReplayStore(settings.replay_dir, settings.osint_mode))
    started = time.monotonic()
    # Serveur MCP injoignable : l'exception remonte, l'exécution échoue immédiatement.
    async with Client(settings.mcp_url) as client:
        graph = build_graph(Deps(tools=ToolClient(client), gemini=gemini, settings=settings))
        state = await graph.ainvoke({"run_id": run_id, "errors": []})
    for error in state.get("errors", []):
        log.warning("item_error", extra={"fields": {"run_id": run_id, "error": error}})
    summary = summarize(
        state,
        mode=settings.osint_mode,
        gemini_calls=gemini.calls,
        duration_s=time.monotonic() - started,
    )
    log.info("run_finished", extra={"fields": summary})
    return summary


def main() -> None:
    setup_logging()
    try:
        asyncio.run(run_once(get_settings()))
    except Exception:
        log.exception("run_failed")
        raise SystemExit(1) from None
