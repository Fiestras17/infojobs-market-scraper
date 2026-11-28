"""Umbrales de las reglas de calidad, calibrados con el histórico real (2026-07-25 a 2026-11-28).

Centralizados aquí para poder ajustarlos sin tocar la lógica. Si cambian, se sube RULES_VERSION:
el informe se regenera entero desde bronze, así que el histórico se re-evalúa con las reglas nuevas.
"""

from pathlib import Path

RULES_VERSION = 2  # v2: R07_fuentes_discrepan y R08_provincias_incompletas (bronze v2)

REPORT_PATH = Path("data/quality/validation_report.json")

# S03: variación máxima del total respecto al último día válido (histórico: nunca superó ±10 %).
MAX_TOTAL_JUMP_PCT = 0.30

# R06: descuadre tolerado entre la suma de modalidades de teletrabajo y el total
# (histórico: hasta 2 ofertas menos, porque algunas no indican modalidad).
TELEWORK_TOLERANCE_ABS = 3
TELEWORK_TOLERANCE_PCT = 0.05

# S05: horas máximas sin una ejecución `ok` del scraper (cron diario + margen).
FRESHNESS_HOURS = 36

# Grupos cuya suma no puede superar el total (cada oferta pertenece como mucho a un valor).
EXCLUSIVE_GROUPS = ("province", "workday")
