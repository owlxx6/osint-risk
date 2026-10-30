"""Construit le client Gemini selon le mode d'exécution."""

from osint.config import Mode, Settings
from osint.llm.gemini import GeminiBackend, GeminiClient, GenRequest, GenResult
from osint.llm.genai_backend import GenaiBackend
from osint.ratelimit import RateLimiter
from osint.replay import ReplayStore


class _OfflineBackend:
    """Mode replay : toute réponse vient des enregistrements, jamais du réseau."""

    async def generate(self, request: GenRequest) -> GenResult:
        raise RuntimeError("appel Gemini impossible en mode replay")

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        raise RuntimeError("appel Gemini impossible en mode replay")


def build_gemini(settings: Settings, store: ReplayStore) -> GeminiClient:
    backend: GeminiBackend
    if settings.osint_mode is Mode.REPLAY:
        backend = _OfflineBackend()
    elif settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise SystemExit("GEMINI_API_KEY manquante : obligatoire en mode live et record")
    else:
        backend = GenaiBackend(settings.gemini_api_key.get_secret_value())
    return GeminiClient(
        backend,
        store,
        model=settings.gemini_model,
        embed_model=settings.gemini_embed_model,
        embed_dim=settings.embed_dim,
        limiter=RateLimiter(settings.gemini_rpm),
    )
