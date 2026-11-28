"""scraper.run() de punta a punta sin red: extract simulado con HTML guardado."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

import scraper
from ingest import bronze, legacy_csv
from ingest.extract import RawCapture
from quality.contract import validate_contract

REAL_FIXTURE = Path(__file__).parent / "fixtures" / "infojobs_resultados_real_2026-11-28.html"
WHEN = datetime(2026, 11, 29, 2, 0, 13, tzinfo=timezone.utc)


@pytest.fixture
def run_with_html(tmp_path, monkeypatch):
    def _run(html: str | None, status: str = "ok"):
        capture = RawCapture(url="https://example.test", extracted_at=WHEN, status=status, final_url="https://example.test", html=html)
        monkeypatch.setattr(scraper, "extract", lambda url: capture)
        monkeypatch.setattr(scraper, "write_run", lambda record, ts: bronze.write_run(record, ts, base_dir=tmp_path / "bronze"))
        monkeypatch.setattr(scraper, "append_csv", lambda row: legacy_csv.append_csv(row, tmp_path / "historico.csv"))
        scraper.run()
        [path] = (tmp_path / "bronze").glob("*/*.json")
        csv_path = tmp_path / "historico.csv"
        return path.read_text(encoding="utf-8"), (csv_path.read_text(encoding="utf-8") if csv_path.exists() else None)

    return _run


def test_real_page_end_to_end(run_with_html):
    text, csv_text = run_with_html(REAL_FIXTURE.read_text(encoding="utf-8"))
    record, reason = validate_contract(text)
    assert reason is None
    assert record.schema_version == 2
    assert record.parsed.province == {"33": 68, "9": 25, "49": 6, "34": 4}
    assert len(record.raw_aggregation["province"]) == 15
    # El CSV legacy vuelve a tener provincias: 124 - (68+25+6+4) = 21 en otras provincias.
    assert csv_text.splitlines()[-1].startswith("2026-11-29,124,68,25,6,4,21,")


def test_page_without_total_is_a_failed_run_that_meets_the_contract(run_with_html):
    # Antes se guardaba status=error con parsed relleno: rompía el contrato (invalid en vez de failed_run).
    text, csv_text = run_with_html("<html><body><p>página rara</p></body></html>")
    record, reason = validate_contract(text)
    assert reason is None
    assert record.status == "error"
    assert record.parsed is None
    assert json.loads(text)["raw_texts"]["total"] is None  # los raw se conservan para depurar
    assert csv_text is None


def test_captcha_is_recorded(run_with_html):
    text, csv_text = run_with_html(None, status="captcha")
    record, reason = validate_contract(text)
    assert reason is None
    assert record.status == "captcha"
    assert csv_text is None
