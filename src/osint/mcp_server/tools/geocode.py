"""Outil geocode : lieu texte → coordonnées, via Nominatim (OpenStreetMap)."""

import json

from osint.http import Fetcher
from osint.models import GeocodeResult, GeoPoint
from osint.ratelimit import RateLimiter

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


class Geocoder:
    """Politique d'usage Nominatim : une requête par seconde au plus, résultats en cache."""

    def __init__(self, fetcher: Fetcher, limiter: RateLimiter | None) -> None:
        self._fetcher = fetcher
        self._limiter = limiter
        self._cache: dict[str, GeocodeResult] = {}

    async def geocode(self, place: str) -> GeocodeResult:
        key = place.strip().lower()
        if key in self._cache:
            return self._cache[key]
        if self._limiter is not None:
            await self._limiter.wait()
        response = await self._fetcher.get(
            NOMINATIM_URL, params={"q": place.strip(), "format": "jsonv2", "limit": "1"}
        )
        matches = json.loads(response.body)
        if matches:
            best = matches[0]
            point = GeoPoint(
                lat=float(best["lat"]),
                lon=float(best["lon"]),
                display_name=best.get("display_name", ""),
            )
            result = GeocodeResult(found=True, point=point)
        else:
            result = GeocodeResult(found=False)
        self._cache[key] = result
        return result
