import base64
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

from osint.mcp_server.tools.feeds import parse_feed

FEED = (Path(__file__).parent / "fixtures" / "feed_sample.xml").read_bytes()
SCRIPT = Path(__file__).parents[1] / "scripts" / "publish_demo.py"


def load_script():
    spec = importlib.util.spec_from_file_location("publish_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(content_type: str, body: bytes) -> str:
    payload = {
        "status": 200,
        "content_type": content_type,
        "body_b64": base64.b64encode(body).decode(),
    }
    return json.dumps(payload)


def test_minimal_feed_gives_back_the_same_items() -> None:
    publish = load_script()
    items = parse_feed(FEED)
    assert parse_feed(publish.minimal_feed(items)) == items


def test_minimal_feed_escapes_markup_in_titles() -> None:
    publish = load_script()
    items = parse_feed(FEED)
    tricky = [
        items[0].model_copy(
            update={
                "title": 'Crue & "alerte" <rouge>',
                "published": datetime(2026, 11, 1, tzinfo=UTC),
            }
        )
    ]
    assert parse_feed(publish.minimal_feed(tricky))[0].title == 'Crue & "alerte" <rouge>'


def test_publish_http_drops_images_and_article_bodies(tmp_path) -> None:
    publish = load_script()
    source, target = tmp_path / "http", tmp_path / "out"
    source.mkdir()
    (source / "feed.json").write_text(record("application/rss+xml", FEED), encoding="utf-8")
    (source / "img.json").write_text(record("image/jpeg", b"\xff\xd8"), encoding="utf-8")
    (source / "usgs.json").write_text(
        record("application/json", b'{"features": []}'), encoding="utf-8"
    )

    counts = publish.publish_http(source, target)

    assert counts == {"json": 1, "rss": 1, "image": 1}
    assert sorted(p.name for p in target.iterdir()) == ["feed.json", "usgs.json"]
    reduced = base64.b64decode(
        json.loads((target / "feed.json").read_text(encoding="utf-8"))["body_b64"]
    )
    assert parse_feed(reduced) == parse_feed(FEED)
    assert len(reduced) < len(FEED)
