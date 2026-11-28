from datetime import date

from quality.rules import (
    check_record,
    r01_filtro_gt_total,
    r02_suma_grupo_gt_total,
    r03_grupo_a_cero,
    r04_grupo_ausente,
    r05_filtro_oculto,
    r06_teletrabajo_descuadre,
    r07_fuentes_discrepan,
    r08_provincias_incompletas,
    s01_huecos,
    s02_s03_contra_dia_anterior,
    s04_varias_ok,
)
from tests.quality_helpers import make_parsed


def ids(issues):
    return [(i.rule_id, i.severity, i.group) for i in issues]


def test_clean_record_has_no_issues():
    assert check_record(make_parsed()) == []


def test_r01_filter_greater_than_total():
    issues = r01_filtro_gt_total(make_parsed(total=100, indefinido=101))
    assert ids(issues) == [("R01_filtro_gt_total", "error", "contractType")]


def test_r02_exclusive_group_sum_greater_than_total():
    issues = r02_suma_grupo_gt_total(make_parsed(total=100, province=(60, 30, 10, 5)))
    assert ids(issues) == [("R02_suma_grupo_gt_total", "error", "province")]


def test_r02_ignores_nulls():
    assert r02_suma_grupo_gt_total(make_parsed(total=100, province=(60, None, None, None))) == []


def test_r03_whole_group_at_zero_is_false_zero():
    # Caso real del 2026-11-28: el scraper antiguo guardó 0 en todas las provincias.
    issues = r03_grupo_a_cero(make_parsed(total=124, province=(0, 0, 0, 0)))
    assert ids(issues) == [("R03_grupo_a_cero", "error", "province")]


def test_r03_not_triggered_when_total_is_zero():
    assert r03_grupo_a_cero(make_parsed(total=0, province=(0, 0, 0, 0))) == []


def test_r03_partial_zeros_are_fine():
    assert r03_grupo_a_cero(make_parsed(workday=(95, 0, 0, 5))) == []


def test_r04_whole_group_missing():
    # Lo que dejará el parseo nuevo ahora que InfoJobs ha quitado el filtro de provincias.
    issues = r04_grupo_ausente(make_parsed(province=(None, None, None, None)))
    assert ids(issues) == [("R04_grupo_ausente", "warning", "province")]


def test_r05_some_filters_hidden():
    issues = r05_filtro_oculto(make_parsed(workday=(95, 1, None, 4)))
    assert ids(issues) == [("R05_filtro_oculto", "info", "workday")]
    assert "['3']" in issues[0].message


def test_r05_not_triggered_when_whole_group_missing():
    assert r05_filtro_oculto(make_parsed(province=(None, None, None, None))) == []


def test_r06_small_mismatch_is_tolerated():
    # Histórico real: hasta 2 ofertas sin modalidad.
    assert r06_teletrabajo_descuadre(make_parsed(total=100, teleworking=(40, 30, 20, 8))) == []


def test_r06_big_mismatch_is_warning():
    issues = r06_teletrabajo_descuadre(make_parsed(total=100, teleworking=(40, 30, 10, 5)))
    assert ids(issues) == [("R06_teletrabajo_descuadre", "warning", "teleworking")]


def test_r06_tolerance_scales_with_total():
    # total=200 -> tolerancia 10; descuadre de 8 aceptado
    assert r06_teletrabajo_descuadre(make_parsed(total=200, teleworking=(100, 50, 30, 12))) == []


def test_s01_gaps_inside_range():
    days = [date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 4)]
    selected = {date(2026, 11, 1): {}, date(2026, 11, 2): None, date(2026, 11, 4): {}}
    issues = s01_huecos(days, selected)
    assert sorted(issues) == [date(2026, 11, 2), date(2026, 11, 3)]


def test_s02_unchanged_on_monday_is_weekend():
    p = make_parsed()
    issues = s02_s03_contra_dia_anterior(p, dict(p), date(2026, 11, 23))  # lunes
    assert ids(issues) == [("S02_sin_cambios", "info", None)]
    assert "fin de semana" in issues[0].message


def test_s02_unchanged_on_weekday_asks_for_review():
    p = make_parsed()
    issues = s02_s03_contra_dia_anterior(p, dict(p), date(2026, 11, 25))  # miércoles
    assert "revisar" in issues[0].message


def test_s03_jump():
    issues = s02_s03_contra_dia_anterior(make_parsed(total=100), make_parsed(total=140), date(2026, 11, 25))
    assert ids(issues) == [("S03_salto_total", "warning", None)]


def test_s03_normal_variation():
    assert s02_s03_contra_dia_anterior(make_parsed(total=100), make_parsed(total=125), date(2026, 11, 25)) == []


def test_s04_several_ok_runs():
    assert s04_varias_ok(1) == []
    assert ids(s04_varias_ok(2)) == [("S04_varias_ok_mismo_dia", "info", None)]


def agg(group_counts: dict) -> dict:
    return {g: [{"value": k, "count": v} for k, v in c.items()] for g, c in group_counts.items()}


MATCHING_AGG = agg(
    {
        "province": {"33": 50, "9": 20, "49": 10, "34": 5, "43": 15},  # Σ = 100 = total
        "teleworking": {"3": 40, "2": 30, "1": 20, "4": 10},
        "workday": {"1": 90, "10": 5, "5": 5},  # workday 3 = 0 omitido: InfoJobs no lista los ceros
        "contractType": {"1": 80, "8": 20},
    }
)


def test_check_record_with_matching_sources_is_clean():
    assert check_record(make_parsed(), MATCHING_AGG) == []


def test_r07_sources_disagree():
    aggregation = {**MATCHING_AGG, **agg({"teleworking": {"3": 41, "2": 30, "1": 20, "4": 10}})}
    issues = r07_fuentes_discrepan(make_parsed(), aggregation)
    assert ids(issues) == [("R07_fuentes_discrepan", "warning", "teleworking")]
    assert "3: barra=40 estado=41" in issues[0].message


def test_r07_absent_counts_as_zero_on_both_sides():
    parsed = make_parsed(workday=(90, 5, None, 5))  # barra: workday 3 oculto
    assert r07_fuentes_discrepan(parsed, MATCHING_AGG) == []


def test_r07_skips_v1_records_and_missing_groups():
    assert r07_fuentes_discrepan(make_parsed(), None) == []
    assert r07_fuentes_discrepan(make_parsed(), agg({"province": {"33": 100}})) == []


def test_r08_provinces_must_add_up_to_total():
    aggregation = agg({"province": {"33": 50, "9": 20}})
    issues = r08_provincias_incompletas(make_parsed(total=100), aggregation)
    assert ids(issues) == [("R08_provincias_incompletas", "warning", "province")]
    assert r08_provincias_incompletas(make_parsed(total=100), MATCHING_AGG) == []
    assert r08_provincias_incompletas(make_parsed(), None) == []
