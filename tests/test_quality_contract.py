import json

import pytest

from ingest.bronze import build_record
from quality.contract import validate_contract
from tests.quality_helpers import make_parsed, utc


def record(**overrides):
    base = build_record(
        source="scraper",
        url="https://example.test",
        status="ok",
        extracted_at=utc(2026, 11, 29, 2, 0, 13),
        parsed=make_parsed(),
        version="abc123",
    )
    base.update(overrides)
    return base


def check(rec):
    return validate_contract(json.dumps(rec))


def test_valid_record_passes():
    rec, reason = check(record())
    assert reason is None
    assert rec.parsed.province["33"] == 50


def test_backfill_without_extracted_at_passes():
    _, reason = check(record(source="backfill_csv", extracted_at=None))
    assert reason is None


def test_failed_run_passes_without_parsed():
    _, reason = check(record(status="captcha", parsed=None))
    assert reason is None


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"schema_version": 3}, "schema_version"),
        ({"source": "api"}, "source"),
        ({"status": "pending"}, "status"),
        ({"extracted_at": None}, "extracted_at"),
        ({"parsed": None}, "parsed.total"),
        ({"status": "error", "error": "boom"}, "no puede tener parsed"),
        ({"campo_nuevo": 1}, "campo_nuevo"),
    ],
)
def test_contract_violations(overrides, expected):
    rec, reason = check(record(**overrides))
    assert rec is None
    assert expected in reason


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(total="100"),  # estricto: un string no es un int
        lambda p: p.update(total=-1),  # conteo negativo
        lambda p: p["province"].update({"33": True}),  # estricto: bool no es int
        lambda p: p["province"].pop("33"),  # falta un ID conocido
        lambda p: p["workday"].update({"99": 1}),  # ID desconocido
    ],
)
def test_parsed_violations(mutate):
    parsed = make_parsed()
    mutate(parsed)
    rec, reason = check(record(parsed=parsed))
    assert rec is None, reason


def test_ok_without_total_is_invalid():
    rec, reason = check(record(parsed=make_parsed(total=None)))
    assert rec is None
    assert "parsed.total" in reason


def test_v1_records_are_still_valid():
    # Bronze es inmutable: los 127 ficheros v1 nunca se migran, el contrato los sigue aceptando.
    v1 = record(schema_version=1)
    del v1["raw_aggregation"]
    rec, reason = check(v1)
    assert reason is None
    assert rec.raw_aggregation is None


def test_v1_cannot_carry_raw_aggregation():
    _, reason = check(record(schema_version=1, raw_aggregation={"province": []}))
    assert "raw_aggregation" in reason


def test_v2_raw_aggregation_must_be_an_object():
    _, reason = check(record(raw_aggregation=[1, 2]))
    assert "raw_aggregation" in reason


def test_v2_raw_aggregation_inner_shape_is_free():
    # Es raw de la fuente: el contrato no fija su estructura interna (la interpreta el parseo).
    rec, reason = check(record(raw_aggregation={"province": "formato nuevo"}))
    assert reason is None
