from osint.config import Mode
from osint.run import summarize


def test_summarize_counts_each_stage() -> None:
    state = {
        "run_id": "r1",
        "raw_items": [1, 2, 3],
        "fused": [1, 2],
        "assessed": [1],
        "indexed": ["a"],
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
        "errors": 1,
        "gemini_calls": 4,
        "duration_s": 1.2,
    }
