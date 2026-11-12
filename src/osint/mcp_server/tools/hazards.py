"""Outils fetch_quakes (USGS) et fetch_alerts (GDACS) : sources officielles géolocalisées."""

import json
from datetime import UTC, datetime
from typing import Any

from osint.http import Fetcher
from osint.models import EventType, RawItem, RawItems

USGS_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson"
GDACS_URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
GDACS_TYPES = {
    "EQ": EventType.SEISME,
    "FL": EventType.INONDATION,
    "WF": EventType.INCENDIE,
    "TC": EventType.TEMPETE,
    "DR": EventType.SECHERESSE,
    "VO": EventType.AUTRE,
}

BBox = tuple[float, float, float, float]


def in_bbox(lon: float, lat: float, bbox: BBox) -> bool:
    min_lon, min_lat, max_lon, max_lat = bbox
    return min_lon <= lon <= max_lon and min_lat <= lat <= max_lat


def _point(feature: dict[str, Any]) -> tuple[float, float] | None:
    geometry = feature.get("geometry") or {}
    if geometry.get("type") != "Point":
        return None
    lon, lat = geometry["coordinates"][:2]
    return lon, lat


def parse_usgs(data: dict[str, Any], bbox: BBox) -> list[RawItem]:
    items: list[RawItem] = []
    for feature in data.get("features", []):
        point = _point(feature)
        if point is None or not in_bbox(*point, bbox):
            continue
        lon, lat = point
        props = feature["properties"]
        items.append(
            RawItem(
                source_type="usgs",
                url=props["url"],
                title=props["title"],
                summary=f"Séisme de magnitude {props['mag']} — {props['place']}",
                published=datetime.fromtimestamp(props["time"] / 1000, UTC),
                lat=lat,
                lon=lon,
                place=props["place"],
                hint_event_type=EventType.SEISME,
            )
        )
    return items


def _is_current(props: dict[str, Any]) -> bool:
    # GDACS marque lui-même les événements en cours. Pas d'horloge ici : le rejeu reste stable.
    return str(props.get("iscurrent")).lower() == "true"


def parse_gdacs(data: dict[str, Any], bbox: BBox) -> list[RawItem]:
    items: list[RawItem] = []
    for feature in data.get("features", []):
        props = feature.get("properties", {})
        event_type = GDACS_TYPES.get(props.get("eventtype"))
        point = _point(feature)
        if event_type is None or point is None or not _is_current(props):
            continue
        if not in_bbox(*point, bbox):
            continue
        lon, lat = point
        from_date = props.get("fromdate")
        items.append(
            RawItem(
                source_type="gdacs",
                url=props["url"]["report"],
                title=props["name"],
                summary=props.get("htmldescription") or props.get("description", ""),
                published=datetime.fromisoformat(from_date).replace(tzinfo=UTC)
                if from_date
                else None,
                lat=lat,
                lon=lon,
                place=props.get("country"),
                hint_event_type=event_type,
            )
        )
    return items


def _json(body: bytes) -> dict[str, Any]:
    return json.loads(body) if body.strip() else {}


async def fetch_quakes(fetcher: Fetcher, bbox: BBox) -> RawItems:
    response = await fetcher.get(USGS_URL)
    return RawItems(items=parse_usgs(_json(response.body), bbox))


async def fetch_alerts(fetcher: Fetcher, bbox: BBox) -> RawItems:
    response = await fetcher.get(GDACS_URL, params={"eventlist": "EQ;TC;FL;VO;DR;WF"})
    return RawItems(items=parse_gdacs(_json(response.body), bbox))
