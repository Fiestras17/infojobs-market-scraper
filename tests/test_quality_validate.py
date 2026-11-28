import json
from pathlib import Path

import pytest

from ingest.bronze import BRONZE_DIR
from quality.validate import build_report, gate, load_results, main
from tests.quality_helpers import make_parsed, utc, write_backfill, write_raw, write_scraper_run

NOW = utc(2026, 11, 30, 3, 0, 0)


def verdicts(base):
    return {r.path: r.verdict for r in load_results(base)}


def test_verdicts(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 26, 2, 0, 0))
    write_scraper_run(tmp_path, utc(2026, 11, 27, 2, 0, 0), make_parsed(teleworking=(10, 10, 10, 10)))
    write_backfill(tmp_path, "2026-11-28", make_parsed(province=(0, 0, 0, 0)))
    write_scraper_run(tmp_path, utc(2026, 11, 29, 2, 0, 0), status="captcha")
    write_raw(tmp_path, "ingest_date=2026-11-29/run_20261129T030000Z.json", {"schema_version": 1})

    assert verdicts(tmp_path) == {
        "ingest_date=2026-11-26/run_20261126T020000Z.json": "valid",
        "ingest_date=2026-11-27/run_20261127T020000Z.json": "valid_with_warnings",
        "ingest_date=2026-11-28/run_backfill.json": "partial",
        "ingest_date=2026-11-29/run_20261129T020000Z.json": "failed_run",
        "ingest_date=2026-11-29/run_20261129T030000Z.json": "invalid",
    }


def test_partial_record_lists_invalid_groups(tmp_path):
    write_backfill(tmp_path, "2026-11-28", make_parsed(province=(0, 0, 0, 0)))
    [result] = load_results(tmp_path)
    assert result.invalid_groups == ["province"]


def test_path_must_match_content(tmp_path):
    path = write_scraper_run(tmp_path, utc(2026, 11, 26, 2, 0, 0))
    moved = tmp_path / "ingest_date=2026-11-25" / path.name
    moved.parent.mkdir()
    path.rename(moved)
    [result] = load_results(tmp_path)
    assert result.verdict == "invalid"
    assert result.issues[0].rule_id == "C02_ruta_inconsistente"


def test_scraper_run_is_preferred_over_backfill(tmp_path):
    write_backfill(tmp_path, "2026-11-28")
    write_scraper_run(tmp_path, utc(2026, 11, 28, 2, 0, 0))
    write_scraper_run(tmp_path, utc(2026, 11, 28, 9, 0, 0))
    [day] = build_report(load_results(tmp_path))["days"]
    assert day["selected_record"] == "ingest_date=2026-11-28/run_20261128T090000Z.json"
    assert [i["rule_id"] for i in day["issues"]] == ["S04_varias_ok_mismo_dia"]


def test_day_with_only_failed_runs_is_a_gap(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 26, 2, 0, 0))
    write_scraper_run(tmp_path, utc(2026, 11, 27, 2, 0, 0), status="captcha")
    write_scraper_run(tmp_path, utc(2026, 11, 29, 2, 0, 0))
    report = build_report(load_results(tmp_path))
    gaps = [d["date"] for d in report["days"] if any(i["rule_id"] == "S01_hueco" for i in d["issues"])]
    assert gaps == ["2026-11-27", "2026-11-28"]
    assert report["summary"]["scraper_success_rate"] == pytest.approx(2 / 3, abs=1e-4)


def test_invalid_group_is_not_compared_day_to_day(tmp_path):
    # La comparación entre días usa el dato tal como lo verá silver: las provincias invalidadas
    # del día anterior (0 falso) cuentan como null, igual que las del día siguiente (grupo ausente).
    write_backfill(tmp_path, "2026-11-27", make_parsed(province=(0, 0, 0, 0)))
    write_scraper_run(tmp_path, utc(2026, 11, 28, 2, 0, 0), make_parsed(province=(None, None, None, None)))
    days = build_report(load_results(tmp_path))["days"]
    assert [i["rule_id"] for i in days[1]["issues"]] == ["S02_sin_cambios"]


