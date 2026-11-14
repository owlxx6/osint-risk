"""Enregistrement et rejeu : une réponse est rangée sous l'empreinte du contenu de sa requête.

replay : lit l'enregistrement, n'appelle jamais le réseau.
record : appelle, puis enregistre ; une requête déjà enregistrée est relue, pas rappelée.
         On peut donc amorcer un dossier avec des réponses archivées (par exemple les flux
         d'un jour riche en événements) et n'enregistrer que ce qui manque.
live   : appelle seulement.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from osint.config import Mode


class ReplayMiss(RuntimeError):
    """Aucun enregistrement pour cette requête en mode replay."""


def request_key(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class ReplayStore:
    def __init__(self, root: Path, mode: Mode) -> None:
        self.root = root
        self.mode = mode

    def _path(self, namespace: str, key: str) -> Path:
        return self.root / namespace / f"{key}.json"

    def load(self, namespace: str, key: str) -> Any:
        path = self._path(namespace, key)
        if not path.exists():
            raise ReplayMiss(f"{namespace}/{key}")
        return json.loads(path.read_text(encoding="utf-8"))

    def save(self, namespace: str, key: str, value: Any) -> None:
        path = self._path(namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

    async def through(
        self, namespace: str, payload: Any, call: Callable[[], Awaitable[Any]]
    ) -> Any:
        """`call` doit renvoyer une valeur sérialisable en JSON."""
        key = request_key(payload)
        if self.mode is Mode.REPLAY or (
            self.mode is Mode.RECORD and self._path(namespace, key).exists()
        ):
            return self.load(namespace, key)
        value = await call()
        if self.mode is Mode.RECORD:
            self.save(namespace, key, value)
        return value
