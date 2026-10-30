"""Agent Collecteur : interroge les sources via MCP, filtre la presse, dédoublonne."""

import re
from typing import Any

from osint.agents.deps import Deps
from osint.agents.state import PipelineState, url_key
from osint.models import RawItem

# Pré-filtre des articles de presse : évite d'envoyer à Gemini le sport ou la politique.
# Ancré en début de mot : « crue » ne doit pas reconnaître « recrue ».
HAZARD_PATTERN = re.compile(
    r"\b(?:séisme|seisme|tremblement de terre|secousse|inondation|crue|pluies torrentielles|"
    r"intempérie|incendie|feu de forêt|feux de forêt|tempête|orage|sécheresse|"
    r"glissement de terrain|earthquake|quake|flood|wildfire|forest fire|storm|drought|"
    r"landslide|heavy rain)",
    re.IGNORECASE,
)


def looks_like_hazard(item: RawItem) -> bool:
    return bool(HAZARD_PATTERN.search(f"{item.title} {item.summary}"))


async def _items(deps: Deps, tool: str, args: dict[str, Any], errors: list[str]) -> list[RawItem]:
    try:
        data = await deps.tools.call(tool, args)
    except Exception as exc:  # une source en panne n'arrête pas les autres
        errors.append(f"collect {tool} {args}: {exc}")
        return []
    return [RawItem.model_validate(raw) for raw in data.get("items", [])]


async def collect(state: PipelineState, deps: Deps) -> dict[str, Any]:
    errors: list[str] = []
    # Sources officielles d'abord : elles passent avant la presse si le plafond est atteint.
    items = await _items(deps, "fetch_quakes", {}, errors)
    items += await _items(deps, "fetch_alerts", {}, errors)
    for url in deps.settings.feed_urls:
        feed_items = await _items(deps, "fetch_feed", {"url": url}, errors)
        items += [item for item in feed_items if looks_like_hazard(item)]

    seen: set[str] = set()
    unique: list[RawItem] = []
    for item in items:
        key = url_key(item.url)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return {"raw_items": unique[: deps.settings.max_items_per_run], "errors": errors}
