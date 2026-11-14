from fakes import FakeGemini, FakeTools

from osint.agents.deps import Deps
from osint.agents.indexer import index
from osint.agents.state import AssessedItem, url_key
from osint.config import Settings
from osint.models import FusionResult, RawItem, RiskAssessment

FUSION = FusionResult(
    relevant=True,
    event_type="inondation",
    location_name="Tétouan",
    country="Maroc",
    facts=[],
    image_used=False,
)
RISK = RiskAssessment(severity=3, confidence=0.7, title="t", summary_fr="s", justification="j")
NO_HITS = {"hits": []}
USGS_ITEM = RawItem(source_type="usgs", url="https://usgs/1", title="M 4.6", lat=31.0, lon=-8.0)


def assessed(item: RawItem) -> AssessedItem:
    return AssessedItem(item=item, fusion=FUSION, risk=RISK, tool_calls=0)


def echo_index(args: dict) -> dict:
    return {"incident_id": args["report"]["incident_id"], "created": True, "merged": False}


def merged_index(args: dict) -> dict:
    return {"incident_id": args["report"]["incident_id"], "created": False, "merged": True}


def hit(incident_id: str, event_type: str = "inondation", score: float = 0.95) -> dict:
    return {
        "incident_id": incident_id,
        "event_type": event_type,
        "severity": 3,
        "title": "Inondations à Tétouan",
        "location_name": "Tétouan",
        "first_seen": "2026-10-24T09:00:00Z",
        "score": score,
    }


def deps(tools: FakeTools) -> Deps:
    return Deps(tools=tools, gemini=FakeGemini(), settings=Settings(_env_file=None))


async def run_index(tools: FakeTools, item: RawItem = USGS_ITEM) -> dict:
    return await index({"run_id": "r1", "assessed": [assessed(item)]}, deps(tools))


def indexed_report(tools: FakeTools) -> dict:
    name, args = tools.calls[-1]
    assert name == "index_report"
    return args["report"]


async def test_index_uses_source_coordinates_without_geocoding() -> None:
    tools = FakeTools({"search_reports": NO_HITS, "index_report": echo_index})
    update = await run_index(tools)
    assert update["indexed"] == [url_key("https://usgs/1")]
    report = indexed_report(tools)
    assert report["location"]["lat"] == 31.0
    assert report["geo_status"] == "resolved"
    assert report["run_id"] == "r1"
    assert all(call[0] != "geocode" for call in tools.calls)


async def test_index_geocodes_rss_items() -> None:
    item = RawItem(source_type="rss", url="https://a/1", title="Inondations à Tétouan")
    point = {"lat": 35.57, "lon": -5.37, "display_name": "Tétouan"}
    tools = FakeTools(
        {
            "geocode": {"found": True, "point": point},
            "search_reports": NO_HITS,
            "index_report": echo_index,
        }
    )
    await run_index(tools, item)
    assert tools.calls[0] == ("geocode", {"place": "Tétouan, Maroc"})
    assert indexed_report(tools)["location"]["lon"] == -5.37


async def test_index_marks_unresolved_when_place_not_found() -> None:
    item = RawItem(source_type="rss", url="https://a/1", title="Inondations")
    tools = FakeTools({"geocode": {"found": False}, "index_report": echo_index})
    await run_index(tools, item)
    report = indexed_report(tools)
    assert report["geo_status"] == "unresolved"
    assert report["location"] is None


async def test_index_records_failure() -> None:
    tools = FakeTools({"search_reports": NO_HITS, "index_report": RuntimeError("ES down")})
    update = await run_index(tools)
    assert update["indexed"] == []
    assert "ES down" in update["errors"][0]


async def test_index_merges_into_matching_incident() -> None:
    tools = FakeTools({"search_reports": {"hits": [hit("known")]}, "index_report": merged_index})
    update = await run_index(tools)
    name, args = tools.calls[0]
    assert name == "search_reports"
    assert (args["lat"], args["lon"], args["radius_km"], args["days"]) == (31.0, -8.0, 50.0, 2)
    assert args["around"] == indexed_report(tools)["first_seen"].replace("Z", "+00:00")
    assert indexed_report(tools)["incident_id"] == "known"
    assert update["indexed"] == ["known"]
    assert update["merged"] == ["known"]


async def test_index_picks_best_scoring_match() -> None:
    hits = [hit("b", score=0.92), hit("a", score=0.97)]
    tools = FakeTools({"search_reports": {"hits": hits}, "index_report": merged_index})
    await run_index(tools)
    assert indexed_report(tools)["incident_id"] == "a"


async def test_index_ignores_other_event_type() -> None:
    hits = [hit("known", event_type="seisme")]
    tools = FakeTools({"search_reports": {"hits": hits}, "index_report": echo_index})
    update = await run_index(tools)
    assert indexed_report(tools)["incident_id"] == url_key("https://usgs/1")
    assert update["merged"] == []


async def test_index_ignores_weak_match() -> None:
    tools = FakeTools(
        {"search_reports": {"hits": [hit("known", score=0.5)]}, "index_report": echo_index}
    )
    await run_index(tools)
    assert indexed_report(tools)["incident_id"] == url_key("https://usgs/1")


async def test_index_skips_search_without_location() -> None:
    item = RawItem(source_type="rss", url="https://a/1", title="Inondations")
    tools = FakeTools({"geocode": {"found": False}, "index_report": echo_index})
    await run_index(tools, item)
    assert all(call[0] != "search_reports" for call in tools.calls)


async def test_index_creates_incident_alone_when_search_fails() -> None:
    tools = FakeTools({"search_reports": RuntimeError("search down"), "index_report": echo_index})
    update = await run_index(tools)
    assert update["indexed"] == [url_key("https://usgs/1")]
    assert "search down" in update["errors"][0]
