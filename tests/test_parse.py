from pathlib import Path

import pytest

from ingest.parse import aggregation_counts, clean_count, parse, parse_initial_props, parse_total

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = FIXTURES / "infojobs_resultados_sintetico.html"
REAL_FIXTURE = FIXTURES / "infojobs_resultados_real_2026-11-28.html"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1.450", 1450),
        ("(12)", 12),
        ("(1.020)", 1020),
        ("( 61 )", 61),  # formato real observado en InfoJobs (2026-11-28)
        ("0", 0),
        ("(0)", 0),
        ("", None),
        ("sin datos", None),
        (None, None),
    ],
)
def test_clean_count(text, expected):
    assert clean_count(text) == expected


@pytest.mark.parametrize(
    "heading, expected",
    [
        ("1.450 ofertas de trabajo de data engineer", 1450),
        ("98 ofertas", 98),
        ("124 ofertas de data engineer en todas las ubicaciones", 124),
        ("Ofertas de data engineer", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_total(heading, expected):
    assert parse_total(heading) == expected


@pytest.fixture
def parsed_fixture():
    return parse(FIXTURE.read_text(encoding="utf-8"))


def test_parse_fixture_values(parsed_fixture):
    _, parsed, _ = parsed_fixture
    assert parsed == {
        "total": 1450,
        "province": {"33": 1020, "9": 210, "49": 45, "34": None},
        "teleworking": {"3": 700, "2": 500, "1": 150, "4": 100},
        "workday": {"1": 1400, "10": 30, "3": 0, "5": None},
        "contractType": {"1": 1300},
    }


def test_parse_distinguishes_zero_from_missing(parsed_fixture):
    _, parsed, _ = parsed_fixture
    assert parsed["workday"]["3"] == 0  # la página dice 0
    assert parsed["workday"]["5"] is None  # la página no lo muestra


def test_parse_keeps_raw_texts(parsed_fixture):
    raw_texts, _, raw_aggregation = parsed_fixture
    assert raw_texts["total"] == "1.450 ofertas de trabajo de data engineer"
    assert raw_texts["check-workday--1"] == "(1.400)"
    assert raw_texts["check-workday--5"] is None
    # Las provincias ya no salen del DOM: su raw es el estado embebido, tal cual.
    assert not any(k.startswith("check-province") for k in raw_texts)
    assert raw_aggregation["province"][0] == {"value": "33", "label": "Madrid", "count": 1020}


def test_parse_has_no_derived_values(parsed_fixture):
    _, parsed, _ = parsed_fixture
    assert "Otras provincias" not in parsed["province"]
    assert "Otra jornada" not in parsed["workday"]
    assert set(parsed["contractType"]) == {"1"}


def test_parse_empty_page():
    raw_texts, parsed, raw_aggregation = parse("<html><body></body></html>")
    assert parsed["total"] is None
    assert all(v is None for v in raw_texts.values())
    assert raw_aggregation is None
    assert all(v is None for v in parsed["province"].values())


# --- Estado embebido (window.__INITIAL_PROPS__) ---


def props_script(payload: str) -> str:
    return f"<script>window.__INITIAL_PROPS__ = JSON.parse({payload});</script>"


def test_initial_props_missing_degrades_to_null():
    # Si InfoJobs quita o cambia el script, las provincias quedan a null y el resto se sigue leyendo.
    html = FIXTURE.read_text(encoding="utf-8").replace("window.__INITIAL_PROPS__", "window.__OTRA_COSA__")
    _, parsed, raw_aggregation = parse(html)
    assert raw_aggregation is None
    assert parsed["province"] == {"33": None, "9": None, "49": None, "34": None}
    assert parsed["teleworking"]["3"] == 700


@pytest.mark.parametrize(
    "payload",
    [
        '"{roto"',  # el texto no es JSON
        '"[1, 2]"',  # JSON, pero no un objeto
        '"{\\"aggregation\\": [1]}"',  # aggregation no es un objeto
    ],
)
def test_initial_props_malformed_returns_none(payload):
    assert parse_initial_props(props_script(payload)) is None


def test_initial_props_ignores_decoy_matches():
    # Un texto igual al script (p. ej. en un comentario) no debe tapar al script real.
    decoy = '<!-- window.__INITIAL_PROPS__ = JSON.parse("...") -->'
    real = props_script('"{\\"aggregation\\": {\\"province\\": []}}"')
    assert parse_initial_props(decoy + real) == {"province": []}


def test_aggregation_counts_skips_malformed_items():
    aggregation = {
        "province": [
            {"value": "33", "count": 68},
            {"value": "9", "count": "25"},  # count no entero
            {"value": "49", "count": True},  # bool no es un conteo
            {"count": 4},  # sin value
            "basura",
        ]
    }
    assert aggregation_counts(aggregation, "province") == {"33": 68}
    assert aggregation_counts(aggregation, "city") == {}
    assert aggregation_counts(None, "province") == {}


# --- Captura real (2026-11-28): h1 + barra lateral + estado embebido reducido ---


def test_parse_real_page():
    raw_texts, parsed, raw_aggregation = parse(REAL_FIXTURE.read_text(encoding="utf-8"))
    assert raw_texts["total"] == "124 ofertas de data engineer en todas las ubicaciones"
    assert raw_texts["check-teleworking--3"] == "( 61 )"
    assert parsed == {
        "total": 124,
        # La barra lateral ya no tiene provincias, pero el estado embebido sí.
        "province": {"33": 68, "9": 25, "49": 6, "34": 4},
        "teleworking": {"3": 61, "2": 36, "1": 13, "4": 14},
        # workday--3 no se muestra (InfoJobs oculta los filtros sin resultados).
        "workday": {"1": 122, "10": 1, "3": None, "5": 1},
        "contractType": {"1": 120},
    }


def test_real_page_aggregation_is_complete():
    _, parsed, raw_aggregation = parse(REAL_FIXTURE.read_text(encoding="utf-8"))
    provinces = aggregation_counts(raw_aggregation, "province")
    assert len(provinces) == 15  # distribución completa, no solo las 4 de config
    assert sum(provinces.values()) == parsed["total"]  # cada oferta, exactamente una provincia
    # Las dos fuentes de la página coinciden en los grupos visibles.
    assert aggregation_counts(raw_aggregation, "teleworking") == {"3": 61, "2": 36, "4": 14, "1": 13}
