from osint.config import Mode, Settings


def test_defaults_without_env_file(monkeypatch) -> None:
    monkeypatch.delenv("OSINT_MODE", raising=False)
    monkeypatch.delenv("FEEDS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.osint_mode is Mode.REPLAY
    assert settings.bbox == (-18.0, 19.0, 12.0, 38.0)
    assert len(settings.feed_urls) == 3


def test_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("OSINT_MODE", "record")
    monkeypatch.setenv("FEEDS", "https://a.example/feed, https://b.example/feed")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    settings = Settings(_env_file=None)
    assert settings.osint_mode is Mode.RECORD
    assert settings.feed_urls == ["https://a.example/feed", "https://b.example/feed"]
    assert "secret-value" not in repr(settings)
