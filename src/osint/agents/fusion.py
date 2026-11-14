"""Agent Fusion : Gemini lit le texte et l'image dans un même appel et extrait les faits."""

from typing import Any

from osint.agents.deps import Deps
from osint.agents.state import FusedItem, PipelineState
from osint.llm.gemini import Part
from osint.models import FusionResult, RawItem

# Consigne : filtrer le hors-sujet sans rien inventer. Le schéma FusionResult fixe la forme.
FUSION_SYSTEM = """Tu es analyste OSINT spécialisé dans les aléas naturels au Maroc et en Afrique du Nord.
On te donne un élément d'information : un texte, parfois une image.
Détermine s'il décrit un aléa naturel réel, récent ou en cours : séisme, inondation, incendie de forêt, tempête, sécheresse, glissement de terrain.
Ne sont pas pertinents : le sport, la politique, une métaphore, un événement purement humain (accident, incendie d'un bâtiment).
N'invente aucun fait : n'extrais que ce que le texte ou l'image montrent. Réponds en français."""


def item_prompt(item: RawItem) -> str:
    lines = [f"Source : {item.source_type}", f"Titre : {item.title}"]
    if item.summary:
        lines.append(f"Résumé : {item.summary}")
    if item.place:
        lines.append(f"Lieu indiqué par la source : {item.place}")
    if item.published:
        lines.append(f"Date : {item.published.isoformat()}")
    if item.hint_event_type:
        lines.append(f"Type indiqué par la source : {item.hint_event_type.value}")
    return "\n".join(lines)


async def _image_part(item: RawItem, deps: Deps, errors: list[str]) -> Part | None:
    if not item.image_url or not deps.settings.fusion_images:
        return None
    try:
        image = await deps.tools.call("fetch_image", {"url": item.image_url})
    except Exception as exc:  # pas d'image : la fusion se fait sur le texte seul
        errors.append(f"fusion image {item.url}: {exc}")
        return None
    return {
        "image": {
            "mime_type": image["mime_type"],
            "data_b64": image["data_b64"],
            "source_url": item.image_url,
        }
    }


async def fuse(state: PipelineState, deps: Deps) -> dict[str, Any]:
    fused: list[FusedItem] = []
    errors: list[str] = []
    for item in state.get("raw_items", []):
        parts: list[Part] = [{"text": item_prompt(item)}]
        image = await _image_part(item, deps, errors)
        if image is not None:
            parts.append(image)
        try:
            result = await deps.gemini.generate_json(FUSION_SYSTEM, parts, FusionResult)
        except Exception as exc:
            errors.append(f"fusion {item.url}: {exc}")
            continue
        if image is None:
            result = result.model_copy(update={"image_used": False})
        if result.relevant:
            fused.append(FusedItem(item=item, fusion=result))
    return {"fused": fused, "errors": errors}
