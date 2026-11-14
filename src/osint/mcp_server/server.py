"""Serveur MCP : seule porte des agents vers l'extérieur (sources, géocodage, Elasticsearch)."""

import asyncio
import logging
from dataclasses import dataclass

from elasticsearch import AsyncElasticsearch
from mcp.server.mcpserver import MCPServer

from osint.config import Mode, Settings, get_settings
from osint.http import Fetcher
from osint.llm.factory import build_gemini
from osint.log import setup_logging
from osint.mcp_server.tools import feeds, hazards, images
from osint.mcp_server.tools.geocode import Geocoder
from osint.mcp_server.tools.reports import ReportStore
from osint.mcp_server.tools.runs import RunStore
from osint.models import (
    GeocodeResult,
    ImageData,
    IncidentReport,
    IndexResult,
    PipelineRun,
    RawItems,
    RunResult,
    SearchResults,
)
from osint.ratelimit import RateLimiter
from osint.replay import ReplayStore

log = logging.getLogger(__name__)


@dataclass
class ServerDeps:
    settings: Settings
    fetcher: Fetcher
    geocoder: Geocoder
    reports: ReportStore
    runs: RunStore


def build_server(deps: ServerDeps) -> MCPServer:
    server = MCPServer(
        name="osint-risk",
        instructions=(
            "Outils OSINT : sources d'aléas naturels (Maroc, Afrique du Nord), "
            "géocodage, rapports d'incidents."
        ),
    )

    @server.tool()
    async def fetch_feed(url: str) -> RawItems:
        """Articles d'un flux RSS : titre, résumé, lien, date, URL de l'image."""
        return await feeds.fetch_feed(deps.fetcher, url)

    @server.tool()
    async def fetch_quakes() -> RawItems:
        """Séismes récents (USGS, magnitude 2.5 et plus, 7 derniers jours) dans la région surveillée."""
        return await hazards.fetch_quakes(deps.fetcher, deps.settings.bbox)

    @server.tool()
    async def fetch_alerts() -> RawItems:
        """Alertes catastrophes en cours (GDACS : inondations, incendies, tempêtes, sécheresses) dans la région surveillée."""
        return await hazards.fetch_alerts(deps.fetcher, deps.settings.bbox)

    @server.tool()
    async def fetch_image(url: str) -> ImageData:
        """Image téléchargée, réduite et encodée en JPEG base64."""
        return await images.fetch_image(deps.fetcher, url)

    @server.tool()
    async def geocode(place: str) -> GeocodeResult:
        """Coordonnées d'un lieu (OpenStreetMap). found=false si le lieu est introuvable."""
        return await deps.geocoder.geocode(place)

    @server.tool()
    async def search_reports(
        text: str,
        lat: float | None = None,
        lon: float | None = None,
        radius_km: float = 100.0,
        days: int = 30,
        around: str | None = None,
    ) -> SearchResults:
        """Incidents déjà connus, proches par le sens de `text` et, si lat et lon sont fournis, situés à moins de radius_km kilomètres. Fenêtre : les `days` derniers jours, ou `days` jours autour de la date `around` (ISO 8601) si elle est fournie."""
        return await deps.reports.search_reports(
            text, lat=lat, lon=lon, radius_km=radius_km, days=days, around=around
        )

    @server.tool()
    async def index_report(report: IncidentReport) -> IndexResult:
        """Crée ou met à jour un rapport d'incident."""
        return await deps.reports.index_report(report)

    @server.tool()
    async def record_run(run: PipelineRun) -> RunResult:
        """Enregistre le bilan d'une exécution du pipeline : volumes, échecs, appels Gemini, durée."""
        return await deps.runs.record_run(run)

    return server


async def serve(settings: Settings) -> None:
    store = ReplayStore(settings.replay_dir, settings.osint_mode)
    fetcher = Fetcher(store, settings.nominatim_user_agent)
    es = AsyncElasticsearch(
        settings.es_url,
        basic_auth=(settings.es_user, settings.es_password.get_secret_value()),
    )
    try:
        reports = ReportStore(es, settings.es_index, build_gemini(settings, store), store)
        await reports.ensure_index()  # Elasticsearch injoignable : arrêt immédiat
        runs = RunStore(es, settings.es_runs_index)
        await runs.ensure_index()
        # Nominatim : 1 requête par seconde. Inutile en replay, aucun appel réseau n'est fait.
        limiter = None if settings.osint_mode is Mode.REPLAY else RateLimiter(rpm=60)
        deps = ServerDeps(settings, fetcher, Geocoder(fetcher, limiter), reports, runs)
        server = build_server(deps)
        log.info(
            "mcp_server_started",
            extra={"fields": {"mode": settings.osint_mode.value, "port": settings.mcp_port}},
        )
        await server.run_streamable_http_async(host=settings.mcp_host, port=settings.mcp_port)
    finally:
        await fetcher.aclose()
        await es.close()


def main() -> None:
    setup_logging()
    asyncio.run(serve(get_settings()))
