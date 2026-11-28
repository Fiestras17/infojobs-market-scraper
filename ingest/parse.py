"""Parseo del HTML de resultados de InfoJobs.

Funciones puras: reciben texto/HTML y devuelven datos. Sin red ni navegador,
así se pueden testear con HTML guardado.

Regla clave: si un dato no se encuentra, se devuelve `None`, nunca 0.
"0 ofertas" y "no he podido leerlo" son hechos distintos y bronze debe distinguirlos.
"""

import re

from bs4 import BeautifulSoup

from ingest.config import FILTERS

TOTAL_SELECTOR = "h1#main-heading"
COUNT_SELECTOR = 'label[for="{label_id}"] span.ij-SidebarFilter-filter-label-count'


def clean_count(text: str | None) -> int | None:
    """Convierte un texto de conteo en entero: "1.450" -> 1450, "(12)" -> 12, "" -> None."""
    if text is None:
        return None
    digits = re.findall(r"\d+", text)
    if not digits:
        return None
    return int("".join(digits))


def parse_total(heading: str | None) -> int | None:
    """Extrae el total del encabezado ("1.450 ofertas de ...") usando solo la primera palabra."""
    if not heading or not heading.split():
        return None
    return clean_count(heading.split()[0])


def label_id(filter_name: str, value_id: str) -> str:
    return f"check-{filter_name}--{value_id}"


def _text(soup: BeautifulSoup, selector: str) -> str | None:
    element = soup.select_one(selector)
    if element is None:
        return None
    return element.get_text(" ", strip=True)


def parse(html: str) -> tuple[dict[str, str | None], dict]:
    """Parsea la página de resultados.

    Devuelve:
      - raw_texts: texto tal cual de cada elemento leído (None si no existe). Permite re-parsear.
      - parsed: conteos por filtro e ID de InfoJobs, sin valores derivados.
    """
    soup = BeautifulSoup(html, "html.parser")

    raw_texts: dict[str, str | None] = {"total": _text(soup, TOTAL_SELECTOR)}
    parsed: dict = {"total": parse_total(raw_texts["total"])}

    for filter_name, values in FILTERS.items():
        parsed[filter_name] = {}
        for value_id in values:
            lid = label_id(filter_name, value_id)
            raw = _text(soup, COUNT_SELECTOR.format(label_id=lid))
            raw_texts[lid] = raw
            parsed[filter_name][value_id] = clean_count(raw)

    return raw_texts, parsed
