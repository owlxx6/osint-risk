"""Tests contre un vrai Elasticsearch (docker compose de dev démarré)."""

import hashlib
from uuid import uuid4

import pytest
from elasticsearch import AsyncElasticsearch
from fakes import sample_report

from osint.config import Mode, Settings
from osint.mcp_server.tools.reports import ReportStore
from osint.models import GeoPoint, SourceRef
from osint.replay import ReplayStore

pytestmark = pytest.mark.integration


class HashEmbedder:
    """Embedding déterministe : même texte, même vecteur."""

    embed_dim = 8

    async def embed(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [byte / 255 + 0.01 for byte in digest[: self.embed_dim]]


def report_at(incident_id: str, title: str, lat: float, lon: float):
    return sample_report(incident_id).model_copy(
        update={"title": title, "location": GeoPoint(lat=lat, lon=lon)}
    )


@pytest.fixture
async def store(tmp_path):
    settings = Settings()
    es = AsyncElasticsearch(
        settings.es_url,
        basic_auth=(settings.es_user, settings.es_password.get_secret_value()),
    )
    index = f"test-incidents-{uuid4().hex[:8]}"
    report_store = ReportStore(es, index, HashEmbedder(), ReplayStore(tmp_path, Mode.LIVE))
    await report_store.ensure_index()
    yield report_store
    await es.indices.delete(index=index)
    await es.close()


async def test_index_then_semantic_search(store) -> None:
    created = await store.index_report(report_at("a", "Séisme près de Marrakech", 31.6, -8.0))
    await store.index_report(report_at("b", "Inondations à Tétouan", 35.57, -5.37))
    assert created.created is True
    query = "Séisme près de Marrakech\nDe fortes pluies ont inondé plusieurs quartiers."
    results = await store.search_reports(query, days=3650)
    assert results.hits[0].incident_id == "a"


async def test_geo_filter_keeps_only_nearby(store) -> None:
    await store.index_report(report_at("a", "Séisme près de Marrakech", 31.6, -8.0))
    await store.index_report(report_at("b", "Inondations à Tétouan", 35.57, -5.37))
    results = await store.search_reports(
        "inondation", lat=35.57, lon=-5.37, radius_km=50, days=3650
    )
    assert [hit.incident_id for hit in results.hits] == ["b"]


async def test_search_window_follows_the_given_date(store) -> None:
    await store.index_report(report_at("a", "Inondations à Tétouan", 35.57, -5.37))  # 2026-10-24
    query = dict(text="Inondations à Tétouan", lat=35.57, lon=-5.37, radius_km=50, days=2)
    near = await store.search_reports(**query, around="2026-10-25T09:00:00+00:00")
    far = await store.search_reports(**query, around="2026-10-30T09:00:00+00:00")
    assert [hit.incident_id for hit in near.hits] == ["a"]
    assert far.hits == []


async def test_index_report_merges_into_existing_incident(store) -> None:
    first = report_at("a", "Inondations à Tétouan", 35.57, -5.37)
    second = first.model_copy(
        update={
            "confidence": 0.95,
            "title": "Crue majeure à Tétouan",
            "sources": [SourceRef(url="https://gdacs/1", source_type="gdacs")],
        }
    )
    created = await store.index_report(first)
    merged = await store.index_report(second)
    repeated = await store.index_report(second)
    document = (await store.es.get(index=store.index, id="a"))["_source"]
    assert (created.created, created.merged) == (True, False)
    assert (merged.created, merged.merged) == (False, True)
    assert (repeated.created, repeated.merged) == (False, False)
    assert document["source_count"] == 2
    assert document["title"] == "Crue majeure à Tétouan"
