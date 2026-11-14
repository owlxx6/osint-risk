from datetime import UTC, datetime, timedelta

from fakes import sample_report

from osint.mcp_server.tools.reports import knn_query, merge_reports, to_document
from osint.models import SourceRef


def test_to_document_converts_location_and_adds_embedding() -> None:
    doc = to_document(sample_report(), [0.1, 0.2])
    assert doc["location"] == {"lat": 35.57, "lon": -5.37}
    assert doc["embedding"] == [0.1, 0.2]
    assert doc["event_type"] == "inondation"
    assert doc["source_count"] == 1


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


def test_knn_query_time_window_is_not_rounded_to_the_day() -> None:
    query = knn_query([0.1], lat=None, lon=None, radius_km=50, days=2, k=5)
    assert query["filter"][0] == {"range": {"first_seen": {"gte": "now-2d"}}}


def test_knn_query_centres_the_window_on_a_given_date() -> None:
    query = knn_query(
        [0.1], lat=None, lon=None, radius_km=50, days=2, k=5, around="2026-11-12T13:32:50+00:00"
    )
    assert query["filter"][0] == {
        "range": {
            "first_seen": {
                "gte": "2026-11-12T13:32:50+00:00||-2d",
                "lte": "2026-11-12T13:32:50+00:00||+2d",
            }
        }
    }


def test_merge_adds_new_sources_without_duplicates() -> None:
    existing = sample_report("a")
    usgs = SourceRef(url="https://usgs/1", source_type="usgs")
    new = sample_report("b").model_copy(update={"sources": [existing.sources[0], usgs]})
    merged = merge_reports(existing, new)
    assert [source.url for source in merged.sources] == [
        "https://example.org/inondations-tetouan",
        "https://usgs/1",
    ]
    assert merged.incident_id == "a"


def test_merge_keeps_assessment_with_higher_confidence() -> None:
    existing = sample_report("a")
    new = sample_report("b").model_copy(
        update={"confidence": 0.95, "severity": 4, "title": "Crue majeure à Tétouan"}
    )
    merged = merge_reports(existing, new)
    assert (merged.title, merged.severity, merged.confidence) == ("Crue majeure à Tétouan", 4, 0.95)
    assert merged.incident_id == "a"


def test_merge_keeps_existing_assessment_on_tie() -> None:
    existing = sample_report("a")
    new = sample_report("b").model_copy(update={"title": "Autre titre", "severity": 5})
    merged = merge_reports(existing, new)
    assert (merged.title, merged.severity) == ("Inondations à Tétouan", 3)


def test_merge_widens_time_range_and_records_latest_run() -> None:
    existing = sample_report("a")
    earlier = existing.first_seen - timedelta(hours=3)
    later = existing.last_updated + timedelta(hours=1)
    new = sample_report("b").model_copy(
        update={"first_seen": earlier, "last_updated": later, "run_id": "r2"}
    )
    merged = merge_reports(existing, new)
    assert (merged.first_seen, merged.last_updated, merged.run_id) == (earlier, later, "r2")


def test_merge_treats_naive_dates_as_utc() -> None:
    new = sample_report("b").model_copy(update={"first_seen": datetime(2026, 10, 24, 6, 0)})
    merged = merge_reports(sample_report("a"), new)
    assert merged.first_seen == datetime(2026, 10, 24, 6, 0, tzinfo=UTC)


def test_merge_falls_back_to_the_other_location() -> None:
    existing = sample_report("a").model_copy(update={"location": None, "geo_status": "unresolved"})
    merged = merge_reports(existing, sample_report("b"))
    assert merged.location is not None
    assert merged.geo_status == "resolved"
