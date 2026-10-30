"""Client Gemini : limite de débit, reprises, sortie structurée, modes live / record / replay.

Tout appel au modèle passe par ici. Le backend (SDK réel, ou doublure en test) ne voit que des
structures simples : la clé d'enregistrement reste stable et les tests tournent sans réseau.
"""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from osint.ratelimit import RateLimiter
from osint.replay import ReplayStore

# Une part de message :
#   {"text": str}
#   {"image": {"mime_type": str, "data_b64": str, "source_url": str}}
#   {"function_call": {"name": str, "args": dict, "thought_signature"?: str (base64)}}
#   {"function_response": {"name": str, "response": dict}}
Part = dict[str, Any]

# Relance quand le JSON est invalide : la requête change, donc sa clé d'enregistrement aussi.
RETRY_HINT = (
    "Ta réponse précédente n'était pas un JSON valide. "
    "Réponds uniquement avec un JSON conforme au schéma."
)


@dataclass
class Turn:
    role: str  # "user" ou "model"
    parts: list[Part]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema des arguments (input_schema MCP)


@dataclass
class GenRequest:
    model: str
    system: str
    turns: list[Turn]
    response_schema: type[BaseModel] | None = None
    tools: list[ToolSpec] = field(default_factory=list)

    def key_payload(self) -> dict[str, Any]:
        """Contenu stable de la requête. Une image compte par son URL d'origine : ses octets
        réencodés peuvent varier d'une machine à l'autre."""

        def stable(part: Part) -> Part:
            if "image" in part:
                image = part["image"]
                origin = (
                    image.get("source_url")
                    or hashlib.sha256(image["data_b64"].encode()).hexdigest()
                )
                return {"image": {"mime_type": image["mime_type"], "origin": origin}}
            return part

        return {
            "model": self.model,
            "system": self.system,
            "turns": [{"role": t.role, "parts": [stable(p) for p in t.parts]} for t in self.turns],
            "schema": self.response_schema.model_json_schema() if self.response_schema else None,
            "tools": [asdict(t) for t in self.tools],
        }


@dataclass
class GenResult:
    text: str = ""
    function_calls: list[dict[str, Any]] = field(default_factory=list)


class GeminiBackend(Protocol):
    async def generate(self, request: GenRequest) -> GenResult: ...

    async def embed(self, model: str, text: str, dim: int) -> list[float]: ...


class TransientError(Exception):
    """Erreur passagère (quota 429, erreur serveur 5xx) : le client réessaie."""


class LLMError(Exception):
    """Échec définitif d'un appel au modèle pour un élément."""


class GeminiClient:
    def __init__(
        self,
        backend: GeminiBackend,
        store: ReplayStore,
        *,
        model: str,
        embed_model: str,
        embed_dim: int,
        limiter: RateLimiter,
        max_attempts: int = 3,
        backoff_s: float = 2.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.backend = backend
        self.store = store
        self.model = model
        self.embed_model = embed_model
        self.embed_dim = embed_dim
        self.limiter = limiter
        self.max_attempts = max_attempts
        self.backoff_s = backoff_s
        self._sleep = sleep
        self.calls = 0  # appels réellement envoyés au modèle (bilan d'exécution)

    async def generate_json[T: BaseModel](
        self, system: str, parts: list[Part], schema: type[T]
    ) -> T:
        return await self._structured(system, [Turn("user", list(parts))], schema)

    async def _structured[T: BaseModel](self, system: str, turns: list[Turn], schema: type[T]) -> T:
        request = GenRequest(self.model, system, turns, response_schema=schema)
        try:
            return schema.model_validate_json((await self._generate(request)).text)
        except ValidationError:
            last = turns[-1]
            retry_turns = [*turns[:-1], Turn("user", [*last.parts, {"text": RETRY_HINT}])]
            retry = GenRequest(self.model, system, retry_turns, response_schema=schema)
            try:
                return schema.model_validate_json((await self._generate(retry)).text)
            except ValidationError as exc:
                raise LLMError(f"sortie JSON invalide : {exc.error_count()} erreur(s)") from exc

    async def _generate(self, request: GenRequest) -> GenResult:
        async def call() -> dict[str, Any]:
            result = await self._with_retry(lambda: self.backend.generate(request))
            return asdict(result)

        return GenResult(**await self.store.through("gemini", request.key_payload(), call))

    async def _with_retry(self, send: Callable[[], Awaitable[Any]]) -> Any:
        for attempt in range(1, self.max_attempts + 1):
            await self.limiter.wait()
            self.calls += 1
            try:
                return await send()
            except TransientError as exc:
                if attempt == self.max_attempts:
                    raise LLMError(
                        f"Gemini indisponible après {attempt} tentatives : {exc}"
                    ) from exc
                await self._sleep(self.backoff_s * 2 ** (attempt - 1))
        raise AssertionError("inatteignable")
