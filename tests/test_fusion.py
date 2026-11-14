from fakes import FakeGemini, FakeTools

from osint.agents.deps import Deps
from osint.agents.fusion import fuse
from osint.config import Settings
from osint.llm.gemini import LLMError
from osint.models import FusionResult, RawItem

ITEM = RawItem(
    source_type="rss",
    url="https://a/1",
    title="Inondations à Tétouan",
    image_url="https://a/img.jpg",
)


def fusion(relevant: bool = True, image_used: bool = True) -> FusionResult:
    return FusionResult(
        relevant=relevant,
        event_type="inondation",
        location_name="Tétouan",
        country="Maroc",
        facts=["routes coupées"],
        image_used=image_used,
    )


def deps(tools: FakeTools, gemini: FakeGemini) -> Deps:
    return Deps(tools=tools, gemini=gemini, settings=Settings(_env_file=None))


async def test_fuse_sends_image_and_keeps_relevant() -> None:
    tools = FakeTools({"fetch_image": {"mime_type": "image/jpeg", "data_b64": "AAAA"}})
    gemini = FakeGemini(json_results=[fusion()])
    update = await fuse({"raw_items": [ITEM]}, deps(tools, gemini))
    assert len(update["fused"]) == 1
    _, parts = gemini.json_requests[0]
    assert "Inondations à Tétouan" in parts[0]["text"]
    assert parts[1] == {
        "image": {"mime_type": "image/jpeg", "data_b64": "AAAA", "source_url": "https://a/img.jpg"}
    }


async def test_fuse_drops_irrelevant() -> None:
    tools = FakeTools({"fetch_image": {"mime_type": "image/jpeg", "data_b64": "AAAA"}})
    gemini = FakeGemini(json_results=[fusion(relevant=False)])
    update = await fuse({"raw_items": [ITEM]}, deps(tools, gemini))
    assert update["fused"] == []
    assert update["errors"] == []


async def test_fuse_falls_back_to_text_when_image_fails() -> None:
    tools = FakeTools({"fetch_image": RuntimeError("404")})
    gemini = FakeGemini(json_results=[fusion(image_used=True)])
    update = await fuse({"raw_items": [ITEM]}, deps(tools, gemini))
    assert update["fused"][0].fusion.image_used is False
    _, parts = gemini.json_requests[0]
    assert len(parts) == 1
    assert "image" in update["errors"][0]


async def test_fuse_skips_images_when_disabled() -> None:
    tools = FakeTools({})
    gemini = FakeGemini(json_results=[fusion(image_used=True)])
    settings = Settings(_env_file=None, fusion_images=False)
    update = await fuse({"raw_items": [ITEM]}, Deps(tools=tools, gemini=gemini, settings=settings))
    assert tools.calls == []
    assert [list(part) for part in gemini.json_requests[0][1]] == [["text"]]
    assert update["fused"][0].fusion.image_used is False


async def test_fuse_records_llm_failure() -> None:
    tools = FakeTools({"fetch_image": {"mime_type": "image/jpeg", "data_b64": "AAAA"}})
    gemini = FakeGemini(json_results=[LLMError("quota")])
    update = await fuse({"raw_items": [ITEM]}, deps(tools, gemini))
    assert update["fused"] == []
    assert "quota" in update["errors"][0]
