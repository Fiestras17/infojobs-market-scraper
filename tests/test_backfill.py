import json

from scripts.backfill_bronze import backfill
from tests.test_legacy_csv import HEADER, LINE_2026_07_25, PARSED_2026_07_25

LINE_2026_07_26 = LINE_2026_07_25.replace("2026-07-25", "2026-07-26", 1)


def write_csv(path, *lines):
    path.write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")


def test_backfill_maps_csv_to_bronze(tmp_path):
    csv_path, out = tmp_path / "h.csv", tmp_path / "bronze"
    write_csv(csv_path, LINE_2026_07_25)

    assert backfill(csv_path, out) == (1, 0)

    record = json.loads((out / "ingest_date=2026-07-25" / "run_backfill.json").read_text("utf-8"))
    assert record["source"] == "backfill_csv"
    assert record["status"] == "ok"
    assert record["extracted_at"] is None
    assert record["raw_texts"] is None
    assert record["parsed"] == PARSED_2026_07_25  # sin derivados


def test_backfill_is_idempotent(tmp_path):
    csv_path, out = tmp_path / "h.csv", tmp_path / "bronze"
    write_csv(csv_path, LINE_2026_07_25)
    backfill(csv_path, out)
    before = (out / "ingest_date=2026-07-25" / "run_backfill.json").read_bytes()

    # Se relanza con un día nuevo en el CSV: solo se escribe el nuevo.
    write_csv(csv_path, LINE_2026_07_25, LINE_2026_07_26)
    assert backfill(csv_path, out) == (1, 1)
    assert backfill(csv_path, out) == (0, 2)
    assert (out / "ingest_date=2026-07-25" / "run_backfill.json").read_bytes() == before
