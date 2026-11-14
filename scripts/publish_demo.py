"""Produit data/demo/, la version publiable des enregistrements de data/replay/.

Ce qui part tel quel : réponses Gemini, embeddings, résultats de recherche, réponses JSON des
sources officielles (USGS, GDACS) et du géocodage (OpenStreetMap).
Ce qui est réduit : chaque flux RSS est réécrit avec, par article, le titre, le lien, la date, le
chapô fourni par le flux et l'adresse de l'image. Le corps des articles disparaît.
Ce qui est retiré : les images de presse.

Le rejeu doit rester identique : le script vérifie que chaque flux réduit redonne exactement les
mêmes articles que l'original, et s'arrête sinon.

Usage : uv run python scripts/publish_demo.py [--source data/replay] [--target data/demo]
"""

import argparse
import base64
import json
import shutil
import sys
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from osint.mcp_server.tools.feeds import parse_feed
from osint.models import RawItem

COPIED_AS_IS = ("gemini", "embed", "search")


def minimal_feed(items: list[RawItem]) -> bytes:
    """Flux RSS 2.0 réduit à ce que lit parse_feed."""
    entries = []
    for item in items:
        fields = [
            f"<title>{escape(item.title)}</title>",
            f"<link>{escape(item.url)}</link>",
            f"<description>{escape(item.summary)}</description>",
        ]
        if item.published:
            fields.append(f"<pubDate>{format_datetime(item.published)}</pubDate>")
        if item.image_url:
            fields.append(f'<media:content url="{escape(item.image_url, {chr(34): "&quot;"})}"/>')
        entries.append("<item>" + "".join(fields) + "</item>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>'
        "<title>Extrait de flux (titres, liens, chapôs)</title>"
        + "".join(entries)
        + "</channel></rss>"
    ).encode()


def publish_http(source: Path, target: Path) -> dict[str, int]:
    counts = {"json": 0, "rss": 0, "image": 0}
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        content_type = record["content_type"].split(";")[0].strip()
        if content_type.startswith("image/"):
            counts["image"] += 1
            continue
        if "xml" in content_type:
            original = parse_feed(base64.b64decode(record["body_b64"]))
            reduced_body = minimal_feed(original)
            if parse_feed(reduced_body) != original:
                sys.exit(f"flux {path.name} : la version réduite ne redonne pas les mêmes articles")
            record = {**record, "body_b64": base64.b64encode(reduced_body).decode()}
            counts["rss"] += 1
        else:
            counts["json"] += 1
        (target / path.name).write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=Path("data/replay"))
    parser.add_argument("--target", type=Path, default=Path("data/demo"))
    args = parser.parse_args()

    if not args.source.is_dir():
        sys.exit(f"{args.source} introuvable : lancer d'abord un enregistrement (make record)")
    if args.target.exists():
        shutil.rmtree(args.target)  # la démo est entièrement régénérée à chaque publication
    for namespace in COPIED_AS_IS:
        if (args.source / namespace).is_dir():
            shutil.copytree(args.source / namespace, args.target / namespace)
    counts = publish_http(args.source / "http", args.target / "http")
    print(
        f"{args.target} : {counts['rss']} flux réduits, {counts['json']} réponses JSON gardées, "
        f"{counts['image']} images retirées"
    )


if __name__ == "__main__":
    main()
