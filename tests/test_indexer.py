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


def assessed(item: RawItem) -> AssessedItem:
    return AssessedItem(item=item, fusion=FUSION, risk=RISK, tool_calls=0)


def echo_index(args: dict) -> dict:
    return {"incident_id": args["report"]["incident_id"], "created": True}


def deps(tools: FakeTools) -> Deps:
    return Deps(tools=tools, gemini=FakeGemini(), settings=Settings(_env_file=None))


async def test_index_uses_source_coordinates_without_geocoding() -> None:
    item = RawItem(source_type="usgs", url="https://usgs/1", title="M 4.6", lat=31.0, lon=-8.0)
    tools = FakeTools({"index_report": echo_index})
    update = await index({"run_id": "r1", "assessed": [assessed(item)]}, deps(tools))
    assert update["indexed"] == [url_key("https://usgs/1")]
    name, args = tools.calls[-1]
    assert name == "index_report"
    report = args["report"]
    assert report["location"]["lat"] == 31.0
    assert report["geo_status"] == "resolved"
    assert report["run_id"] == "r1"
    assert all(call[0] != "geocode" for call in tools.calls)


async def test_index_geocodes_rss_items() -> None:
    item = RawItem(source_type="rss", url="https://a/1", title="Inondations à Tétouan")
    point = {"lat": 35.57, "lon": -5.37, "display_name": "Tétouan"}
    tools = FakeTools({"geocode": {"found": True, "point": point}, "index_report": echo_index})
    await index({"run_id": "r1", "assessed": [assessed(item)]}, deps(tools))
    assert tools.calls[0] == ("geocode", {"place": "Tétouan, Maroc"})
    assert tools.calls[1][1]["report"]["location"]["lon"] == -5.37


async def test_index_marks_unresolved_when_place_not_found() -> None:
    item = RawItem(source_type="rss", url="https://a/1", title="Inondations")
    tools = FakeTools({"geocode": {"found": False}, "index_report": echo_index})
    await index({"run_id": "r1", "assessed": [assessed(item)]}, deps(tools))
    report = tools.calls[-1][1]["report"]
    assert report["geo_status"] == "unresolved"
    assert report["location"] is None


async def test_index_records_failure() -> None:
    item = RawItem(source_type="usgs", url="https://usgs/1", title="M 4.6", lat=31.0, lon=-8.0)
    tools = FakeTools({"index_report": RuntimeError("ES down")})
    update = await index({"run_id": "r1", "assessed": [assessed(item)]}, deps(tools))
    assert update["indexed"] == []
    assert "ES down" in update["errors"][0]
