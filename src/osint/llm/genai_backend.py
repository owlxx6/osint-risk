"""Backend réel : traduit les structures du client vers le SDK google-genai."""

import base64
from typing import Any

from google import genai
from google.genai import errors, types

from osint.llm.gemini import GenRequest, GenResult, Part, TransientError

TRANSIENT_CODES = {429, 500, 502, 503, 504}


def to_sdk_part(part: Part) -> types.Part:
    if "text" in part:
        return types.Part.from_text(text=part["text"])
    if "image" in part:
        image = part["image"]
        return types.Part.from_bytes(
            data=base64.b64decode(image["data_b64"]), mime_type=image["mime_type"]
        )
    if "function_call" in part:
        call = part["function_call"]
        signature = call.get("thought_signature")
        return types.Part(
            function_call=types.FunctionCall(name=call["name"], args=call.get("args") or {}),
            thought_signature=base64.b64decode(signature) if signature else None,
        )
    if "function_response" in part:
        response = part["function_response"]
        return types.Part.from_function_response(
            name=response["name"], response=response["response"]
        )
    raise ValueError(f"part inconnue : {sorted(part)}")


def to_sdk_config(request: GenRequest) -> types.GenerateContentConfig:
    options: dict[str, Any] = {"system_instruction": request.system or None, "temperature": 0.2}
    if request.response_schema is not None:
        options["response_mime_type"] = "application/json"
        options["response_schema"] = request.response_schema
    if request.tools:
        declarations = [
            types.FunctionDeclaration(
                name=tool.name, description=tool.description, parameters_json_schema=tool.parameters
            )
            for tool in request.tools
        ]
        options["tools"] = [types.Tool(function_declarations=declarations)]
        # La boucle d'outils est la nôtre (bornée, enregistrable) : pas d'appel automatique.
        options["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
    return types.GenerateContentConfig(**options)


def from_sdk_response(response: types.GenerateContentResponse) -> GenResult:
    candidate = response.candidates[0] if response.candidates else None
    parts = candidate.content.parts if candidate and candidate.content else None
    calls: list[dict[str, Any]] = []
    texts: list[str] = []
    for part in parts or []:
        if part.function_call:
            call: dict[str, Any] = {
                "name": part.function_call.name,
                "args": dict(part.function_call.args or {}),
            }
            if part.thought_signature:
                call["thought_signature"] = base64.b64encode(part.thought_signature).decode()
            calls.append(call)
        elif part.text and not part.thought:
            texts.append(part.text)
    return GenResult(text="".join(texts), function_calls=calls)


class GenaiBackend:
    def __init__(self, api_key: str) -> None:
        self._client = genai.Client(api_key=api_key)

    async def generate(self, request: GenRequest) -> GenResult:
        contents = [
            types.Content(role=turn.role, parts=[to_sdk_part(p) for p in turn.parts])
            for turn in request.turns
        ]
        try:
            response = await self._client.aio.models.generate_content(
                model=request.model, contents=contents, config=to_sdk_config(request)
            )
        except errors.APIError as exc:
            if exc.code in TRANSIENT_CODES:
                raise TransientError(str(exc)) from exc
            raise
        return from_sdk_response(response)

    async def embed(self, model: str, text: str, dim: int) -> list[float]:
        try:
            result = await self._client.aio.models.embed_content(
                model=model,
                contents=text,
                config=types.EmbedContentConfig(
                    output_dimensionality=dim, task_type="SEMANTIC_SIMILARITY"
                ),
            )
        except errors.APIError as exc:
            if exc.code in TRANSIENT_CODES:
                raise TransientError(str(exc)) from exc
            raise
        return list(result.embeddings[0].values)
