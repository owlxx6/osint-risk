import httpx
import respx

from osint.config import Mode
from osint.http import Fetcher
from osint.mcp_server.tools.hazards import fetch_alerts, parse_gdacs, parse_usgs
from osint.models import EventType
from osint.replay import ReplayStore

BBOX = (-18.0, 19.0, 12.0, 38.0)

USGS = {
    "features": [
        {
            "geometry": {"type": "Point", "coordinates": [-8.39, 31.06, 18.5]},
            "properties": {
                "mag": 4.6,
                "place": "45 km SW of Marrakesh, Morocco",
                "time": 1792900000000,
                "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us1",
                "title": "M 4.6 - 45 km SW of Marrakesh, Morocco",
            },
        },
        {
            "geometry": {"type": "Point", "coordinates": [94.0, 32.37, 10]},
            "properties": {
                "mag": 5.8,
                "place": "209 km ENE of Nagqu, China",
                "time": 1792927557400,
                "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us2",
                "title": "M 5.8 - 209 km ENE of Nagqu, China",
            },
        },
    ]
}

GDACS = {
    "features": [
        {
            "geometry": {"type": "Point", "coordinates": [-5.37, 35.57]},
            "properties": {
                "eventtype": "FL",
                "name": "Flood in Morocco",
                "htmldescription": "Green flood alert in Morocco",
                "url": {"report": "https://www.gdacs.org/report.aspx?eventid=1"},
                "fromdate": "2026-10-20T00:00:00",
                "iscurrent": "true",
                "country": "Morocco",
            },
        },
        {
            "geometry": {"type": "Point", "coordinates": [123.8, 22.7]},
            "properties": {
                "eventtype": "TC",
                "name": "Tropical Cyclone CHAMPI-26",
                "url": {"report": "https://www.gdacs.org/report.aspx?eventid=2"},
                "fromdate": "2026-10-14T12:00:00",
                "iscurrent": "true",
                "country": "Philippines",
            },
        },
        {
            "geometry": {"type": "Point", "coordinates": [-5.0, 34.0]},
            "properties": {
                "eventtype": "XX",
                "name": "Unknown",
                "url": {"report": "https://www.gdacs.org/report.aspx?eventid=3"},
                "fromdate": "2026-10-20T00:00:00",
                "iscurrent": "true",
            },
        },
        {
            "geometry": {"type": "Point", "coordinates": [9.5, 36.8]},
            "properties": {
                "eventtype": "WF",
                "name": "Forest fires in Tunisia",
                "url": {"report": "https://www.gdacs.org/report.aspx?eventid=4"},
                "fromdate": "2026-07-21T00:00:00",
                "todate": "2026-07-29T00:00:00",
                "iscurrent": "false",
                "country": "Tunisia",
            },
        },
    ]
}


def test_parse_usgs_keeps_region_only() -> None:
    items = parse_usgs(USGS, BBOX)
    assert len(items) == 1
    quake = items[0]
    assert quake.source_type == "usgs"
    assert quake.hint_event_type is EventType.SEISME
    assert (quake.lat, quake.lon) == (31.06, -8.39)
    assert quake.published is not None and quake.published.tzinfo is not None


def test_parse_gdacs_maps_types_and_filters_region() -> None:
    items = parse_gdacs(GDACS, BBOX)
    assert len(items) == 1
    flood = items[0]
    assert flood.source_type == "gdacs"
    assert flood.hint_event_type is EventType.INONDATION
    assert flood.place == "Morocco"
    assert flood.published is not None and flood.published.year == 2026


def test_parse_gdacs_drops_finished_alerts() -> None:
    # L'incendie de Tunisie est dans la région mais terminé (iscurrent=false) : écarté.
    items = parse_gdacs(GDACS, BBOX)
    assert [item.url for item in items] == ["https://www.gdacs.org/report.aspx?eventid=1"]


@respx.mock
async def test_fetch_alerts_tolerates_empty_body(tmp_path) -> None:
    respx.get(host="www.gdacs.org", path="/gdacsapi/api/events/geteventlist/SEARCH").mock(
        return_value=httpx.Response(204)
    )
    fetcher = Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent")
    result = await fetch_alerts(fetcher, BBOX)
    await fetcher.aclose()
    assert result.items == []
