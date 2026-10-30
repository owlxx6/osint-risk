"""Outils index_report et search_reports : Elasticsearch, recherche sémantique + spatiale.

L'embedding est calculé ici, côté serveur : les agents envoient du texte, jamais des vecteurs.
"""

from typing import Any, Protocol

from elasticsearch import AsyncElasticsearch

from osint.models import IncidentReport, IndexResult, SearchHit, SearchResults
from osint.replay import ReplayStore

SEARCH_FIELDS = ("incident_id", "event_type", "severity", "title", "location_name", "first_seen")


class Embedder(Protocol):
    embed_dim: int

    async def embed(self, text: str) -> list[float]: ...


def index_mapping(dim: int) -> dict[str, Any]:
    return {
        "properties": {
            "incident_id": {"type": "keyword"},
            "event_type": {"type": "keyword"},
            "severity": {"type": "integer"},
            "confidence": {"type": "float"},
            "title": {"type": "text"},
            "summary_fr": {"type": "text"},
            "justification": {"type": "text"},
            "location_name": {"type": "keyword"},
            "country": {"type": "keyword"},
            "location": {"type": "geo_point"},
            "geo_status": {"type": "keyword"},
            "embedding": {
                "type": "dense_vector",
                "dims": dim,
                "index": True,
                "similarity": "cosine",
            },
            "sources": {
                "type": "nested",
                "properties": {
                    "url": {"type": "keyword"},
                    "source_type": {"type": "keyword"},
                    "published": {"type": "date"},
                    "image_used": {"type": "boolean"},
                },
            },
            "first_seen": {"type": "date"},
            "last_updated": {"type": "date"},
            "run_id": {"type": "keyword"},
        }
    }


def to_document(report: IncidentReport, embedding: list[float]) -> dict[str, Any]:
    document = report.model_dump(mode="json")
    if report.location is None:
        document.pop("location", None)
    else:
        document["location"] = {"lat": report.location.lat, "lon": report.location.lon}
    document["embedding"] = embedding
    return document


def knn_query(
    vector: list[float],
    *,
    lat: float | None,
    lon: float | None,
    radius_km: float,
    days: int,
    k: int,
) -> dict[str, Any]:
    filters: list[dict[str, Any]] = [{"range": {"first_seen": {"gte": f"now-{days}d/d"}}}]
    if lat is not None and lon is not None:
        filters.append(
            {"geo_distance": {"distance": f"{radius_km}km", "location": {"lat": lat, "lon": lon}}}
        )
    return {
        "field": "embedding",
        "query_vector": vector,
        "k": k,
        "num_candidates": max(50, 10 * k),
        "filter": filters,
    }


class ReportStore:
    def __init__(
        self, es: AsyncElasticsearch, index: str, embedder: Embedder, replay: ReplayStore
    ) -> None:
        self.es = es
        self.index = index
        self.embedder = embedder
        self.replay = replay

    async def ensure_index(self) -> None:
        if not await self.es.indices.exists(index=self.index):
            await self.es.indices.create(
                index=self.index, mappings=index_mapping(self.embedder.embed_dim)
            )

    async def index_report(self, report: IncidentReport) -> IndexResult:
        embedding = await self.embedder.embed(f"{report.title}\n{report.summary_fr}")
        response = await self.es.index(
            index=self.index,
            id=report.incident_id,
            document=to_document(report, embedding),
            refresh="wait_for",
        )
        return IndexResult(incident_id=report.incident_id, created=response["result"] == "created")

    async def search_reports(
        self,
        text: str,
        lat: float | None = None,
        lon: float | None = None,
        radius_km: float = 100.0,
        days: int = 30,
        k: int = 5,
    ) -> SearchResults:
        """En replay, le résultat enregistré est rejoué : la réponse ne dépend pas de l'état
        actuel de l'index, donc la conversation de l'agent Risque reste identique."""
        payload = {
            "text": text,
            "lat": lat,
            "lon": lon,
            "radius_km": radius_km,
            "days": days,
            "k": k,
        }

        async def call() -> dict[str, Any]:
            vector = await self.embedder.embed(text)
            response = await self.es.search(
                index=self.index,
                knn=knn_query(vector, lat=lat, lon=lon, radius_km=radius_km, days=days, k=k),
                size=k,
                source_excludes=["embedding"],
            )
            hits = [
                SearchHit(score=hit["_score"], **{f: hit["_source"][f] for f in SEARCH_FIELDS})
                for hit in response["hits"]["hits"]
            ]
            return SearchResults(hits=hits).model_dump(mode="json")

        return SearchResults.model_validate(await self.replay.through("search", payload, call))
