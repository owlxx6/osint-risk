from fakes import sample_report

from osint.mcp_server.tools.reports import knn_query, to_document


def test_to_document_converts_location_and_adds_embedding() -> None:
    doc = to_document(sample_report(), [0.1, 0.2])
    assert doc["location"] == {"lat": 35.57, "lon": -5.37}
    assert doc["embedding"] == [0.1, 0.2]
    assert doc["event_type"] == "inondation"


def test_to_document_drops_missing_location() -> None:
    report = sample_report().model_copy(update={"location": None, "geo_status": "unresolved"})
    assert "location" not in to_document(report, [0.1])


def test_knn_query_adds_geo_filter_only_with_coordinates() -> None:
    without = knn_query([0.1], lat=None, lon=None, radius_km=50, days=30, k=5)
    with_geo = knn_query([0.1], lat=35.5, lon=-5.3, radius_km=50, days=30, k=5)
    assert len(without["filter"]) == 1
    assert with_geo["filter"][1] == {
        "geo_distance": {"distance": "50km", "location": {"lat": 35.5, "lon": -5.3}}
    }
