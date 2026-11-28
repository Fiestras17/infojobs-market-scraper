"""Valida toda la capa bronze y genera el informe de calidad.

    python -m quality.validate            # escribe data/quality/validation_report.json
    python -m quality.validate --gate     # además, falla (exit 1) si la última ejecución no es válida

El informe es un artefacto **derivado y determinista**: se regenera entero desde bronze en cada
ejecución (sin estado, sin la hora actual), así que dos ejecuciones sobre el mismo bronze dan el
mismo fichero. La cuarentena es un veredicto en el informe: bronze no se mueve ni se modifica.

La frescura (S05) depende de la hora actual, así que no va al informe: la comprueba el gate.
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ingest.bronze import BRONZE_DIR, SOURCE_SCRAPER
from quality import config
from quality.contract import BronzeRecord, validate_contract
from quality.rules import ERROR, WARNING, Issue, check_record, s01_huecos, s02_s03_contra_dia_anterior, s04_varias_ok

VALID = "valid"
VALID_WITH_WARNINGS = "valid_with_warnings"
PARTIAL = "partial"
INVALID = "invalid"
FAILED_RUN = "failed_run"

# Veredictos cuyo dato puede pasar a silver (los grupos de `invalid_groups` irán a null).
USABLE = (VALID, VALID_WITH_WARNINGS, PARTIAL)


@dataclass
class RecordResult:
    path: str
    ingest_date: date
    record: BronzeRecord | None
    issues: list[Issue] = field(default_factory=list)

    @property
    def invalid_groups(self) -> list[str]:
        return sorted({i.group for i in self.issues if i.severity == ERROR and i.group})

    @property
    def verdict(self) -> str:
        if any(i.severity == ERROR and i.group is None for i in self.issues):
            return INVALID
        if self.record.status != "ok":
            return FAILED_RUN
        if self.invalid_groups:
            return PARTIAL
        if any(i.severity == WARNING for i in self.issues):
            return VALID_WITH_WARNINGS
        return VALID

    def to_dict(self) -> dict:
        r = self.record
        return {
            "path": self.path,
            "ingest_date": self.ingest_date.isoformat(),
            "source": r.source if r else None,
            "status": r.status if r else None,
            "extracted_at": r.extracted_at.strftime("%Y-%m-%dT%H:%M:%SZ") if r and r.extracted_at else None,
            "verdict": self.verdict,
            "invalid_groups": self.invalid_groups,
            "issues": [i.to_dict() for i in self.issues],
        }


# --------------------------------------------------------------------------- registros


def _path_issues(path: Path, ingest_date: date, record: BronzeRecord) -> list[Issue]:
    """La ruta (partición y nombre) debe ser coherente con el contenido del registro."""
    if record.source == SOURCE_SCRAPER:
        ts = record.extracted_at.astimezone(timezone.utc)
        expected = (ts.date(), f"run_{ts.strftime('%Y%m%dT%H%M%SZ')}.json")
    else:
        expected = (ingest_date, "run_backfill.json")
    if (ingest_date, path.name) != expected:
        return [Issue("C02_ruta_inconsistente", ERROR, f"se esperaba ingest_date={expected[0]}/{expected[1]}")]
    return []


def validate_file(path: Path, base_dir: Path) -> RecordResult:
    rel = path.relative_to(base_dir).as_posix()
    partition = path.parent.name
    if not partition.startswith("ingest_date="):
        raise ValueError(f"{rel}: fichero fuera de una partición ingest_date=")
    ingest_date = date.fromisoformat(partition.removeprefix("ingest_date="))

    record, reason = validate_contract(path.read_text(encoding="utf-8"))
    if record is None:
        return RecordResult(rel, ingest_date, None, [Issue("C01_contrato", ERROR, reason)])

    issues = _path_issues(path, ingest_date, record)
    if record.status == "ok":
        issues += check_record(record.parsed.model_dump(), record.raw_aggregation)
    return RecordResult(rel, ingest_date, record, issues)


def load_results(base_dir: Path = BRONZE_DIR) -> list[RecordResult]:
    return [validate_file(p, base_dir) for p in sorted(Path(base_dir).glob("ingest_date=*/*.json"))]


# --------------------------------------------------------------------------- días


def _priority(result: RecordResult) -> tuple:
    """Qué registro representa a un día: scraper antes que backfill y, dentro, el más reciente.

    Es la misma regla de deduplicación que aplicará silver (fase 4).
    """
    r = result.record
    return (r.source == SOURCE_SCRAPER, r.extracted_at or datetime.min.replace(tzinfo=timezone.utc))


def _usable_data(result: RecordResult) -> dict:
    """El `parsed` tal como lo verá silver: los grupos inválidos pasan a null."""
    data = result.record.parsed.model_dump()
    for group in result.invalid_groups:
        data[group] = {fid: None for fid in data[group]}
    return data


def check_days(results: list[RecordResult]) -> list[dict]:
    by_day: dict[date, list[RecordResult]] = defaultdict(list)
    for res in results:
        by_day[res.ingest_date].append(res)

    selected: dict[date, RecordResult | None] = {}
    for d, day_results in by_day.items():
        usable = [r for r in day_results if r.verdict in USABLE]
        selected[d] = max(usable, key=_priority) if usable else None

    issues: dict[date, list[Issue]] = defaultdict(list)
    for d, found in s01_huecos(list(by_day), selected).items():
        issues[d] += found

    prev: RecordResult | None = None
    for d in sorted(selected):
        curr = selected[d]
        if curr is None:
            continue
        issues[d] += s04_varias_ok(sum(r.verdict in USABLE for r in by_day[d]))
        if prev is not None:
            issues[d] += s02_s03_contra_dia_anterior(_usable_data(prev), _usable_data(curr), d)
        prev = curr

    all_days = sorted(set(by_day) | set(issues))
    return [
        {
            "date": d.isoformat(),
            "selected_record": selected[d].path if selected.get(d) else None,
            "issues": [i.to_dict() for i in issues.get(d, [])],
        }
        for d in all_days
    ]


# --------------------------------------------------------------------------- informe


def build_report(results: list[RecordResult]) -> dict:
    records = [r.to_dict() for r in results]
    days = check_days(results)

    scraper_runs = Counter(r["status"] for r in records if r["source"] == SOURCE_SCRAPER)
    n_scraper = sum(scraper_runs.values())
    rule_counts = Counter(i["rule_id"] for item in records + days for i in item["issues"])

    return {
        "rules_version": config.RULES_VERSION,
        "summary": {
            "records": len(records),
            "records_by_source": dict(sorted(Counter(r["source"] for r in records).items(), key=str)),
            "records_by_verdict": dict(sorted(Counter(r["verdict"] for r in records).items())),
            "scraper_runs_by_status": dict(sorted(scraper_runs.items())),
            "scraper_success_rate": round(scraper_runs["ok"] / n_scraper, 4) if n_scraper else None,
            "days": len(days),
            "days_without_valid_data": sum(d["selected_record"] is None for d in days),
            "issues_by_rule": dict(sorted(rule_counts.items())),
        },
        "records": records,
        "days": days,
    }


def write_report(report: dict, path: Path = config.REPORT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------- gate


def gate(results: list[RecordResult], now: datetime) -> list[str]:
    """Comprobaciones operativas para el workflow diario. Devuelve los motivos de fallo (vacío = OK)."""
    runs = [r for r in results if r.record and r.record.source == SOURCE_SCRAPER]
    failures = []

    if runs:
        last = max(runs, key=lambda r: r.record.extracted_at)
        if last.verdict in (INVALID, FAILED_RUN):
            detail = last.record.error or "; ".join(i.message for i in last.issues if i.severity == ERROR)
            failures.append(f"Última ejecución {last.path}: {last.verdict} ({last.record.status}) {detail}".strip())

    ok_times = [r.record.extracted_at for r in runs if r.verdict in USABLE]
    if not ok_times:
        failures.append("S05_frescura: no hay ninguna ejecución válida del scraper")
    elif now - max(ok_times) > timedelta(hours=config.FRESHNESS_HOURS):
        failures.append(
            f"S05_frescura: la última ejecución válida es de {max(ok_times):%Y-%m-%d %H:%M} UTC "
            f"(más de {config.FRESHNESS_HOURS} h)"
        )

    # Registros con el contrato roto en cualquier parte de bronze: siempre es un bug que hay que mirar.
    broken = [r.path for r in results if r.verdict == INVALID]
    if broken:
        failures.append(f"Registros inválidos en bronze: {', '.join(broken)}")
    return failures


# --------------------------------------------------------------------------- salida


def to_markdown(report: dict, failures: list[str] | None) -> str:
    s = report["summary"]
    rate = s["scraper_success_rate"]
    lines = [
        "## Calidad de datos (bronze)",
        "",
        f"- Registros: **{s['records']}** {s['records_by_source']}",
        f"- Veredictos: {s['records_by_verdict']}",
        f"- Ejecuciones del scraper: {s['scraper_runs_by_status'] or 'ninguna'}"
        + (f" — tasa de éxito **{rate:.0%}**" if rate is not None else ""),
        f"- Días: {s['days']} ({s['days_without_valid_data']} sin dato válido)",
        "",
        "| Regla | Nº |",
        "|---|---|",
        *(f"| `{rule}` | {n} |" for rule, n in s["issues_by_rule"].items()),
    ]
    attention = [r for r in report["records"] if r["verdict"] in (INVALID, PARTIAL, FAILED_RUN)]
    if attention:
        lines += ["", "### Registros que requieren atención", ""]
        lines += [f"- `{r['path']}`: **{r['verdict']}** {r['invalid_groups'] or ''}" for r in attention]
    if failures is not None:
        lines += ["", "### Gate", ""]
        lines += [f"- ❌ {f}" for f in failures] if failures else ["- ✅ OK"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valida la capa bronze y genera el informe de calidad.")
    parser.add_argument("--bronze", type=Path, default=BRONZE_DIR)
    parser.add_argument("--out", type=Path, default=config.REPORT_PATH)
    parser.add_argument("--gate", action="store_true", help="falla si la última ejecución no es válida")
    args = parser.parse_args(argv)

    results = load_results(args.bronze)
    report = build_report(results)
    write_report(report, args.out)
    failures = gate(results, datetime.now(timezone.utc)) if args.gate else None

    summary = to_markdown(report, failures)
    print(summary)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary)
    print(f"Informe: {args.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
