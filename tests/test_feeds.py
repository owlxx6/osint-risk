from datetime import UTC, datetime
from pathlib import Path

from osint.mcp_server.tools.feeds import parse_feed

FIXTURE = (Path(__file__).parent / "fixtures" / "feed_sample.xml").read_bytes()


def test_parse_feed_extracts_items_with_image_and_clean_summary() -> None:
    items = parse_feed(FIXTURE)
    assert [i.url for i in items] == [
        "https://example.org/inondations-tetouan",
        "https://example.org/match",
    ]
    first = items[0]
    assert first.source_type == "rss"
    assert first.image_url == "https://example.org/img/tetouan.jpg"
    assert (
        first.summary == "De fortes pluies ont provoqué des inondations & des coupures de routes."
    )
    assert first.published == datetime(2026, 10, 24, 8, 30, tzinfo=UTC)
    assert items[1].image_url is None


def test_parse_feed_strips_wordpress_footer() -> None:
    xml = (
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title><item>'
        b"<title>Orage</title><link>https://x/1</link><description><![CDATA["
        b'<p>Un orage violent.</p><p>The post <a href="https://x/1">Orage</a>'
        b" appeared first on Hespress.</p>]]></description></item></channel></rss>"
    )
    assert parse_feed(xml)[0].summary == "Un orage violent."
