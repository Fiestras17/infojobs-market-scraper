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

1. **Ingesta + capa bronze** — terminada (PR #1)
2. **Validación y calidad de datos** (en curso, plan aprobado; rama `feature/fase-2-calidad`)
3. Carga en Postgres (en Docker)
4. Modelado con dbt
5. Orquestación
6. API / dashboard

### Fase 1: ingesta y capa bronze (raw) — terminada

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

### Fase 2: validación y calidad de datos — plan aprobado

Paquete `quality/` que **lee bronze y nunca lo modifica**. Reglas calibradas con el histórico real.

1. **Contrato** (`quality/contract.py`, Pydantic v2, modo estricto) del registro `schema_version: 1`: tipos,
   enumerados, conteos `int ≥ 0 | null`, claves de filtro conocidas y reglas condicionales
   (`status=ok` ⇒ `parsed.total`; `source=scraper` ⇒ `extracted_at`; `status≠ok` ⇒ `parsed=null`).
   Además, la ruta debe ser coherente con el contenido (partición y nombre del fichero).
2. **Reglas** (`quality/rules.py`), funciones puras que devuelven `Issue(rule_id, severity, group, message)`:
   - Por registro: `R01_filtro_gt_total`, `R02_suma_grupo_gt_total`, `R03_grupo_a_cero` (0 falso, error de grupo),
     `R04_grupo_ausente` (warning), `R05_filtro_oculto` (info), `R06_teletrabajo_descuadre` (warning, tolerancia
     máx(3, 5 %)).
   - Serie: `S01_hueco` (warning), `S02_sin_cambios` (info; domingo/lunes = fin de semana), `S03_salto_total`
     (warning, >30 %), `S04_varias_ok_mismo_dia` (info).
   - Operativa (solo en el gate, depende de la hora actual): `S05_frescura` (>36 h sin ejecución ok del scraper).
3. **Veredicto por registro**: `valid` / `valid_with_warnings` / `partial` (grupo inválido → null en silver) /
   `invalid` (cuarentena) / `failed_run` (captcha/error). La cuarentena es un veredicto, no se mueven ficheros.
4. **Informe** `data/quality/validation_report.json`: derivado y determinista (se regenera entero desde bronze),
   con veredictos, issues por día y métricas (tasa de éxito del scraper).
5. **CLI** `python -m quality.validate [--gate]`; resumen Markdown en `$GITHUB_STEP_SUMMARY`.
   Workflow: scraper → validar → commit (bronze + CSV + informe) → gate. El gate falla el job (email de GitHub)
   si la última ejecución del scraper es `invalid`/`failed_run` o si salta la frescura. Primero se guarda, luego se avisa.
6. Tests por regla, veredictos, determinismo y regresión sobre el histórico real. README con el catálogo de reglas.

Fuera del alcance: recuperar el dato de provincias (PR aparte justo después) y aplicar los veredictos (fases 3–4).

## Observaciones pendientes

- ~~2026-07-25 y 2026-07-26 idénticos~~: resuelto. Hay 12 días idénticos al anterior, todos domingo o lunes
  (el cron de las 02:00 UTC captura el fin de semana, sin ofertas nuevas). Es dato real → `S02_sin_cambios` (info).
- ~~Provincias desaparecidas de la barra lateral (2026-11-28)~~: resuelto en `fix/provincias-initial-props`.
  Investigación: el checkbox de España está `disabled` (no hay cascada país → provincias) y `#province_filter`
  es en realidad el slider de experiencia (¡trampa para selectores por id!). El dato sigue en
  `window.__INITIAL_PROPS__.aggregation.province` (15 provincias, mismos IDs, Σ = total). Las provincias se
  leen de ahí; bronze pasa a `schema_version: 2` con `raw_aggregation`; contrato v1|v2; reglas
  `R07_fuentes_discrepan` (reconciliación barra vs estado) y `R08_provincias_incompletas`.
  Irrecuperable: el 2026-11-28 sigue `partial` (0 falso) y los días hasta el merge tendrán provincias `null`.
- `raw_aggregation` trae también ciudades (`city`), categorías y estudios: disponibles para dbt sin re-scrapear.
- La página trae 7 páginas de ofertas (`navigation.totalPages`) con detalle por oferta en el mismo JSON:
  base para la ampliación "detalle de ofertas" si se decide hacerla.
- ~~Distinguir filtro oculto de página rota~~: resuelto en la fase 2. Algún `null` en un grupo presente →
  `R05_filtro_oculto` (info, probable 0 real); todo el grupo `null` → `R04_grupo_ausente` (warning).
  Silver decidirá si convierte el `null` de R05 en 0.
