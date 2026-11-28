import json
from datetime import datetime, timezone

import pytest

from ingest.bronze import SCHEMA_VERSION, build_record, write_run

EXTRACTED_AT = datetime(2026, 11, 28, 2, 0, 13, tzinfo=timezone.utc)


def make_record(**overrides):
    kwargs = dict(
        source="scraper",
        url="https://example.test",
        status="ok",
        extracted_at=EXTRACTED_AT,
        parsed={"total": 1},
        version="abc123",
    )
    kwargs.update(overrides)
    return build_record(**kwargs)


def test_write_run_path_is_partitioned_by_date(tmp_path):
    path = write_run(make_record(), EXTRACTED_AT, base_dir=tmp_path)
    assert path == tmp_path / "ingest_date=2026-11-28" / "run_20261128T020013Z.json"


def test_record_content(tmp_path):
    path = write_run(make_record(), EXTRACTED_AT, base_dir=tmp_path)
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["schema_version"] == SCHEMA_VERSION
    assert record["extracted_at"] == "2026-11-28T02:00:13Z"
    assert record["scraper_version"] == "abc123"
    assert record["status"] == "ok"
    assert record["error"] is None
    assert record["raw_aggregation"] is None


def test_bronze_is_immutable(tmp_path):
    write_run(make_record(), EXTRACTED_AT, base_dir=tmp_path)
    with pytest.raises(FileExistsError):
        write_run(make_record(status="error"), EXTRACTED_AT, base_dir=tmp_path)


def test_failed_runs_are_recorded(tmp_path):
    record = make_record(status="captcha", parsed=None, final_url="https://example.test/challenge")
    path = write_run(record, EXTRACTED_AT, base_dir=tmp_path)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["status"] == "captcha"
    assert stored["parsed"] is None
