from ingest.legacy_csv import append_csv, has_data, to_legacy_row

# Primera fila real del CSV (2026-07-25), tal como la escribía el scraper original.
HEADER = (
    "Timestamp,Total_Resultados,Ofertas_Madrid,Ofertas_Barcelona,Ofertas_Valencia,Ofertas_Malaga,"
    "Otras_provincias,Telework: Híbrido,Telework: Solo Teletrabajo,Telework: Presencial,"
    "Telework: Sin especificar,Contratos indefinidos,Contratos no indefinidos,Tipo_Jornada"
)
LINE_2026_07_25 = (
    '2026-07-25,98,70,9,4,3,12,45,32,11,8,92,6,"{""Completa"": 95, ""Indiferente"": 1, '
    '""Parcial - Tarde"": 1, ""Parcial - Indiferente"": 1, ""Otra jornada"": 0}"'
)
PARSED_2026_07_25 = {
    "total": 98,
    "province": {"33": 70, "9": 9, "49": 4, "34": 3},
    "teleworking": {"3": 45, "2": 32, "1": 11, "4": 8},
    "workday": {"1": 95, "10": 1, "3": 1, "5": 1},
    "contractType": {"1": 92},
}


def test_legacy_line_is_byte_identical(tmp_path):
    csv_path = tmp_path / "historico.csv"
    append_csv(to_legacy_row(PARSED_2026_07_25, "2026-07-25"), csv_path)
    assert csv_path.read_text(encoding="utf-8") == f"{HEADER}\n{LINE_2026_07_25}\n"


def test_append_does_not_rewrite_existing(tmp_path):
    csv_path = tmp_path / "historico.csv"
    csv_path.write_text(f"{HEADER}\n{LINE_2026_07_25}\n", encoding="utf-8")
    append_csv(to_legacy_row(PARSED_2026_07_25, "2026-07-26"), csv_path)
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert lines[:2] == [HEADER, LINE_2026_07_25]
    assert lines[2].startswith("2026-07-26,98,")


def test_none_becomes_zero_in_legacy_csv():
    parsed = {
        "total": 10,
        "province": {"33": 10, "9": None, "49": None, "34": None},
        "teleworking": {"3": None, "2": None, "1": None, "4": None},
        "workday": {"1": 10, "10": None, "3": None, "5": None},
        "contractType": {"1": None},
    }
    row = to_legacy_row(parsed, "2026-01-01")
    assert row["Ofertas_Barcelona"] == 0
    assert row["Otras_provincias"] == 0
    assert row["Contratos no indefinidos"] == 10


def test_has_data():
    empty = {
        "total": None,
        "province": {k: None for k in ("33", "9", "49", "34")},
        "teleworking": {k: None for k in ("3", "2", "1", "4")},
        "workday": {k: None for k in ("1", "10", "3", "5")},
        "contractType": {"1": None},
    }
    assert not has_data(to_legacy_row(empty, "2026-01-01"))
    assert has_data(to_legacy_row(PARSED_2026_07_25, "2026-07-25"))
