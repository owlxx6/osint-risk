"""Agent Risque : Gemini corrobore avec les outils MCP (3 appels au plus), puis note la gravité.

C'est l'agent qui décide lui-même de ses appels d'outils ; la boucle reste bornée pour que
le comportement soit prévisible.
"""

from typing import Any

from osint.agents.deps import Deps
from osint.agents.fusion import item_prompt
from osint.agents.state import AssessedItem, FusedItem, PipelineState
from osint.models import RiskAssessment

RISK_TOOLS = ["search_reports", "fetch_quakes", "fetch_alerts"]

# La grille de gravité est donnée telle quelle : la note doit être reproductible.
RISK_SYSTEM = """Tu évalues la gravité d'un aléa naturel au Maroc ou en Afrique du Nord.
Avant de décider, tu peux appeler des outils, 3 appels au maximum :
- search_reports : incidents déjà connus, proches par le sens et par la distance ;
- fetch_quakes : séismes récents mesurés par l'USGS dans la région ;
- fetch_alerts : alertes GDACS en cours dans la région.
Utilise-les pour corroborer ou nuancer, pas systématiquement.

Grille de gravité :
1 = signalé sans dégâts
2 = dégâts matériels limités
3 = dégâts importants ou blessés
4 = victimes ou déplacements de population
5 = catastrophe majeure

confidence : de 0 à 1, plus haute si plusieurs sources concordent ou si la source est officielle (USGS, GDACS).
title : titre court et factuel. summary_fr : 2 à 3 phrases. justification : pourquoi ce niveau, en citant les faits.
Réponds en français."""


def fused_prompt(fused: FusedItem) -> str:
    fusion = fused.fusion
    facts = "\n".join(f"- {fact}" for fact in fusion.facts) or "- aucun fait chiffré"
    lines = [
        item_prompt(fused.item),
        "",
        "Analyse de la fusion :",
        f"Type : {fusion.event_type.value}",
        f"Lieu : {fusion.location_name}, {fusion.country}",
        f"Faits :\n{facts}",
    ]
    if fused.item.lat is not None and fused.item.lon is not None:
        lines.append(f"Coordonnées de la source : {fused.item.lat}, {fused.item.lon}")
    return "\n".join(lines)


async def assess(state: PipelineState, deps: Deps) -> dict[str, Any]:
    pending = state.get("fused", [])
    if not pending:
        return {"assessed": [], "errors": []}
    try:
        specs = await deps.tools.tool_specs(RISK_TOOLS)
    except Exception as exc:
        return {"assessed": [], "errors": [f"risk tool_specs: {exc}"]}

    assessed: list[AssessedItem] = []
    errors: list[str] = []
    for fused in pending:
        try:
            risk, used = await deps.gemini.run_with_tools(
                RISK_SYSTEM,
                [{"text": fused_prompt(fused)}],
                specs,
                deps.tools.call,
                RiskAssessment,
                max_tool_calls=3,
            )
        except Exception as exc:
            errors.append(f"risk {fused.item.url}: {exc}")
            continue
        assessed.append(
            AssessedItem(item=fused.item, fusion=fused.fusion, risk=risk, tool_calls=used)
        )
    return {"assessed": assessed, "errors": errors}
