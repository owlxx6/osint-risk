import pytest

from osint.config import Mode
from osint.replay import ReplayMiss, ReplayStore, request_key


def test_request_key_ignores_dict_order() -> None:
    assert request_key({"a": 1, "b": 2}) == request_key({"b": 2, "a": 1})


async def test_record_then_replay(tmp_path) -> None:
    calls = 0

    async def call() -> dict:
        nonlocal calls
        calls += 1
        return {"value": 42}

    recorded = await ReplayStore(tmp_path, Mode.RECORD).through("ns", {"q": 1}, call)
    replayed = await ReplayStore(tmp_path, Mode.REPLAY).through("ns", {"q": 1}, call)
    assert recorded == replayed == {"value": 42}
    assert calls == 1


async def test_record_reuses_an_existing_recording(tmp_path) -> None:
    calls = 0

    async def call() -> dict:
        nonlocal calls
        calls += 1
        return {"value": calls}

    store = ReplayStore(tmp_path, Mode.RECORD)
    first = await store.through("ns", {"q": 1}, call)
    second = await store.through("ns", {"q": 1}, call)
    assert first == second == {"value": 1}
    assert calls == 1


async def test_live_does_not_write(tmp_path) -> None:
    async def call() -> dict:
        return {"v": 1}

    await ReplayStore(tmp_path, Mode.LIVE).through("ns", {"q": 1}, call)
    assert list(tmp_path.iterdir()) == []


async def test_replay_miss_raises(tmp_path) -> None:
    async def call() -> dict:
        raise AssertionError("aucun appel en replay")

    with pytest.raises(ReplayMiss):
        await ReplayStore(tmp_path, Mode.REPLAY).through("ns", {"q": 2}, call)
