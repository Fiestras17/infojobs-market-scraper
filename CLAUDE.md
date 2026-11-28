# CLAUDE.md

## Contexto del proyecto

Proyecto de portfolio para un puesto de **data engineer**. Parte de un scraper propio de InfoJobs
(`scraper.py`, Playwright) que cada día, vía GitHub Actions (`.github/workflows/pipeline_diario.yml`),
añade una fila de métricas agregadas de la búsqueda "data engineer" a `infojobs_historico_ofertas.csv`
(histórico desde 2026-07-25).

**Objetivo:** usar este scraper como fuente para demostrar un ETL de punta a punta:

ingesta → bronze/raw → validación → Postgres → dbt → orquestación → API/dashboard

## Reglas de trabajo

- Responder siempre en **español**.
- Trabajar **por fases**. Antes de programar cada fase, presentar el plan y esperar aprobación.
- Cada fase en su propia rama (`feature/fase-N-...`) y con su PR; nunca commitear directamente en `main`.
- Explicar las decisiones y los conceptos de ingeniería de datos: el objetivo también es aprender
  y poder defender el proyecto en una entrevista.
- Priorizar la ingeniería de datos (calidad, modelado, orquestación, tests) sobre cualquier capa de LLM.
- Mantener **el scraper propio como fuente**; no sustituirlo por la API oficial de InfoJobs.
- No romper el workflow diario: mientras se migra, el CSV actual se sigue generando.

## Fases

1. **Ingesta + capa bronze** (en curso, plan aprobado; rama `feature/fase-1-bronze`)
2. Validación y calidad de datos
3. Carga en Postgres (en Docker)
4. Modelado con dbt
5. Orquestación
6. API / dashboard

### Fase 1: ingesta y capa bronze (raw) — plan aprobado

Separar la extracción del almacenamiento: guardar lo extraído tal cual, sin modificar e inmutable.

1. **Tres responsabilidades separadas** (paquete `ingest/`, `scraper.py` queda como punto de entrada):
   - `extract(url) -> RawCapture`: solo Playwright. Devuelve HTML en memoria, URL final y estado
     (`ok` / `captcha` / `error`).
   - `parse(html) -> dict`: función **pura** (BeautifulSoup, mismos selectores CSS), sin red ni navegador.
     Devuelve los conteos tal cual aparecen, claves = IDs de InfoJobs, `null` si falta un dato
     (nunca un 0 falso) y **sin derivados** (`Otras provincias`, `no_indefinidos`, `Otra jornada`
     son transformaciones → silver/dbt).
   - Persistencia: `write_bronze(...)` y `append_csv(...)` (CSV legacy idéntico al actual, con derivados).
2. **Bronze**: `data/bronze/ingest_date=YYYY-MM-DD/run_<YYYYMMDDTHHMMSSZ>.json`, creado en modo exclusivo
   (nunca se sobrescribe). Campos: `schema_version`, `source` (`scraper` | `backfill_csv`), `extracted_at`
   (UTC), `url`, `final_url`, `scraper_version` (git sha), `status`, `error`, `raw_texts`, `parsed`.
   También se guardan las ejecuciones fallidas (captcha/error) para tener observabilidad.
   No se guarda el HTML completo (peso en git); `raw_texts` permite re-parsear.
3. **Backfill** (`scripts/backfill_bronze.py`): cada fila del CSV → `run_backfill.json` con
   `source: "backfill_csv"`, `extracted_at: null`; sin derivados. Idempotente: si el fichero existe, se omite.
4. **Tests** (pytest, sin red): limpieza de números ("1.450" → 1450, "(12)" → 12, vacío → None),
   `parse()` sobre HTML fixture en `tests/fixtures/`, escritura bronze y backfill.
5. **Workflow**: commitear `*.csv` y `data/bronze/**`, registrar también ejecuciones con captcha,
   actions actualizadas, `permissions: contents: write`.
6. `.venv/` en `.gitignore`. Rama `feature/fase-1-bronze` + PR.

Conceptos: arquitectura medallion, inmutabilidad del raw, raw sin derivados, `null` vs 0 falso,
observabilidad de fallos, idempotencia del backfill vs bronze append-only, separación de responsabilidades.

## Observaciones pendientes

- En el CSV, 2026-07-25 y 2026-07-26 tienen valores idénticos: posible día repetido. Revisarlo en la fase 2 (validación).
- 2026-11-28: **InfoJobs ha quitado el filtro de provincias de la barra lateral** (el HTML real solo trae
  `check-country`; no hay `check-province--*`). El scraper antiguo guardó 0 en las 4 provincias (0 falso);
  el nuevo parseo deja `null`. Pendiente: decidir cómo recuperar el dato (¿filtro tras elegir país? ¿otra
  fuente en la página?) — tarea aparte de la fase 1. Marcar 2026-11-28 en el CSV como dato inválido en fase 2.
- InfoJobs oculta los filtros con 0 resultados (p. ej. `workday--3` desaparece). En silver, un `null` en un
  filtro que la página sí muestra en otros días puede ser un 0 real: distinguir "filtro ausente" de
  "página rota" (p. ej. si faltan *todos* los de un grupo) en la fase 2.
