"""Outil record_run : une ligne par exécution du pipeline dans l'index pipeline_runs."""

from typing import Any

from elasticsearch import AsyncElasticsearch

from osint.models import PipelineRun, RunResult

COUNTERS = ("collected", "relevant", "assessed", "indexed", "merged", "errors", "gemini_calls")


def runs_mapping() -> dict[str, Any]:
    return {
        "properties": {
            "run_id": {"type": "keyword"},
            "mode": {"type": "keyword"},
            "status": {"type": "keyword"},
            "started_at": {"type": "date"},
            "duration_s": {"type": "float"},
            **{counter: {"type": "integer"} for counter in COUNTERS},
            "error_messages": {"type": "text"},
        }
    }


class RunStore:
    def __init__(self, es: AsyncElasticsearch, index: str) -> None:
        self.es = es
        self.index = index

    async def ensure_index(self) -> None:
        if not await self.es.indices.exists(index=self.index):
            await self.es.indices.create(index=self.index, mappings=runs_mapping())

    async def record_run(self, run: PipelineRun) -> RunResult:
        """Un identifiant d'exécution = un document : rejouer l'écriture ne crée pas de doublon."""
        await self.es.index(
            index=self.index,
            id=run.run_id,
            document=run.model_dump(mode="json"),
            refresh="wait_for",
        )
        return RunResult(run_id=run.run_id)
