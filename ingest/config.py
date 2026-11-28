"""Configuración de la fuente: URL y filtros de la barra lateral de InfoJobs.

Las claves son los IDs que usa InfoJobs en los checkboxes (`check-<filtro>--<id>`).
En bronze se guardan por ID (el dato de la fuente); traducirlos a etiquetas legibles
es una transformación que corresponde a capas posteriores (silver/dbt).
Las etiquetas se mantienen aquí solo para generar el CSV legacy y para el backfill.
"""

SEARCH_URL = "https://www.infojobs.net/ofertas-trabajo/data-engineer"

# filtro de InfoJobs -> {id: etiqueta}
# Grupos que se leen del estado embebido de la página (`window.__INITIAL_PROPS__.aggregation`)
# en lugar de la barra lateral. Desde 2026-11-28 InfoJobs no muestra el filtro de provincias,
# pero sigue enviando sus conteos en ese JSON.
AGGREGATION_GROUPS = ("province",)

FILTERS: dict[str, dict[str, str]] = {
    "province": {
        "33": "Madrid",
        "9": "Barcelona",
        "49": "Valencia",
        "34": "Málaga",
    },
    "teleworking": {
        "3": "Híbrido",
        "2": "Solo Teletrabajo",
        "1": "Presencial",
        "4": "Sin especificar",
    },
    "workday": {
        "1": "Completa",
        "10": "Indiferente",
        "3": "Parcial - Tarde",
        "5": "Parcial - Indiferente",
    },
    "contractType": {
        "1": "Indefinido",
    },
}
