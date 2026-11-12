from datetime import UTC, datetime

from fakes import FakeTools

from osint.config import Mode
from osint.run import build_run, record_run, summarize

STARTED = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)


def summary_of(state: dict) -> dict:
    return summarize({"run_id": "r1", **state}, mode=Mode.REPLAY, gemini_calls=4, duration_s=1.234)


def test_summarize_counts_each_stage() -> None:
    state = {
        "run_id": "r1",
        "raw_items": [1, 2, 3],
        "fused": [1, 2],
        "assessed": [1],
        "indexed": ["a"],
        "merged": ["a"],
        "errors": ["x"],
    }
    summary = summarize(state, mode=Mode.REPLAY, gemini_calls=4, duration_s=1.234)
    assert summary == {
        "run_id": "r1",
        "mode": "replay",
        "collected": 3,
        "relevant": 2,
        "assessed": 1,
        "indexed": 1,
        "merged": 1,
        "errors": 1,
        "gemini_calls": 4,
        "duration_s": 1.2,
    }


def test_build_run_is_ok_without_errors() -> None:
    state = {"raw_items": [1], "indexed": ["a"], "errors": []}
    run = build_run(summary_of(state), state, started_at=STARTED)
    assert run.status == "ok"
    assert (run.collected, run.indexed, run.errors, run.error_messages) == (1, 1, 0, [])
    assert run.started_at == STARTED


def test_build_run_is_partial_when_items_failed() -> None:
    state = {"indexed": ["a"], "errors": ["geocode https://a/1: timeout"]}
    run = build_run(summary_of(state), state, started_at=STARTED)
    assert run.status == "partial"
    assert run.errors == 1
    assert run.error_messages == ["geocode https://a/1: timeout"]


def test_build_run_caps_stored_messages_but_not_the_count() -> None:
    state = {"errors": ["e" * 500 for _ in range(15)]}
    run = build_run(summary_of(state), state, started_at=STARTED)
    assert run.errors == 15
    assert len(run.error_messages) == 10
    assert len(run.error_messages[0]) == 300


def test_build_run_is_failed_when_the_graph_crashed() -> None:
    run = build_run(summary_of({}), {}, started_at=STARTED, failure="RuntimeError: boom")
    assert run.status == "failed"
    assert (run.errors, run.error_messages) == (1, ["RuntimeError: boom"])


async def test_record_run_sends_the_run_to_the_server() -> None:
    tools = FakeTools({"record_run": {"run_id": "r1"}})
    run = build_run(summary_of({}), {}, started_at=STARTED)
    await record_run(tools, run)
    name, args = tools.calls[0]
    assert name == "record_run"
    assert args["run"]["run_id"] == "r1"
    assert args["run"]["status"] == "ok"


async def test_record_run_does_not_raise_when_the_server_refuses() -> None:
    tools = FakeTools({"record_run": RuntimeError("ES down")})
    run = build_run(summary_of({}), {}, started_at=STARTED)
    await record_run(tools, run)
