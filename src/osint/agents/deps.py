"""Dépendances injectées dans les nœuds du graphe (vraies en production, doublures en test)."""

from dataclasses import dataclass

from osint.agents.mcp_client import ToolClient
from osint.config import Settings
from osint.llm.gemini import GeminiClient


@dataclass
class Deps:
    tools: ToolClient
    gemini: GeminiClient
    settings: Settings
