"""Capa bronze: un fichero JSON por ejecución, append-only e inmutable.

Ruta: data/bronze/ingest_date=YYYY-MM-DD/run_<YYYYMMDDTHHMMSSZ>.json

- Particionado tipo Hive (`clave=valor`) para que motores como Spark/DuckDB lo lean por partición.
- Escritura en modo exclusivo ("x"): si el fichero existe, falla en vez de sobrescribir.
- Se guardan también las ejecuciones fallidas (captcha/error): son información de calidad.

Versiones del esquema (los ficheros antiguos nunca se reescriben; el lector acepta todas):
- v1: metadatos + raw_texts + parsed.
- v2: añade `raw_aggregation` (facetas del estado embebido de la página, tal cual).
"""

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 2
BRONZE_DIR = Path("data/bronze")

SOURCE_SCRAPER = "scraper"
SOURCE_BACKFILL = "backfill_csv"


def scraper_version() -> str:
    """Commit del código que generó el dato (trazabilidad / linaje)."""
    sha = os.getenv("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        return "unknown"


def build_record(
    *,
    source: str,
    url: str,
    status: str,
    extracted_at: datetime | None,
    final_url: str | None = None,
    error: str | None = None,
    raw_texts: dict | None = None,
    parsed: dict | None = None,
    raw_aggregation: dict | None = None,
    version: str | None = None,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "extracted_at": extracted_at.strftime("%Y-%m-%dT%H:%M:%SZ") if extracted_at else None,
        "url": url,
        "final_url": final_url,
        "scraper_version": version if version is not None else scraper_version(),
        "status": status,
        "error": error,
        "raw_texts": raw_texts,
        "parsed": parsed,
        "raw_aggregation": raw_aggregation,
    }


def bronze_path(base_dir: Path, ingest_date: str, run_id: str) -> Path:
    return Path(base_dir) / f"ingest_date={ingest_date}" / f"run_{run_id}.json"


def write_bronze(record: dict, path: Path) -> Path:
    """Escribe el registro. Lanza FileExistsError si ya existe (inmutabilidad)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def write_run(record: dict, extracted_at: datetime, base_dir: Path = BRONZE_DIR) -> Path:
    """Escribe una ejecución del scraper, nombrada por su timestamp UTC."""
    path = bronze_path(
        base_dir,
        ingest_date=extracted_at.strftime("%Y-%m-%d"),
        run_id=extracted_at.strftime("%Y%m%dT%H%M%SZ"),
    )
    return write_bronze(record, path)
