from fakes import FakeGemini, FakeTools

from osint.agents.deps import Deps
from osint.agents.risk import RISK_TOOLS, assess
from osint.agents.state import FusedItem
from osint.config import Settings
from osint.llm.gemini import LLMError
from osint.models import FusionResult, RawItem, RiskAssessment

FUSED = FusedItem(
    item=RawItem(source_type="rss", url="https://a/1", title="Inondations à Tétouan"),
    fusion=FusionResult(
        relevant=True,
        event_type="inondation",
        location_name="Tétouan",
        country="Maroc",
        facts=["routes coupées"],
        image_used=False,
    ),
)
RISK = RiskAssessment(
    severity=3,
    confidence=0.7,
    title="Inondations à Tétouan",
    summary_fr="Plusieurs quartiers inondés.",
    justification="Dégâts importants, pas de victime signalée.",
)


def deps(tools: FakeTools, gemini: FakeGemini) -> Deps:
    return Deps(tools=tools, gemini=gemini, settings=Settings(_env_file=None))


async def test_assess_uses_risk_tools_and_returns_assessment() -> None:
    gemini = FakeGemini(tool_results=[(RISK, 2)])
    update = await assess({"fused": [FUSED]}, deps(FakeTools({}), gemini))
    assessed = update["assessed"][0]
    assert assessed.risk.severity == 3
    assert assessed.tool_calls == 2
    _, parts, tools = gemini.tool_requests[0]
    assert [tool.name for tool in tools] == RISK_TOOLS
    assert "Tétouan" in parts[0]["text"]
    assert "routes coupées" in parts[0]["text"]


async def test_assess_skips_tool_listing_when_nothing_to_assess() -> None:
    tools = FakeTools({})
    update = await assess({"fused": []}, deps(tools, FakeGemini()))
    assert update == {"assessed": [], "errors": []}
    assert tools.spec_requests == []


async def test_assess_records_failure() -> None:
    gemini = FakeGemini(tool_results=[LLMError("quota")])
    update = await assess({"fused": [FUSED]}, deps(FakeTools({}), gemini))
    assert update["assessed"] == []
    assert "quota" in update["errors"][0]
