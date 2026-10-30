"""Accès des agents aux outils : uniquement par le client MCP."""

from typing import Any

from mcp import Client

from osint.llm.gemini import ToolSpec


class ToolError(RuntimeError):
    """Un outil MCP a renvoyé une erreur."""


class ToolClient:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self._client.call_tool(name, args or {})
        if result.is_error:
            message = " ".join(getattr(block, "text", "") for block in result.content)
            raise ToolError(f"{name}: {message}")
        return result.structured_content or {}

    async def tool_specs(self, names: list[str]) -> list[ToolSpec]:
        """Schémas des outils, pour les déclarer à Gemini en appel de fonctions."""
        listed = await self._client.list_tools()
        return [
            ToolSpec(
                name=tool.name, description=tool.description or "", parameters=tool.input_schema
            )
            for tool in listed.tools
            if tool.name in names
        ]
