"""Agent Indexeur : localise l'incident, le rapproche d'un incident connu, puis l'écrit via MCP."""

from datetime import UTC, datetime
from typing import Any

from osint.agents.deps import Deps
from osint.agents.state import AssessedItem, PipelineState, url_key
from osint.models import GeocodeResult, GeoPoint, IncidentReport, SearchResults, SourceRef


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


async def find_match(report: IncidentReport, deps: Deps) -> str | None:
    """Identifiant d'un incident connu qui décrit le même événement, s'il y en a un.

    Même type, à moins de merge_radius_km, à moins de merge_window_days de la date du rapport
    (pas de l'heure d'exécution : un article de la veille se rapproche encore), et un texte assez
    proche (score de similarité). Sans position, la distance est invérifiable : pas de fusion.
    """
    if report.location is None:
        return None
    settings = deps.settings
    found = await deps.tools.call(
        "search_reports",
        {
            "text": f"{report.title}\n{report.summary_fr}",
            "lat": report.location.lat,
            "lon": report.location.lon,
            "radius_km": settings.merge_radius_km,
            "days": settings.merge_window_days,
            "around": report.first_seen.isoformat(),
        },
    )
    candidates = [
        hit
        for hit in SearchResults.model_validate(found).hits
        if hit.event_type is report.event_type and hit.score >= settings.merge_min_score
    ]
    return max(candidates, key=lambda hit: hit.score).incident_id if candidates else None


async def index(state: PipelineState, deps: Deps) -> dict[str, Any]:
    indexed: list[str] = []
    merged: list[str] = []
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
            try:
                match = await find_match(report, deps)
            except Exception as exc:  # recherche en panne : l'incident est créé seul
                errors.append(f"search {assessed.item.url}: {exc}")
                match = None
            if match:
                report = report.model_copy(update={"incident_id": match})
            result = await deps.tools.call(
                "index_report", {"report": report.model_dump(mode="json")}
            )
        except Exception as exc:
            errors.append(f"index {assessed.item.url}: {exc}")
            continue
        indexed.append(result["incident_id"])
        if result.get("merged"):
            merged.append(result["incident_id"])
    return {"indexed": indexed, "merged": merged, "errors": errors}
