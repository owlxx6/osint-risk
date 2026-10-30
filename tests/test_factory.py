import pytest

from osint.config import Mode, Settings
from osint.llm.factory import build_gemini
from osint.replay import ReplayStore


def test_replay_mode_needs_no_api_key(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = Settings(_env_file=None, osint_mode="replay")
    client = build_gemini(settings, ReplayStore(tmp_path, Mode.REPLAY))
    assert client.model == settings.gemini_model


def test_live_mode_without_key_fails_clearly(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = Settings(_env_file=None, osint_mode="live")
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        build_gemini(settings, ReplayStore(tmp_path, Mode.LIVE))
