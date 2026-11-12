"""Tests contre un vrai Elasticsearch (docker compose de dev démarré)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from elasticsearch import AsyncElasticsearch

from osint.config import Settings
from osint.mcp_server.tools.runs import RunStore
from osint.models import PipelineRun

pytestmark = pytest.mark.integration


@pytest.fixture
async def run_store():
    settings = Settings()
    es = AsyncElasticsearch(
        settings.es_url,
        basic_auth=(settings.es_user, settings.es_password.get_secret_value()),
    )
    index = f"test-runs-{uuid4().hex[:8]}"
    store = RunStore(es, index)
    await store.ensure_index()
    yield store
    await es.indices.delete(index=index)
    await es.close()


async def test_record_run_writes_one_document_per_run(run_store) -> None:
    run = PipelineRun(
        run_id="r1",
        mode="replay",
        status="partial",
        started_at=datetime(2026, 11, 12, 10, 0, tzinfo=UTC),
        duration_s=1.2,
        collected=5,
        indexed=2,
        merged=1,
        errors=1,
        error_messages=["geocode https://a/1: timeout"],
    )
    first = await run_store.record_run(run)
    await run_store.record_run(run)  # rejouer le même bilan ne crée pas de doublon
    document = (await run_store.es.get(index=run_store.index, id="r1"))["_source"]
    total = await run_store.es.count(index=run_store.index)
    assert first.run_id == "r1"
    assert total["count"] == 1
    assert (document["status"], document["merged"], document["collected"]) == ("partial", 1, 5)
