"""CSV legacy (`infojobs_historico_ofertas.csv`): se sigue generando igual que antes
mientras dura la migración, para no romper a sus consumidores.

Aquí sí se calculan los derivados (otras provincias, no indefinidos, otra jornada)
y los `None` se convierten a 0, que es el comportamiento histórico del CSV.
"""

import csv
import json
from pathlib import Path

from ingest.config import FILTERS

CSV_PATH = Path("infojobs_historico_ofertas.csv")

COLUMNS = [
    "Timestamp",
    "Total_Resultados",
    "Ofertas_Madrid",
    "Ofertas_Barcelona",
    "Ofertas_Valencia",
    "Ofertas_Malaga",
    "Otras_provincias",
    "Telework: Híbrido",
    "Telework: Solo Teletrabajo",
    "Telework: Presencial",
    "Telework: Sin especificar",
    "Contratos indefinidos",
    "Contratos no indefinidos",
    "Tipo_Jornada",
]

# columna del CSV -> (filtro, id de InfoJobs). Lo usa también el backfill para el camino inverso.
CSV_TO_FILTER = {
    "Ofertas_Madrid": ("province", "33"),
    "Ofertas_Barcelona": ("province", "9"),
    "Ofertas_Valencia": ("province", "49"),
    "Ofertas_Malaga": ("province", "34"),
    "Telework: Híbrido": ("teleworking", "3"),
    "Telework: Solo Teletrabajo": ("teleworking", "2"),
    "Telework: Presencial": ("teleworking", "1"),
    "Telework: Sin especificar": ("teleworking", "4"),
    "Contratos indefinidos": ("contractType", "1"),
}


def _n(value: int | None) -> int:
    return 0 if value is None else value


def to_legacy_row(parsed: dict, date: str) -> dict:
    total = _n(parsed["total"])
    row: dict = {"Timestamp": date, "Total_Resultados": total}

    for column, (filter_name, value_id) in CSV_TO_FILTER.items():
        row[column] = _n(parsed[filter_name][value_id])

    provinces = sum(_n(v) for v in parsed["province"].values())
    row["Otras_provincias"] = total - provinces
    row["Contratos no indefinidos"] = total - row["Contratos indefinidos"]

    workday = {label: _n(parsed["workday"][wid]) for wid, label in FILTERS["workday"].items()}
    workday["Otra jornada"] = total - sum(workday.values())
    row["Tipo_Jornada"] = json.dumps(workday, ensure_ascii=False)

    return {c: row[c] for c in COLUMNS}


def has_data(row: dict) -> bool:
    """Misma condición que el scraper original: guardar solo si alguna métrica es > 0."""
    return any(isinstance(v, int) and v > 0 for k, v in row.items() if k != "Timestamp")


def append_csv(row: dict, path: Path = CSV_PATH) -> None:
    """Añade una fila al final sin reescribir el fichero."""
    exists = Path(path).exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        if not exists:
            writer.writeheader()
        writer.writerow(row)
