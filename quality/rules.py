"""Reglas de calidad: funciones puras que reciben datos y devuelven una lista de `Issue`.

Dos niveles:
- Por registro (`R..`): miran un único `parsed`. Pueden invalidar un **grupo** de filtros
  (p. ej. las provincias) sin invalidar el resto del registro.
- De la serie (`S..`): comparan días entre sí (huecos, saltos, días sin cambios).

Severidades:
- error   -> el dato (registro o grupo) no es fiable y no debe pasar a silver.
- warning -> pasa, pero marcado: alguien debería mirarlo.
- info    -> observación esperada (contexto para interpretar el dato), no degrada el veredicto.
"""

from dataclasses import asdict, dataclass
from datetime import date, timedelta

from quality import config

ERROR = "error"
WARNING = "warning"
INFO = "info"

GROUPS = ("province", "teleworking", "workday", "contractType")
WEEKEND_CAPTURE_DAYS = {6, 0}  # domingo y lunes (date.weekday): el cron de las 02:00 UTC captura el fin de semana


@dataclass(frozen=True)
class Issue:
    rule_id: str
    severity: str
    message: str
    group: str | None = None  # None = afecta al registro (o al día) entero

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- por registro


def r01_filtro_gt_total(parsed: dict) -> list[Issue]:
    total = parsed["total"]
    return [
        Issue("R01_filtro_gt_total", ERROR, f"{group}.{fid}={value} supera el total ({total})", group)
        for group in GROUPS
        for fid, value in parsed[group].items()
        if value is not None and value > total
    ]


def r02_suma_grupo_gt_total(parsed: dict) -> list[Issue]:
    total = parsed["total"]
    issues = []
    for group in config.EXCLUSIVE_GROUPS:
        s = sum(v for v in parsed[group].values() if v is not None)
        if s > total:
            issues.append(Issue("R02_suma_grupo_gt_total", ERROR, f"Σ {group}={s} supera el total ({total})", group))
    return issues


def r03_grupo_a_cero(parsed: dict) -> list[Issue]:
    """Un grupo completo a 0 con ofertas en la búsqueda es un 0 falso (el scraper antiguo lo ponía por defecto)."""
    total = parsed["total"]
    if not total:
        return []
    return [
        Issue("R03_grupo_a_cero", ERROR, f"todos los valores de {group} son 0 con total={total} (0 falso)", group)
        for group in GROUPS
        if all(v == 0 for v in parsed[group].values())
    ]


def r04_grupo_ausente(parsed: dict) -> list[Issue]:
    """Todo el grupo es null: el filtro ha desaparecido de la página (cambio en InfoJobs)."""
    if not parsed["total"]:
        return []
    return [
        Issue("R04_grupo_ausente", WARNING, f"ningún filtro de {group} está en la página", group)
        for group in GROUPS
        if all(v is None for v in parsed[group].values())
    ]


def r05_filtro_oculto(parsed: dict) -> list[Issue]:
    """Algún null en un grupo que sí aparece: InfoJobs oculta los filtros con 0 resultados (probable 0 real)."""
    issues = []
    for group in GROUPS:
        values = parsed[group]
        missing = sorted(fid for fid, v in values.items() if v is None)
        if missing and len(missing) < len(values):
            issues.append(
                Issue("R05_filtro_oculto", INFO, f"{group}: IDs {missing} ausentes, probablemente 0 ofertas", group)
            )
    return issues


def r06_teletrabajo_descuadre(parsed: dict) -> list[Issue]:
    total = parsed["total"]
    values = [v for v in parsed["teleworking"].values() if v is not None]
    if not values:
        return []  # grupo ausente: ya lo señala R04
    s = sum(values)
    tolerance = max(config.TELEWORK_TOLERANCE_ABS, config.TELEWORK_TOLERANCE_PCT * total)
    if abs(s - total) > tolerance:
        return [
            Issue(
                "R06_teletrabajo_descuadre",
                WARNING,
                f"Σ teleworking={s} frente a total={total} (tolerancia {tolerance:g})",
                "teleworking",
            )
        ]
    return []


RECORD_RULES = (
    r01_filtro_gt_total,
    r02_suma_grupo_gt_total,
    r03_grupo_a_cero,
    r04_grupo_ausente,
    r05_filtro_oculto,
    r06_teletrabajo_descuadre,
)


def check_record(parsed: dict) -> list[Issue]:
    return [issue for rule in RECORD_RULES for issue in rule(parsed)]


# --------------------------------------------------------------------------- de la serie


def s01_huecos(days: list[date], selected: dict[date, dict | None]) -> dict[date, list[Issue]]:
    """Fechas del rango sin ninguna ejecución válida (o sin fichero en bronze)."""
    issues: dict[date, list[Issue]] = {}
    if not days:
        return issues
    d, last = min(days), max(days)
    while d <= last:
        if selected.get(d) is None:
            issues[d] = [Issue("S01_hueco", WARNING, "sin ninguna ejecución válida este día")]
        d += timedelta(days=1)
    return issues


def s02_s03_contra_dia_anterior(prev: dict, curr: dict, curr_day: date) -> list[Issue]:
    """Compara el `parsed` de un día con el del último día válido anterior."""
    issues = []
    if curr == prev:
        weekend = curr_day.weekday() in WEEKEND_CAPTURE_DAYS
        context = "captura del fin de semana, esperable" if weekend else "día laborable: revisar"
        issues.append(Issue("S02_sin_cambios", INFO, f"idéntico al día válido anterior ({context})"))

    before, now = prev["total"], curr["total"]
    if before and abs(now - before) / before > config.MAX_TOTAL_JUMP_PCT:
        issues.append(
            Issue(
                "S03_salto_total",
                WARNING,
                f"total {before} -> {now} ({(now - before) / before:+.0%}, umbral ±{config.MAX_TOTAL_JUMP_PCT:.0%})",
            )
        )
    return issues


def s04_varias_ok(n_ok: int) -> list[Issue]:
    if n_ok > 1:
        return [Issue("S04_varias_ok_mismo_dia", INFO, f"{n_ok} ejecuciones válidas: silver se queda con una")]
    return []
