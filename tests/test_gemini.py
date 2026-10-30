import pytest
from fakes import FakeBackend, OfflineBackend, make_gemini
from pydantic import BaseModel

from osint.config import Mode
from osint.llm.gemini import FINAL_HINT, RETRY_HINT, GenResult, LLMError, ToolSpec, TransientError


class Verdict(BaseModel):
    label: str
    score: int


VALID = GenResult(text='{"label": "ok", "score": 3}')


async def test_generate_json_returns_model(tmp_path) -> None:
    client = make_gemini(FakeBackend([VALID]), tmp_path)
    verdict = await client.generate_json("sys", [{"text": "hello"}], Verdict)
    assert verdict == Verdict(label="ok", score=3)
    assert client.calls == 1


async def test_invalid_json_retried_with_hint(tmp_path) -> None:
    backend = FakeBackend([GenResult(text="pas du json"), VALID])
    verdict = await make_gemini(backend, tmp_path).generate_json("sys", [{"text": "h"}], Verdict)
    assert verdict.label == "ok"
    assert backend.requests[1].turns[-1].parts[-1] == {"text": RETRY_HINT}


async def test_invalid_json_twice_raises(tmp_path) -> None:
    backend = FakeBackend([GenResult(text="x"), GenResult(text="y")])
    with pytest.raises(LLMError):
        await make_gemini(backend, tmp_path).generate_json("sys", [{"text": "h"}], Verdict)


async def test_transient_error_is_retried(tmp_path) -> None:
    client = make_gemini(FakeBackend([TransientError("429"), VALID]), tmp_path)
    assert (await client.generate_json("sys", [{"text": "h"}], Verdict)).score == 3
    assert client.calls == 2


async def test_transient_error_three_times_raises(tmp_path) -> None:
    backend = FakeBackend([TransientError("429")] * 3)
    with pytest.raises(LLMError):
        await make_gemini(backend, tmp_path).generate_json("sys", [{"text": "h"}], Verdict)


async def test_record_then_replay_without_network(tmp_path) -> None:
    parts = [{"text": "h"}]
    recorder = make_gemini(FakeBackend([VALID]), tmp_path, Mode.RECORD)
    recorded = await recorder.generate_json("sys", parts, Verdict)
    player = make_gemini(OfflineBackend(), tmp_path, Mode.REPLAY)
    replayed = await player.generate_json("sys", parts, Verdict)
    assert recorded == replayed
    assert player.calls == 0


async def test_image_key_uses_source_url(tmp_path) -> None:
    def parts(data: str) -> list[dict]:
        image = {"mime_type": "image/jpeg", "data_b64": data, "source_url": "https://x/img.jpg"}
        return [{"text": "h"}, {"image": image}]

    recorder = make_gemini(FakeBackend([VALID]), tmp_path, Mode.RECORD)
    await recorder.generate_json("sys", parts("AAAA"), Verdict)
    player = make_gemini(OfflineBackend(), tmp_path, Mode.REPLAY)
    assert (await player.generate_json("sys", parts("BBBB"), Verdict)).label == "ok"


SPEC = [ToolSpec(name="lookup", description="d", parameters={"type": "object", "properties": {}})]


async def test_run_with_tools_executes_call_then_decides(tmp_path) -> None:
    backend = FakeBackend(
        [
            GenResult(function_calls=[{"name": "lookup", "args": {"q": "x"}}]),
            GenResult(text="je sais"),
            VALID,
        ]
    )
    seen = []

    async def call_tool(name: str, args: dict) -> dict:
        seen.append((name, args))
        return {"found": 1}

    client = make_gemini(backend, tmp_path)
    verdict, used = await client.run_with_tools("sys", [{"text": "h"}], SPEC, call_tool, Verdict)
    assert verdict.score == 3
    assert used == 1
    assert seen == [("lookup", {"q": "x"})]
    assert backend.requests[1].turns[-1].parts == [
        {"function_response": {"name": "lookup", "response": {"found": 1}}}
    ]
    final = backend.requests[2]
    assert final.tools == []
    assert final.response_schema is Verdict
    assert final.turns[-1].parts[-1] == {"text": FINAL_HINT}


async def test_run_with_tools_caps_tool_calls(tmp_path) -> None:
    loop_call = GenResult(function_calls=[{"name": "lookup", "args": {}}])
    backend = FakeBackend([loop_call, loop_call, loop_call, VALID])

    async def call_tool(name: str, args: dict) -> dict:
        return {}

    client = make_gemini(backend, tmp_path)
    _, used = await client.run_with_tools(
        "sys", [{"text": "h"}], SPEC, call_tool, Verdict, max_tool_calls=3
    )
    assert used == 3
    assert len(backend.requests) == 4


async def test_tool_failure_is_reported_to_model(tmp_path) -> None:
    backend = FakeBackend(
        [GenResult(function_calls=[{"name": "lookup", "args": {}}]), GenResult(text=""), VALID]
    )

    async def call_tool(name: str, args: dict) -> dict:
        raise RuntimeError("ES down")

    await make_gemini(backend, tmp_path).run_with_tools(
        "sys", [{"text": "h"}], SPEC, call_tool, Verdict
    )
    response = backend.requests[1].turns[-1].parts[0]["function_response"]["response"]
    assert response == {"error": "ES down"}


async def test_embed_record_then_replay(tmp_path) -> None:
    recorded = await make_gemini(FakeBackend(), tmp_path, Mode.RECORD).embed("séisme")
    replayed = await make_gemini(OfflineBackend(), tmp_path, Mode.REPLAY).embed("séisme")
    assert recorded == replayed == [0.01, 0.02, 0.03, 0.04]
