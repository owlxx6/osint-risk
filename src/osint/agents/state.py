"""État partagé du graphe : chaque agent lit l'étape précédente et ajoute la sienne."""

import hashlib
import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel

from osint.models import FusionResult, RawItem, RiskAssessment


def url_key(url: str) -> str:
    """Identifiant stable d'un élément : une même URL donne le même incident."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


class FusedItem(BaseModel):
    item: RawItem
    fusion: FusionResult


class AssessedItem(BaseModel):
    item: RawItem
    fusion: FusionResult
    risk: RiskAssessment
    tool_calls: int


class PipelineState(TypedDict, total=False):
    run_id: str
    raw_items: list[RawItem]
    fused: list[FusedItem]
    assessed: list[AssessedItem]
    indexed: list[str]
    merged: list[str]
    errors: Annotated[list[str], operator.add]  # chaque agent ajoute ses erreurs
