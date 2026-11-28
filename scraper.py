"""Punto de entrada de la ingesta diaria (lo ejecuta GitHub Actions).

extract (red) -> parse (puro) -> bronze (siempre) + CSV legacy (solo si ok).
"""

from ingest.bronze import SOURCE_SCRAPER, build_record, write_run
from ingest.config import SEARCH_URL
from ingest.extract import STATUS_ERROR, STATUS_OK, extract
from ingest.legacy_csv import append_csv, has_data, to_legacy_row
from ingest.parse import parse


def run() -> None:
    capture = extract(SEARCH_URL)

    raw_texts, parsed, raw_aggregation = None, None, None
    status, error = capture.status, capture.error
    if capture.status == STATUS_OK:
        raw_texts, parsed, raw_aggregation = parse(capture.html)
        if parsed["total"] is None:
            # Ejecución fallida: se conservan los raw (sirven para depurar), pero no hay `parsed`
            # (contrato: status≠ok ⇒ parsed=null).
            status, error = STATUS_ERROR, "No se encontró el total de ofertas (h1#main-heading)"
            parsed = None

    record = build_record(
        source=SOURCE_SCRAPER,
        url=capture.url,
        status=status,
        extracted_at=capture.extracted_at,
        final_url=capture.final_url,
        error=error,
        raw_texts=raw_texts,
        parsed=parsed,
        raw_aggregation=raw_aggregation,
    )
    path = write_run(record, capture.extracted_at)
    print(f"Bronze: {path} (status={status})")

    if status != STATUS_OK:
        print("Ejecución no válida: no se añade fila al CSV legacy.")
        return

    row = to_legacy_row(parsed, capture.extracted_at.strftime("%Y-%m-%d"))
    if has_data(row):
        append_csv(row)
        print(f"CSV legacy actualizado: {row}")
    else:
        print("Todas las métricas son 0: no se añade fila al CSV legacy.")


if __name__ == "__main__":
    run()
