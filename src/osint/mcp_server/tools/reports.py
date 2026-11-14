"""Outils index_report et search_reports : Elasticsearch, recherche sémantique + spatiale.

L'embedding est calculé ici, côté serveur : les agents envoient du texte, jamais des vecteurs.
"""

from datetime import UTC, datetime
from typing import Any, Protocol

from elasticsearch import AsyncElasticsearch, NotFoundError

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
            "source_count": {"type": "integer"},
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
    document["source_count"] = len(report.sources)
    return document


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def merge_reports(existing: IncidentReport, new: IncidentReport) -> IncidentReport:
    """Ajoute à `existing` les sources de `new`.

    L'évaluation la plus sûre l'emporte : confiance la plus haute, et à égalité celle déjà en
    place. La position de l'autre rapport sert de repli si l'évaluation retenue n'en a pas.
    """
    winner, other = (new, existing) if new.confidence > existing.confidence else (existing, new)
    known = {source.url for source in existing.sources}
    sources = existing.sources + [source for source in new.sources if source.url not in known]
    located = winner if winner.location is not None else other
    return winner.model_copy(
        update={
            "incident_id": existing.incident_id,
            "location": located.location,
            "geo_status": located.geo_status,
            "sources": sources,
            "first_seen": min(_utc(existing.first_seen), _utc(new.first_seen)),
            "last_updated": max(_utc(existing.last_updated), _utc(new.last_updated)),
            "run_id": new.run_id,
        }
    )


def knn_query(
    vector: list[float],
    *,
    lat: float | None,
    lon: float | None,
    radius_km: float,
    days: int,
    k: int,
    around: str | None = None,
) -> dict[str, Any]:
    # Sans `around` : les `days` derniers jours. Avec : `days` jours de part et d'autre de cette
    # date (ISO 8601), ce qui rend la recherche indépendante de l'heure d'exécution.
    window = (
        {"gte": f"{around}||-{days}d", "lte": f"{around}||+{days}d"}
        if around
        else {"gte": f"now-{days}d"}
    )
    filters: list[dict[str, Any]] = [{"range": {"first_seen": window}}]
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

    async def _existing(self, incident_id: str) -> IncidentReport | None:
        try:
            response = await self.es.get(index=self.index, id=incident_id)
        except NotFoundError:
            return None
        return IncidentReport.model_validate(response["_source"])

    async def index_report(self, report: IncidentReport) -> IndexResult:
        """Crée l'incident, ou ajoute les sources du rapport à l'incident qui existe déjà."""
        existing = await self._existing(report.incident_id)
        stored = merge_reports(existing, report) if existing else report
        embedding = await self.embedder.embed(f"{stored.title}\n{stored.summary_fr}")
        response = await self.es.index(
            index=self.index,
            id=stored.incident_id,
            document=to_document(stored, embedding),
            refresh="wait_for",
        )
        added = len(stored.sources) - len(existing.sources) if existing else 0
        return IndexResult(
            incident_id=stored.incident_id,
            created=response["result"] == "created",
            merged=added > 0,
        )

    async def search_reports(
        self,
        text: str,
        lat: float | None = None,
        lon: float | None = None,
        radius_km: float = 100.0,
        days: int = 30,
        k: int = 5,
        around: str | None = None,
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
        if around:  # absent sinon : les recherches de l'agent Risque gardent leur empreinte
            payload["around"] = around

        async def call() -> dict[str, Any]:
            vector = await self.embedder.embed(text)
            response = await self.es.search(
                index=self.index,
                knn=knn_query(
                    vector, lat=lat, lon=lon, radius_km=radius_km, days=days, k=k, around=around
                ),
                size=k,
                source_excludes=["embedding"],
            )
            hits = [
                SearchHit(score=hit["_score"], **{f: hit["_source"][f] for f in SEARCH_FIELDS})
                for hit in response["hits"]["hits"]
            ]
            return SearchResults(hits=hits).model_dump(mode="json")

        return SearchResults.model_validate(await self.replay.through("search", payload, call))
