"""Doublures de test partagées."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from osint.config import Mode, Settings
from osint.http import Fetcher
from osint.llm.gemini import GeminiClient, GenRequest, GenResult, ToolSpec
from osint.mcp_server.server import ServerDeps
from osint.mcp_server.tools.geocode import Geocoder
from osint.models import (
    EventType,
    GeoPoint,
    IncidentReport,
    IndexResult,
    PipelineRun,
    RunResult,
    SearchResults,
    SourceRef,
)
from osint.ratelimit import RateLimiter
from osint.replay import ReplayStore


async def no_sleep(_: float) -> None:
    return None


class FakeBackend:
    """Backend Gemini scripté : renvoie (ou lève) les résultats dans l'ordre."""

    def __init__(self, results: list[GenResult | Exception] | None = None) -> None:
        self.results = list(results or [])
        self.requests: list[GenRequest] = []
        self.embed_calls: list[str] = []

    async def generate(self, request: GenRequest) -> GenResult:
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        self.embed_calls.append(text)
        return [round(0.01 * (i + 1), 2) for i in range(dim)]


class OfflineBackend:
    """Échoue à tout appel : prouve qu'un mode replay n'a pas touché le réseau."""

    async def generate(self, request: GenRequest) -> GenResult:
        raise AssertionError("appel réseau en mode replay")

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        raise AssertionError("appel réseau en mode replay")


def make_gemini(backend, root: Path, mode: Mode = Mode.LIVE, embed_dim: int = 4) -> GeminiClient:
    return GeminiClient(
        backend,
        ReplayStore(root, mode),
        model="test-model",
        embed_model="test-embed",
        embed_dim=embed_dim,
        limiter=RateLimiter(rpm=1_000_000),
        sleep=no_sleep,
    )


def sample_report(incident_id: str = "abc") -> IncidentReport:
    now = datetime(2026, 10, 24, 9, 0, tzinfo=UTC)
    return IncidentReport(
        incident_id=incident_id,
        event_type=EventType.INONDATION,
        severity=3,
        confidence=0.8,
        title="Inondations à Tétouan",
        summary_fr="De fortes pluies ont inondé plusieurs quartiers.",
        justification="Dégâts importants signalés.",
        location_name="Tétouan",
        country="Maroc",
        location=GeoPoint(lat=35.57, lon=-5.37, display_name="Tétouan"),
        geo_status="resolved",
        sources=[SourceRef(url="https://example.org/inondations-tetouan", source_type="rss")],
        first_seen=now,
        last_updated=now,
        run_id="r1",
    )


class FakeReports:
    """Remplace ReportStore : pas d'Elasticsearch dans les tests du serveur."""

    def __init__(self) -> None:
        self.indexed: list[IncidentReport] = []

    async def index_report(self, report: IncidentReport) -> IndexResult:
        self.indexed.append(report)
        return IndexResult(incident_id=report.incident_id, created=True)

    async def search_reports(
        self, text, lat=None, lon=None, radius_km=100.0, days=30, k=5, around=None
    ) -> SearchResults:
        return SearchResults(hits=[])


class FakeRuns:
    """Remplace RunStore : garde les bilans reçus."""

    def __init__(self) -> None:
        self.recorded: list[PipelineRun] = []

    async def record_run(self, run: PipelineRun) -> RunResult:
        self.recorded.append(run)
        return RunResult(run_id=run.run_id)


def make_server_deps(root: Path) -> ServerDeps:
    fetcher = Fetcher(ReplayStore(root, Mode.LIVE), "test-agent")
    return ServerDeps(
        settings=Settings(_env_file=None),
        fetcher=fetcher,
        geocoder=Geocoder(fetcher, limiter=None),
        reports=FakeReports(),
        runs=FakeRuns(),
    )


class FakeTools:
    """Remplace ToolClient. Réponse par outil : dict, exception, ou fonction des arguments."""

    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.spec_requests: list[list[str]] = []

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args or {}
        self.calls.append((name, args))
        response = self.responses[name]
        if callable(response):
            response = response(args)
        if isinstance(response, Exception):
            raise response
        return response

    async def tool_specs(self, names: list[str]) -> list[ToolSpec]:
        self.spec_requests.append(names)
        return [
            ToolSpec(name=n, description=n, parameters={"type": "object", "properties": {}})
            for n in names
        ]


class FakeGemini:
    """Remplace GeminiClient dans les tests d'agents : réponses en file."""

    def __init__(self, json_results: list | None = None, tool_results: list | None = None) -> None:
        self.json_results = list(json_results or [])
        self.tool_results = list(tool_results or [])
        self.json_requests: list[tuple[str, list]] = []
        self.tool_requests: list[tuple[str, list, list]] = []
        self.calls = 0

    async def generate_json(self, system, parts, schema):
        self.json_requests.append((system, parts))
        self.calls += 1
        result = self.json_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def run_with_tools(self, system, parts, tools, call_tool, schema, max_tool_calls=3):
        self.tool_requests.append((system, parts, tools))
        self.calls += 1
        result = self.tool_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
