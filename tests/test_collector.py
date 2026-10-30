from fakes import FakeGemini, FakeTools

from osint.agents.collector import collect, looks_like_hazard
from osint.agents.deps import Deps
from osint.config import Settings
from osint.models import RawItem

QUAKE = {
    "source_type": "usgs",
    "url": "https://usgs.example/1",
    "title": "M 4.6 - Morocco",
    "lat": 31.0,
    "lon": -8.0,
    "hint_event_type": "seisme",
}


def rss(title: str, url: str) -> dict:
    return {"source_type": "rss", "url": url, "title": title}


def deps_with(tools: FakeTools, **settings) -> Deps:
    return Deps(
        tools=tools,
        gemini=FakeGemini(),
        settings=Settings(_env_file=None, feeds="https://feed.example/rss", **settings),
    )


def test_keyword_filter_matches_word_start_only() -> None:
    assert looks_like_hazard(RawItem(source_type="rss", url="u", title="Inondations à Tétouan"))
    assert not looks_like_hazard(RawItem(source_type="rss", url="u", title="Une recrue au Raja"))


async def test_collect_filters_dedupes_and_puts_official_sources_first() -> None:
    tools = FakeTools(
        {
            "fetch_feed": {
                "items": [
                    rss("Inondations à Tétouan", "https://a/1"),
                    rss("Match amical", "https://a/2"),
                    rss("Inondations à Tétouan", "https://a/1"),
                ]
            },
            "fetch_quakes": {"items": [QUAKE]},
            "fetch_alerts": {"items": []},
        }
    )
    update = await collect({"run_id": "r"}, deps_with(tools))
    assert [item.url for item in update["raw_items"]] == ["https://usgs.example/1", "https://a/1"]
    assert update["errors"] == []


async def test_collect_records_source_failure_and_continues() -> None:
    tools = FakeTools(
        {
            "fetch_feed": RuntimeError("timeout"),
            "fetch_quakes": {"items": [QUAKE]},
            "fetch_alerts": {"items": []},
        }
    )
    update = await collect({"run_id": "r"}, deps_with(tools))
    assert len(update["raw_items"]) == 1
    assert "fetch_feed" in update["errors"][0]


async def test_collect_caps_items() -> None:
    tools = FakeTools(
        {
            "fetch_feed": {"items": [rss("Inondations à Tétouan", "https://a/1")]},
            "fetch_quakes": {"items": [QUAKE]},
            "fetch_alerts": {"items": []},
        }
    )
    update = await collect({"run_id": "r"}, deps_with(tools, max_items_per_run=1))
    assert [item.url for item in update["raw_items"]] == ["https://usgs.example/1"]
