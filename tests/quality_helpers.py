"""Constructores de registros bronze mínimos para los tests de calidad."""

import json
from datetime import datetime, timezone
from pathlib import Path

from ingest.bronze import build_record, write_bronze, write_run


def make_parsed(total=100, province=(50, 20, 10, 5), teleworking=(40, 30, 20, 10), workday=(90, 5, 0, 5), indefinido=80):
    def group(ids, values):
        return dict(zip(ids, values))

    return {
        "total": total,
        "province": group(["33", "9", "49", "34"], province),
        "teleworking": group(["3", "2", "1", "4"], teleworking),
        "workday": group(["1", "10", "3", "5"], workday),
        "contractType": {"1": indefinido},
    }


def write_scraper_run(base: Path, when: datetime, parsed: dict | None = None, status="ok") -> Path:
    record = build_record(
        source="scraper",
        url="https://example.test",
        status=status,
        extracted_at=when,
        parsed=(parsed or make_parsed()) if status == "ok" else None,
        version="abc123",
    )
    return write_run(record, when, base_dir=base)


def write_backfill(base: Path, day: str, parsed: dict | None = None) -> Path:
    record = build_record(
        source="backfill_csv",
        url="https://example.test",
        status="ok",
        extracted_at=None,
        parsed=parsed or make_parsed(),
        version="legacy_csv",
    )
    return write_bronze(record, base / f"ingest_date={day}" / "run_backfill.json")


def write_raw(base: Path, relpath: str, record: dict) -> Path:
    path = base / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)
