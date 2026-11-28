"""Backfill: convierte el histórico del CSV legacy a ficheros bronze.

Cada fila -> data/bronze/ingest_date=<Timestamp>/run_backfill.json

- Idempotente: si el fichero ya existe se omite, así se puede relanzar sin duplicar
  (p. ej. para incorporar los días que el workflow añada al CSV antes del merge).
- Solo se pasan los datos observados; los derivados (otras provincias, no indefinidos,
  otra jornada) se descartan porque son transformaciones.
- `extracted_at` y `raw_texts` quedan a null: el CSV no guarda la hora ni el texto original.
  Ojo: en el CSV un 0 puede ser un fallo de lectura (el scraper antiguo ponía 0 por defecto);
  desde aquí no se puede distinguir, y `source = backfill_csv` lo deja señalado.

Uso: python scripts/backfill_bronze.py [--csv RUTA] [--out DIR]
"""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest.bronze import BRONZE_DIR, SOURCE_BACKFILL, bronze_path, build_record, write_bronze  # noqa: E402
from ingest.config import FILTERS, SEARCH_URL  # noqa: E402
from ingest.extract import STATUS_OK  # noqa: E402
from ingest.legacy_csv import CSV_PATH, CSV_TO_FILTER  # noqa: E402

BACKFILL_VERSION = "legacy_csv"


def row_to_parsed(row: dict) -> dict:
    parsed: dict = {"total": int(row["Total_Resultados"])}
    for filter_name, values in FILTERS.items():
        parsed[filter_name] = {value_id: None for value_id in values}

    for column, (filter_name, value_id) in CSV_TO_FILTER.items():
        parsed[filter_name][value_id] = int(row[column])

    label_to_id = {label: wid for wid, label in FILTERS["workday"].items()}
    for label, value in json.loads(row["Tipo_Jornada"]).items():
        if label in label_to_id:  # "Otra jornada" es derivado: se descarta
            parsed["workday"][label_to_id[label]] = int(value)

    return parsed


def backfill(csv_path: Path, out_dir: Path) -> tuple[int, int]:
    written = skipped = 0
    with open(csv_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            path = bronze_path(out_dir, ingest_date=row["Timestamp"], run_id="backfill")
            if path.exists():
                skipped += 1
                continue
            record = build_record(
                source=SOURCE_BACKFILL,
                url=SEARCH_URL,
                status=STATUS_OK,
                extracted_at=None,
                parsed=row_to_parsed(row),
                version=BACKFILL_VERSION,
            )
            write_bronze(record, path)
            written += 1
    return written, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, default=CSV_PATH)
    parser.add_argument("--out", type=Path, default=BRONZE_DIR)
    args = parser.parse_args()

    written, skipped = backfill(args.csv, args.out)
    print(f"Backfill terminado: {written} escritos, {skipped} ya existían.")


if __name__ == "__main__":
    main()
