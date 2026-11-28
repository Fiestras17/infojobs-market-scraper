from pathlib import Path

import pytest

from ingest.parse import clean_count, parse, parse_total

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
    _, parsed = parsed_fixture
    assert parsed == {
        "total": 1450,
        "province": {"33": 1020, "9": 210, "49": 45, "34": None},
        "teleworking": {"3": 700, "2": 500, "1": 150, "4": 100},
        "workday": {"1": 1400, "10": 30, "3": 0, "5": None},
        "contractType": {"1": 1300},
    }


def test_parse_distinguishes_zero_from_missing(parsed_fixture):
    _, parsed = parsed_fixture
    assert parsed["workday"]["3"] == 0  # la página dice 0
    assert parsed["workday"]["5"] is None  # la página no lo muestra


def test_parse_keeps_raw_texts(parsed_fixture):
    raw_texts, _ = parsed_fixture
    assert raw_texts["total"] == "1.450 ofertas de trabajo de data engineer"
    assert raw_texts["check-province--33"] == "(1.020)"
    assert raw_texts["check-province--34"] is None


def test_parse_has_no_derived_values(parsed_fixture):
    _, parsed = parsed_fixture
    assert "Otras provincias" not in parsed["province"]
    assert "Otra jornada" not in parsed["workday"]
    assert set(parsed["contractType"]) == {"1"}


def test_parse_empty_page():
    raw_texts, parsed = parse("<html><body></body></html>")
    assert parsed["total"] is None
    assert all(v is None for v in raw_texts.values())


# --- Captura real (2026-11-28), recortada a h1 + barra lateral ---


def test_parse_real_page():
    raw_texts, parsed = parse(REAL_FIXTURE.read_text(encoding="utf-8"))
    assert raw_texts["total"] == "124 ofertas de data engineer en todas las ubicaciones"
    assert raw_texts["check-teleworking--3"] == "( 61 )"
    assert parsed == {
        "total": 124,
        # InfoJobs retiró el filtro de provincias: null, no un 0 falso.
        "province": {"33": None, "9": None, "49": None, "34": None},
        "teleworking": {"3": 61, "2": 36, "1": 13, "4": 14},
        # workday--3 no se muestra (InfoJobs oculta los filtros sin resultados).
        "workday": {"1": 122, "10": 1, "3": None, "5": 1},
        "contractType": {"1": 120},
    }
