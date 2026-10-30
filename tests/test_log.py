import json
import logging

from osint.log import JsonFormatter


def test_json_formatter_includes_fields() -> None:
    record = logging.LogRecord("osint.test", logging.INFO, __file__, 1, "run_finished", None, None)
    record.fields = {"run_id": "r1", "indexed": 3}
    payload = json.loads(JsonFormatter().format(record))
    assert payload["msg"] == "run_finished"
    assert payload["level"] == "INFO"
    assert payload["run_id"] == "r1"
    assert payload["indexed"] == 3
