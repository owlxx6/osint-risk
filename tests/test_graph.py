from fakes import FakeGemini, FakeTools

from osint.agents.deps import Deps
from osint.agents.graph import build_graph
from osint.config import Settings
from osint.models import FusionResult, RiskAssessment

QUAKE = {
    "source_type": "usgs",
    "url": "https://usgs.example/1",
    "title": "M 4.6 - Morocco",
    "lat": 31.0,
    "lon": -8.0,
    "hint_event_type": "seisme",
}


def fusion(event_type: str, place: str) -> FusionResult:
    return FusionResult(
        relevant=True,
        event_type=event_type,
        location_name=place,
        country="Maroc",
        facts=[],
        image_used=False,
    )


def risk(title: str) -> RiskAssessment:
    return RiskAssessment(
        severity=2, confidence=0.6, title=title, summary_fr="s", justification="j"
    )


async def test_graph_runs_end_to_end_with_fakes() -> None:
    tools = FakeTools(
        {
            "fetch_feed": {
                "items": [
                    {"source_type": "rss", "url": "https://a/1", "title": "Inondations à Tétouan"},
                    {"source_type": "rss", "url": "https://a/2", "title": "Match amical"},
                ]
            },
            "fetch_quakes": {"items": [QUAKE]},
            "fetch_alerts": {"items": []},
            "geocode": {"found": True, "point": {"lat": 35.57, "lon": -5.37}},
            "search_reports": {"hits": []},
            "index_report": lambda args: {
                "incident_id": args["report"]["incident_id"],
                "created": True,
                "merged": False,
            },
        }
    )
    gemini = FakeGemini(
        json_results=[fusion("seisme", "Marrakech"), fusion("inondation", "Tétouan")],
        tool_results=[(risk("Séisme"), 1), (risk("Inondations"), 0)],
    )
    settings = Settings(_env_file=None, feeds="https://feed.example/rss")
    graph = build_graph(Deps(tools=tools, gemini=gemini, settings=settings))
    state = await graph.ainvoke({"run_id": "r1", "errors": []})
    assert len(state["raw_items"]) == 2
    assert len(state["indexed"]) == 2
    assert state["merged"] == []
    assert state["errors"] == []