def test_report_is_deterministic(tmp_path):
    bronze = tmp_path / "bronze"
    write_scraper_run(bronze, utc(2026, 11, 26, 2, 0, 0))
    write_backfill(bronze, "2026-11-25")
    out = tmp_path / "report.json"
    main(["--bronze", str(bronze), "--out", str(out)])
    first = out.read_bytes()
    main(["--bronze", str(bronze), "--out", str(out)])
    assert out.read_bytes() == first


# --------------------------------------------------------------------------- gate


def test_gate_ok(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 30, 2, 0, 0))
    assert gate(load_results(tmp_path), NOW) == []


def test_gate_fails_on_captcha(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 29, 2, 0, 0))
    write_scraper_run(tmp_path, utc(2026, 11, 30, 2, 0, 0), status="captcha")
    [failure] = gate(load_results(tmp_path), NOW)
    assert "failed_run (captcha)" in failure


def test_gate_fails_when_data_is_stale(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 28, 2, 0, 0))
    [failure] = gate(load_results(tmp_path), NOW)
    assert failure.startswith("S05_frescura")


def test_gate_fails_without_scraper_runs(tmp_path):
    write_backfill(tmp_path, "2026-11-28")
    assert gate(load_results(tmp_path), NOW) == ["S05_frescura: no hay ninguna ejecución válida del scraper"]


def test_gate_fails_on_any_broken_record(tmp_path):
    write_scraper_run(tmp_path, utc(2026, 11, 30, 2, 0, 0))
    write_raw(tmp_path, "ingest_date=2026-10-01/run_backfill.json", {"schema_version": 1})
    [failure] = gate(load_results(tmp_path), NOW)
    assert "Registros inválidos" in failure


def test_cli_exit_code_and_step_summary(tmp_path, monkeypatch):
    bronze = tmp_path / "bronze"
    write_scraper_run(bronze, utc(2026, 11, 26, 2, 0, 0), status="error")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    code = main(["--bronze", str(bronze), "--out", str(tmp_path / "r.json"), "--gate"])
    assert code == 1
    assert "### Gate" in summary.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- regresión sobre el histórico real


@pytest.mark.skipif(not Path(BRONZE_DIR).exists(), reason="sin bronze en el repo")
def test_real_history_regression():
    report = build_report(load_results(BRONZE_DIR))
    records = {r["path"]: r for r in report["records"]}
    days = {d["date"]: d for d in report["days"]}

    # El 0 falso de provincias del 2026-11-28 queda invalidado solo para ese grupo.
    nov28 = records["ingest_date=2026-11-28/run_backfill.json"]
    assert nov28["verdict"] == "partial"
    assert nov28["invalid_groups"] == ["province"]

    # El 26-07 (domingo) repite el 25-07: es un fin de semana, no un error.
    assert [i["rule_id"] for i in days["2026-07-26"]["issues"]] == ["S02_sin_cambios"]

    # Ningún registro del histórico rompe el contrato.
    assert report["summary"]["records_by_verdict"].get("invalid", 0) == 0


def test_real_page_v2_record_is_valid(tmp_path):
    from ingest.bronze import build_record, write_run
    from ingest.parse import parse

    html = (Path(__file__).parent / "fixtures" / "infojobs_resultados_real_2026-11-28.html").read_text(encoding="utf-8")
    raw_texts, parsed, raw_aggregation = parse(html)
    when = utc(2026, 11, 29, 2, 0, 13)
    record = build_record(
        source="scraper", url="https://example.test", status="ok", extracted_at=when,
        raw_texts=raw_texts, parsed=parsed, raw_aggregation=raw_aggregation, version="abc123",
    )
    write_run(record, when, base_dir=tmp_path)
    [result] = load_results(tmp_path)
    assert result.verdict == "valid"
    # Solo la observación esperada (workday 3 oculto); R07 y R08 no saltan: las fuentes cuadran.
    assert [i.rule_id for i in result.issues] == ["R05_filtro_oculto"]
