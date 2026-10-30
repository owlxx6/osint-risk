import httpx
import respx

from osint.config import Mode
from osint.http import Fetcher
from osint.mcp_server.tools.geocode import Geocoder
from osint.replay import ReplayStore

NOMINATIM = {"host": "nominatim.openstreetmap.org", "path": "/search"}


@respx.mock
async def test_geocode_found_and_cached(tmp_path) -> None:
    route = respx.get(**NOMINATIM).mock(
        return_value=httpx.Response(
            200, json=[{"lat": "35.5785", "lon": "-5.3684", "display_name": "Tétouan, Maroc"}]
        )
    )
    geocoder = Geocoder(Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent"), limiter=None)
    first = await geocoder.geocode("Tétouan, Maroc")
    second = await geocoder.geocode("  tétouan, maroc ")
    assert first.found is True
    assert first.point is not None and first.point.lat == 35.5785
    assert second == first
    assert route.call_count == 1


@respx.mock
async def test_geocode_not_found(tmp_path) -> None:
    respx.get(**NOMINATIM).mock(return_value=httpx.Response(200, json=[]))
    geocoder = Geocoder(Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent"), limiter=None)
    result = await geocoder.geocode("Lieu imaginaire")
    assert result.found is False
    assert result.point is None
