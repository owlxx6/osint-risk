"""Configuration : tout vient des variables d'environnement (ou du fichier .env local)."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Mode(StrEnum):
    LIVE = "live"
    RECORD = "record"
    REPLAY = "replay"


DEFAULT_FEEDS = (
    "https://fr.hespress.com/feed,"
    "https://en.hespress.com/feed,"
    "https://www.yabiladi.com/rss/news.xml,"
    "https://www.tsa-algerie.com/feed/"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    osint_mode: Mode = Mode.REPLAY

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    gemini_rpm: int = 10

    es_url: str = "http://localhost:9200"
    es_user: str = "elastic"
    es_password: SecretStr = SecretStr("")
    es_index: str = "incidents"
    es_runs_index: str = "pipeline_runs"

    mcp_url: str = "http://localhost:8000/mcp"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8000

    feeds: str = DEFAULT_FEEDS
    # Maroc et Afrique du Nord : min_lon, min_lat, max_lon, max_lat
    region_bbox: str = "-18,19,12,38"
    nominatim_user_agent: str = "osint-risk-demo/0.1"
    replay_dir: Path = Path("data/replay")
    max_items_per_run: int = 20
    # Faux : l'agent Fusion n'envoie que le texte. Sert aux données de démo publiées, qui ne
    # contiennent aucune image de presse (droits d'auteur).
    fusion_images: bool = True

    # Fusion d'incidents : même événement = même type, à moins de merge_radius_km, dans les
    # merge_window_days derniers jours, et un score de similarité d'au moins merge_min_score
    # (score Elasticsearch : cosinus ramené entre 0 et 1). Seuil à calibrer sur de vrais embeddings.
    merge_radius_km: float = 50.0
    merge_window_days: int = 2
    merge_min_score: float = 0.9

    @property
    def feed_urls(self) -> list[str]:
        return [url.strip() for url in self.feeds.split(",") if url.strip()]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        min_lon, min_lat, max_lon, max_lat = (float(v) for v in self.region_bbox.split(","))
        return min_lon, min_lat, max_lon, max_lat


@lru_cache
def get_settings() -> Settings:
    return Settings()
