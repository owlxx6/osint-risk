import pytest
from pydantic import ValidationError

from osint.models import EventType, FusionResult, RiskAssessment


def test_risk_severity_bounds() -> None:
    with pytest.raises(ValidationError):
        RiskAssessment(severity=6, confidence=0.5, title="t", summary_fr="s", justification="j")


def test_fusion_parses_gemini_json() -> None:
    raw = (
        '{"relevant": true, "event_type": "inondation", "location_name": "Tétouan",'
        ' "country": "Maroc", "facts": ["routes coupées"], "image_used": true}'
    )
    result = FusionResult.model_validate_json(raw)
    assert result.event_type is EventType.INONDATION
    assert result.facts == ["routes coupées"]
