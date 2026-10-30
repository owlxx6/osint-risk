import base64

from google.genai import types
from pydantic import BaseModel

from osint.llm.gemini import GenRequest, ToolSpec, Turn
from osint.llm.genai_backend import from_sdk_response, to_sdk_config, to_sdk_part


class Verdict(BaseModel):
    label: str


def test_image_part_decodes_base64() -> None:
    data_b64 = base64.b64encode(b"jpg").decode()
    image = {"mime_type": "image/jpeg", "data_b64": data_b64, "source_url": "u"}
    part = to_sdk_part({"image": image})
    assert part.inline_data.data == b"jpg"
    assert part.inline_data.mime_type == "image/jpeg"


def test_function_call_keeps_thought_signature() -> None:
    signature = base64.b64encode(b"sig").decode()
    call = {"name": "lookup", "args": {"q": 1}, "thought_signature": signature}
    part = to_sdk_part({"function_call": call})
    assert part.function_call.name == "lookup"
    assert part.thought_signature == b"sig"


def test_config_with_schema_and_tools() -> None:
    tool = ToolSpec(
        name="lookup",
        description="d",
        parameters={"type": "object", "properties": {"q": {"type": "string"}}},
    )
    request = GenRequest(
        model="m",
        system="sys",
        turns=[Turn("user", [{"text": "h"}])],
        response_schema=Verdict,
        tools=[tool],
    )
    config = to_sdk_config(request)
    assert config.response_mime_type == "application/json"
    assert config.response_schema is Verdict
    assert config.tools[0].function_declarations[0].name == "lookup"
    assert config.automatic_function_calling.disable is True


def test_response_extracts_calls_and_skips_thoughts() -> None:
    parts = [
        types.Part(text="réflexion", thought=True),
        types.Part(
            function_call=types.FunctionCall(name="lookup", args={"q": "x"}),
            thought_signature=b"sig",
        ),
        types.Part(text='{"label": "ok"}'),
    ]
    response = types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts))]
    )
    result = from_sdk_response(response)
    assert result.text == '{"label": "ok"}'
    signature = base64.b64encode(b"sig").decode()
    assert result.function_calls == [
        {"name": "lookup", "args": {"q": "x"}, "thought_signature": signature}
    ]
