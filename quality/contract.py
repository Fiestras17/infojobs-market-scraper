"""Contrato de datos del registro bronze (`schema_version: 1`).

Un contrato es la definición formal de lo que el productor (el scraper) promete escribir y,
por tanto, de lo que los consumidores (silver, Postgres, dbt) pueden asumir. Si un registro no
lo cumple, no se intenta "arreglar": se marca como inválido y queda en cuarentena.

Modo estricto: sin conversiones implícitas ("70" no es un int, True no es 1).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeInt, ValidationError, model_validator

from ingest.config import FILTERS

Count = NonNegativeInt | None


class Parsed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    total: Count
    province: dict[str, Count]
    teleworking: dict[str, Count]
    workday: dict[str, Count]
    contractType: dict[str, Count]

    @model_validator(mode="after")
    def known_filter_ids(self) -> "Parsed":
        for group, ids in FILTERS.items():
            got = set(getattr(self, group))
            if got != set(ids):
                raise ValueError(f"{group}: IDs {sorted(got)} distintos de los esperados {sorted(ids)}")
        return self


class BronzeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    source: Literal["scraper", "backfill_csv"]
    extracted_at: datetime | None
    url: str
    final_url: str | None
    scraper_version: str
    status: Literal["ok", "captcha", "error"]
    error: str | None
    raw_texts: dict[str, str | None] | None
    parsed: Parsed | None

    @model_validator(mode="after")
    def conditional_rules(self) -> "BronzeRecord":
        if self.source == "scraper" and self.extracted_at is None:
            raise ValueError("source=scraper exige extracted_at")
        if self.status == "ok":
            if self.parsed is None or self.parsed.total is None:
                raise ValueError("status=ok exige parsed.total")
        elif self.parsed is not None:
            raise ValueError(f"status={self.status} no puede tener parsed")
        return self


def validate_contract(text: str) -> tuple[BronzeRecord | None, str | None]:
    """Valida el JSON de un fichero bronze. Devuelve (registro, None) o (None, motivo del fallo)."""
    try:
        return BronzeRecord.model_validate_json(text), None
    except ValidationError as e:
        reasons = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '<registro>'}: {err['msg']}" for err in e.errors()
        )
        return None, reasons
