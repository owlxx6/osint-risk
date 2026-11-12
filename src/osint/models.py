"""Données qui traversent une frontière : outils MCP, sorties Gemini, documents Elasticsearch."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class EventType(StrEnum):
    SEISME = "seisme"
    INONDATION = "inondation"
    INCENDIE = "incendie"
    TEMPETE = "tempete"
    SECHERESSE = "secheresse"
    GLISSEMENT = "glissement"
    AUTRE = "autre"


SourceType = Literal["rss", "usgs", "gdacs"]


class RawItem(BaseModel):
    """Élément brut renvoyé par un outil de source."""

    source_type: SourceType
    url: str
    title: str
    summary: str = ""
    published: datetime | None = None
    image_url: str | None = None
    lat: float | None = None
    lon: float | None = None
    place: str | None = None
    hint_event_type: EventType | None = None  # connu d'avance pour USGS et GDACS


class RawItems(BaseModel):
    items: list[RawItem]


class ImageData(BaseModel):
    mime_type: str
    data_b64: str


class GeoPoint(BaseModel):
    lat: float
    lon: float
    display_name: str = ""


class GeocodeResult(BaseModel):
    found: bool
    point: GeoPoint | None = None


class FusionResult(BaseModel):
    """Sortie structurée de l'agent Fusion (texte + image)."""

    relevant: bool = Field(
        description="Vrai seulement si l'élément décrit un aléa naturel réel, récent ou en cours"
    )
    event_type: EventType
    location_name: str = Field(description="Lieu le plus précis cité : ville, province ou région")
    country: str = Field(description="Pays concerné, en français")
    facts: list[str] = Field(
        description="Faits vérifiables cités par la source : bilan, dégâts, mesures. 5 au maximum"
    )
    image_used: bool = Field(description="Vrai si l'image apporte une information sur l'événement")


class RiskAssessment(BaseModel):
    """Sortie structurée de l'agent Risque."""

    severity: int = Field(ge=1, le=5, description="Gravité selon la grille de 1 à 5")
    confidence: float = Field(ge=0, le=1, description="Confiance de 0 à 1")
    title: str = Field(description="Titre court et factuel")
    summary_fr: str = Field(description="Résumé en 2 ou 3 phrases")
    justification: str = Field(description="Pourquoi ce niveau de gravité, en citant les faits")


class SourceRef(BaseModel):
    url: str
    source_type: SourceType
    published: datetime | None = None
    image_used: bool = False


class IncidentReport(BaseModel):
    incident_id: str
    event_type: EventType
    severity: int = Field(ge=1, le=5)
    confidence: float = Field(ge=0, le=1)
    title: str
    summary_fr: str
    justification: str
    location_name: str
    country: str
    location: GeoPoint | None = None
    geo_status: Literal["resolved", "unresolved"]
    sources: list[SourceRef]
    first_seen: datetime
    last_updated: datetime
    run_id: str


class SearchHit(BaseModel):
    incident_id: str
    event_type: EventType
    severity: int
    title: str
    location_name: str
    first_seen: datetime
    score: float


class SearchResults(BaseModel):
    hits: list[SearchHit]


class IndexResult(BaseModel):
    incident_id: str
    created: bool
    merged: bool = False  # vrai si une nouvelle source a rejoint un incident existant


RunMode = Literal["live", "record", "replay"]
RunStatus = Literal["ok", "partial", "failed"]


class PipelineRun(BaseModel):
    """Bilan d'une exécution du pipeline : une ligne de l'index pipeline_runs."""

    run_id: str
    mode: RunMode
    status: RunStatus  # ok, partial (des éléments en échec) ou failed (le graphe a planté)
    started_at: datetime
    duration_s: float
    collected: int = 0
    relevant: int = 0
    assessed: int = 0
    indexed: int = 0
    merged: int = 0
    errors: int = 0
    gemini_calls: int = 0
    error_messages: list[str] = Field(default_factory=list)


class RunResult(BaseModel):
    run_id: str
