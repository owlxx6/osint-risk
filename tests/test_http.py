import httpx
import pytest
import respx

from osint.config import Mode
from osint.http import Fetcher
from osint.replay import ReplayStore

URL = "https://example.org/feed"


@respx.mock
async def test_live_get_returns_body_without_recording(tmp_path) -> None:
    respx.get(URL).mock(
        return_value=httpx.Response(
            200, content=b"<rss/>", headers={"content-type": "application/rss+xml"}
        )
    )
    fetcher = Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent")
    response = await fetcher.get(URL)
    await fetcher.aclose()
    assert response.body == b"<rss/>"
    assert response.content_type == "application/rss+xml"
    assert list(tmp_path.iterdir()) == []


async def test_record_then_replay_offline(tmp_path) -> None:
    with respx.mock:
        respx.get(URL).mock(return_value=httpx.Response(200, content=b"<rss/>"))
        recorder = Fetcher(ReplayStore(tmp_path, Mode.RECORD), "test-agent")
        await recorder.get(URL)
        await recorder.aclose()
    with respx.mock:  # aucune route : tout appel réseau échouerait
        player = Fetcher(ReplayStore(tmp_path, Mode.REPLAY), "test-agent")
        response = await player.get(URL)
        await player.aclose()
    assert response.body == b"<rss/>"


@respx.mock
async def test_http_error_raises(tmp_path) -> None:
    respx.get(URL).mock(return_value=httpx.Response(503))
    fetcher = Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent")
    with pytest.raises(httpx.HTTPStatusError):
        await fetcher.get(URL)
    await fetcher.aclose()


@respx.mock
async def test_sends_user_agent(tmp_path) -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(200, content=b""))
    fetcher = Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent")
    await fetcher.get(URL)
    await fetcher.aclose()
    assert route.calls.last.request.headers["user-agent"] == "test-agent"
