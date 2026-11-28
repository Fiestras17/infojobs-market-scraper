"""Parseo del HTML de resultados de InfoJobs.

Funciones puras: reciben texto/HTML y devuelven datos. Sin red ni navegador,
así se pueden testear con HTML guardado.

Regla clave: si un dato no se encuentra, se devuelve `None`, nunca 0.
"0 ofertas" y "no he podido leerlo" son hechos distintos y bronze debe distinguirlos.

Dos fuentes dentro de la misma página:
- La barra lateral (DOM): total y los filtros visibles (teletrabajo, jornada, contrato).
- El estado embebido `window.__INITIAL_PROPS__` (JSON con el que la web se hidrata): su clave
  `aggregation` trae los conteos de todas las facetas, también las que la barra lateral ya no muestra
  (provincias). Es dato estructurado, así que es más estable que el texto del DOM.
"""

import json
import re

from bs4 import BeautifulSoup

from ingest.config import AGGREGATION_GROUPS, FILTERS

TOTAL_SELECTOR = "h1#main-heading"
COUNT_SELECTOR = 'label[for="{label_id}"] span.ij-SidebarFilter-filter-label-count'

# window.__INITIAL_PROPS__ = JSON.parse("...")  -> literal de string de JS con el JSON escapado dentro
_INITIAL_PROPS_RE = re.compile(r'window\.__INITIAL_PROPS__\s*=\s*JSON\.parse\(("(?:[^"\\]|\\.)*")\)', re.S)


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


def parse_initial_props(html: str) -> dict | None:
    """Devuelve `aggregation` del estado embebido, o None si no está o no se puede leer.

    Nunca lanza excepción: si InfoJobs cambia el formato, los grupos que dependen de esta fuente
    quedan a null (degradación controlada) y el resto del parseo sigue funcionando.
    """
    # Puede haber coincidencias que no son el script (p. ej. el texto en un comentario):
    # se usa la primera que se decodifica en un objeto con `aggregation`.
    for match in _INITIAL_PROPS_RE.finditer(html):
        try:
            props = json.loads(json.loads(match.group(1)))  # literal JS -> texto JSON -> dict
        except (json.JSONDecodeError, TypeError):
            continue
        aggregation = props.get("aggregation") if isinstance(props, dict) else None
        if isinstance(aggregation, dict):
            return aggregation
    return None


def aggregation_counts(aggregation: dict | None, group: str) -> dict[str, int]:
    """{id: count} de una faceta. Ignora entradas mal formadas en vez de fallar."""
    items = (aggregation or {}).get(group)
    if not isinstance(items, list):
        return {}
    return {
        str(item["value"]): item["count"]
        for item in items
        if isinstance(item, dict)
        and "value" in item
        and isinstance(item.get("count"), int)
        and not isinstance(item.get("count"), bool)
    }


def parse(html: str) -> tuple[dict[str, str | None], dict, dict | None]:
    """Parsea la página de resultados.

    Devuelve:
      - raw_texts: texto tal cual de cada elemento leído del DOM (None si no existe). Permite re-parsear.
      - parsed: conteos por filtro e ID de InfoJobs, sin valores derivados.
      - raw_aggregation: las facetas del estado embebido tal cual (None si no está).
    """
    soup = BeautifulSoup(html, "html.parser")
    raw_aggregation = parse_initial_props(html)

    raw_texts: dict[str, str | None] = {"total": _text(soup, TOTAL_SELECTOR)}
    parsed: dict = {"total": parse_total(raw_texts["total"])}

    for filter_name, values in FILTERS.items():
        if filter_name in AGGREGATION_GROUPS:
            # Una provincia ausente queda en None (no 0): que sea un 0 real lo decide silver.
            counts = aggregation_counts(raw_aggregation, filter_name)
            parsed[filter_name] = {value_id: counts.get(value_id) for value_id in values}
            continue
        parsed[filter_name] = {}
        for value_id in values:
            lid = label_id(filter_name, value_id)
            raw = _text(soup, COUNT_SELECTOR.format(label_id=lid))
            raw_texts[lid] = raw
            parsed[filter_name][value_id] = clean_count(raw)

    return raw_texts, parsed, raw_aggregation
