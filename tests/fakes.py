"""Doublures de test partagées."""

from pathlib import Path

from osint.config import Mode
from osint.llm.gemini import GeminiClient, GenRequest, GenResult
from osint.ratelimit import RateLimiter
from osint.replay import ReplayStore


async def no_sleep(_: float) -> None:
    return None


class FakeBackend:
    """Backend Gemini scripté : renvoie (ou lève) les résultats dans l'ordre."""

    def __init__(self, results: list[GenResult | Exception] | None = None) -> None:
        self.results = list(results or [])
        self.requests: list[GenRequest] = []
        self.embed_calls: list[str] = []

    async def generate(self, request: GenRequest) -> GenResult:
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        self.embed_calls.append(text)
        return [round(0.01 * (i + 1), 2) for i in range(dim)]


class OfflineBackend:
    """Échoue à tout appel : prouve qu'un mode replay n'a pas touché le réseau."""

    async def generate(self, request: GenRequest) -> GenResult:
        raise AssertionError("appel réseau en mode replay")

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        raise AssertionError("appel réseau en mode replay")


def make_gemini(backend, root: Path, mode: Mode = Mode.LIVE, embed_dim: int = 4) -> GeminiClient:
    return GeminiClient(
        backend,
        ReplayStore(root, mode),
        model="test-model",
        embed_model="test-embed",
        embed_dim=embed_dim,
        limiter=RateLimiter(rpm=1_000_000),
        sleep=no_sleep,
    )
