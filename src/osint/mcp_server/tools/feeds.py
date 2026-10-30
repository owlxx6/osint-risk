"""Outil fetch_feed : articles d'un flux RSS."""

import calendar
import html
import re
from datetime import UTC, datetime
from typing import Any

import feedparser

from osint.http import Fetcher
from osint.models import RawItem, RawItems

MAX_SUMMARY_CHARS = 1000
# Pied de page ajouté par WordPress (Hespress) : sans valeur pour l'analyse.
WORDPRESS_FOOTER = re.compile(r"\s*The post .+? appeared first on .+$", re.DOTALL)


def _clean(summary_html: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", summary_html))
    text = re.sub(r"\s+", " ", text).strip()
    return WORDPRESS_FOOTER.sub("", text).strip()[:MAX_SUMMARY_CHARS]


def _published(entry: Any) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime.fromtimestamp(calendar.timegm(parsed), UTC) if parsed else None


def _image_url(entry: Any) -> str | None:
    for media in entry.get("media_content", []) + entry.get("media_thumbnail", []):
        if media.get("url"):
            return media["url"]
    for link in entry.get("links", []):
        if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image/"):
            return link.get("href")
    return None


def parse_feed(content: bytes) -> list[RawItem]:
    items: list[RawItem] = []
    for entry in feedparser.parse(content).entries:
        if not entry.get("link") or not entry.get("title"):
            continue
        items.append(
            RawItem(
                source_type="rss",
                url=entry["link"],
                title=entry["title"].strip(),
                summary=_clean(entry.get("summary", "")),
                published=_published(entry),
                image_url=_image_url(entry),
            )
        )
    return items


async def fetch_feed(fetcher: Fetcher, url: str) -> RawItems:
    response = await fetcher.get(url)
    return RawItems(items=parse_feed(response.body))
