"""Agent Indexeur : localise l'incident, puis l'écrit dans Elasticsearch via le serveur MCP."""

from datetime import UTC, datetime
from typing import Any

from osint.agents.deps import Deps
from osint.agents.state import AssessedItem, PipelineState, url_key
from osint.models import GeocodeResult, GeoPoint, IncidentReport, SourceRef


async def locate(assessed: AssessedItem, deps: Deps) -> GeoPoint | None:
    item = assessed.item
    if item.lat is not None and item.lon is not None:
        return GeoPoint(lat=item.lat, lon=item.lon, display_name=item.place or "")
    place = ", ".join(p for p in (assessed.fusion.location_name, assessed.fusion.country) if p)
    if not place:
        return None
    result = GeocodeResult.model_validate(await deps.tools.call("geocode", {"place": place}))
    return result.point if result.found else None


def build_report(
    assessed: AssessedItem, location: GeoPoint | None, run_id: str, now: datetime
) -> IncidentReport:
    item, fusion, risk = assessed.item, assessed.fusion, assessed.risk
    return IncidentReport(
        incident_id=url_key(item.url),
        event_type=fusion.event_type,
        severity=risk.severity,
        confidence=risk.confidence,
        title=risk.title,
        summary_fr=risk.summary_fr,
        justification=risk.justification,
        location_name=fusion.location_name,
        country=fusion.country,
        location=location,
        geo_status="resolved" if location else "unresolved",
        sources=[
            SourceRef(
                url=item.url,
                source_type=item.source_type,
                published=item.published,
                image_used=fusion.image_used,
            )
        ],
        first_seen=item.published or now,
        last_updated=now,
        run_id=run_id,
    )


async def index(state: PipelineState, deps: Deps) -> dict[str, Any]:
    indexed: list[str] = []
    errors: list[str] = []
    now = datetime.now(UTC)
    for assessed in state.get("assessed", []):
        try:
            location = await locate(assessed, deps)
        except Exception as exc:  # géocodage en panne : l'incident est indexé, hors carte
            errors.append(f"geocode {assessed.item.url}: {exc}")
            location = None
        try:
            report = build_report(assessed, location, state["run_id"], now)
            result = await deps.tools.call(
                "index_report", {"report": report.model_dump(mode="json")}
            )
        except Exception as exc:
            errors.append(f"index {assessed.item.url}: {exc}")
            continue
        indexed.append(result["incident_id"])
    return {"indexed": indexed, "errors": errors}
