"""Contrato de datos del registro bronze (`schema_version` 1 y 2).

Un contrato es la definición formal de lo que el productor (el scraper) promete escribir y,
por tanto, de lo que los consumidores (silver, Postgres, dbt) pueden asumir. Si un registro no
lo cumple, no se intenta "arreglar": se marca como inválido y queda en cuarentena.

Modo estricto: sin conversiones implícitas ("70" no es un int, True no es 1).

Evolución de esquema: bronze es inmutable, así que los ficheros v1 nunca se migran.
Es el lector el que acepta todas las versiones (unión discriminada por `schema_version`).
- v2 añade `raw_aggregation`: es raw de la fuente, así que el contrato solo exige que sea un objeto
  JSON; su estructura interna la interpreta (con degradación controlada) `ingest.parse`.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, TypeAdapter, ValidationError, model_validator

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


class _BronzeBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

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
    def conditional_rules(self) -> "_BronzeBase":
        if self.source == "scraper" and self.extracted_at is None:
            raise ValueError("source=scraper exige extracted_at")
        if self.status == "ok":
            if self.parsed is None or self.parsed.total is None:
                raise ValueError("status=ok exige parsed.total")
        elif self.parsed is not None:
            raise ValueError(f"status={self.status} no puede tener parsed")
        return self


class BronzeRecordV1(_BronzeBase):
    schema_version: Literal[1]

    @property
    def raw_aggregation(self) -> None:
        return None  # v1 no tenía esta fuente: los lectores tratan igual "no existía" y "no estaba"


class BronzeRecordV2(_BronzeBase):
    schema_version: Literal[2]
    raw_aggregation: dict[str, Any] | None


BronzeRecord = Annotated[BronzeRecordV1 | BronzeRecordV2, Field(discriminator="schema_version")]
_ADAPTER = TypeAdapter(BronzeRecord)


def validate_contract(text: str) -> tuple[BronzeRecordV1 | BronzeRecordV2 | None, str | None]:
    """Valida el JSON de un fichero bronze. Devuelve (registro, None) o (None, motivo del fallo)."""
    try:
        return _ADAPTER.validate_json(text), None
    except ValidationError as e:
        reasons = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '<registro>'}: {err['msg']}" for err in e.errors()
        )
        return None, reasons
