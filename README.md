# 📊 ETL Pipeline: Mercado Laboral Data Engineering (InfoJobs)
[![Estado de Ingesta Diaria](https://github.com/Fiestras17/infojobs-market-scraper/actions/workflows/pipeline_diario.yml/badge.svg)](https://github.com/Fiestras17/infojobs-market-scraper/actions)

Este repositorio contiene un pipeline automatizado de extracción de datos diseñado para monitorizar diariamente el estado del mercado laboral para el rol de *Data Engineer* en España a través de InfoJobs. 

El proyecto representa la **Capa Bronce** dentro de una arquitectura Medallón, ingiriendo datos complejos y estructurándolos para su posterior análisis y limpieza en un entorno nube (PySpark/Spark SQL).

## 🚀 Arquitectura y Tecnologías
* **Lenguaje:** Python 3.12
* **Extracción (Scraping):** Playwright (Headless Browser)
* **Parseo:** BeautifulSoup (función pura, testeable sin red), Regex
* **Calidad de datos:** Pydantic v2 (contrato) + reglas propias
* **Tests:** pytest
* **Orquestación (CI/CD):** GitHub Actions

## ⚙️ Características Técnicas Destacadas

1. **Evasión de Sistemas Anti-Bot:** Implementación de inyección de scripts nativos (`Object.defineProperty`) para enmascarar la bandera `webdriver` y gestión de *Invisible Challenges* para evitar bloqueos por parte de los sistemas de seguridad perimetral de la web.
2. **Resiliencia en la Nube:** Detección de entorno dinámico. Si el pipeline se topa con un CAPTCHA duro mientras se ejecuta en los servidores sin interfaz (headless) de GitHub Actions, aborta la ejecución de forma limpia para evitar baneos de IP o la ingesta de datos nulos.
3. **Manejo de Datos Anidados:** Extracción de múltiples variables categóricas (como el tipo de jornada o presencialidad) y su empaquetado en diccionarios JSON dentro de las celdas del CSV, preparándolas para un proceso de limpiado dinámico con PySpark/Spark SQL en la Capa Plata.
4. **Implementación de tipo de contrato:** Obtención del tipo de contrato con posibilidad de hacer un PIVOT en la capa de plata.

## 🥉 Capa Bronze
Cada ejecución escribe un fichero JSON inmutable (nunca se sobrescribe), también si falla:

```
data/bronze/ingest_date=YYYY-MM-DD/run_<YYYYMMDDTHHMMSSZ>.json   # ejecuciones del scraper
data/bronze/ingest_date=YYYY-MM-DD/run_backfill.json             # histórico migrado del CSV
```

Contiene metadatos (`schema_version`, `source`, `extracted_at`, `url`, `scraper_version`, `status`: ok/captcha/error),
los textos tal cual (`raw_texts`) y los conteos parseados por ID de InfoJobs (`parsed`), con `null` si un dato
no está en la página y **sin valores derivados** (esos se calculan en capas posteriores).

**Dos fuentes dentro de la misma página.** Desde el 2026-11-28 InfoJobs no muestra el filtro de provincias en la
barra lateral, pero la página sigue enviando los conteos de todas las facetas en su estado embebido
(`window.__INITIAL_PROPS__.aggregation`). Las provincias se leen de ahí (todas, no solo las 4 de `config.py`:
Σ provincias = total); el resto de filtros sigue saliendo de la barra lateral. Si el estado embebido cambia
de formato, las provincias quedan a `null` y el resto de la ingesta sigue funcionando (degradación controlada).

**Versiones del esquema** (bronze es inmutable: los ficheros antiguos no se migran, el lector acepta todas):

| `schema_version` | Cambios |
|---|---|
| 1 | Metadatos + `raw_texts` + `parsed` |
| 2 | Añade `raw_aggregation`: las facetas del estado embebido tal cual (provincias, ciudades, categorías…) |

```
ingest/extract.py   # red (Playwright) -> HTML en memoria + estado
ingest/parse.py     # HTML -> conteos (puro)
ingest/bronze.py    # persistencia bronze
ingest/legacy_csv.py# CSV histórico, se mantiene durante la migración
scripts/backfill_bronze.py  # CSV -> bronze (idempotente)
```

Tests: `pip install -r requirements-dev.txt && pytest`

## ✅ Calidad de datos
El paquete `quality/` valida toda la capa bronze **sin modificarla** y genera
`data/quality/validation_report.json`, un informe derivado y determinista (se regenera entero desde bronze).

```
python -m quality.validate          # genera el informe
python -m quality.validate --gate   # además, exit 1 si la última ejecución no es válida o los datos no son frescos
```

**Contrato** (`quality/contract.py`, Pydantic en modo estricto, v1 y v2 por unión discriminada): tipos, enumerados, conteos `int ≥ 0 | null`,
IDs de filtro conocidos y reglas condicionales (`status=ok` ⇒ hay total; `source=scraper` ⇒ hay `extracted_at`).

**Reglas** (`quality/rules.py`), calibradas con el histórico real:

| ID | Nivel | Severidad | Qué detecta |
|---|---|---|---|
| `C01_contrato` | registro | error | El JSON no cumple el contrato |
| `C02_ruta_inconsistente` | registro | error | La partición o el nombre del fichero no casan con el contenido |
| `R01_filtro_gt_total` | grupo | error | Un filtro supera el total |
| `R02_suma_grupo_gt_total` | grupo | error | Σ provincias o Σ jornadas supera el total |
| `R03_grupo_a_cero` | grupo | error | Todo un grupo a 0 con ofertas: 0 falso |
| `R04_grupo_ausente` | grupo | warning | El filtro ha desaparecido de la página |
| `R05_filtro_oculto` | grupo | info | Algún filtro ausente: InfoJobs oculta los que tienen 0 |
| `R06_teletrabajo_descuadre` | grupo | warning | Σ teletrabajo se aleja del total más de máx(3, 5 %) |
| `R07_fuentes_discrepan` | grupo | warning | La barra lateral y el estado embebido no coinciden (reconciliación; solo v2) |
| `R08_provincias_incompletas` | grupo | warning | Σ de todas las provincias del estado embebido ≠ total (solo v2) |
| `S01_hueco` | día | warning | Día sin ninguna ejecución válida |
| `S02_sin_cambios` | día | info | Igual que el día anterior (domingo/lunes: fin de semana) |
| `S03_salto_total` | día | warning | El total varía más de un 30 % |
| `S04_varias_ok_mismo_dia` | día | info | Varias ejecuciones válidas el mismo día |
| `S05_frescura` | gate | error | Más de 36 h sin ejecución válida del scraper |

**Veredicto por registro** (la cuarentena es un veredicto: bronze no se mueve):

| Veredicto | Qué hará silver |
|---|---|
| `valid` | Pasa tal cual |
| `valid_with_warnings` | Pasa, marcado |
| `partial` | Pasa con los grupos de `invalid_groups` a `null` |
| `invalid` | Cuarentena |
| `failed_run` | No pasa; cuenta para la tasa de éxito del scraper |

Cada día se representa con un único registro: el del scraper antes que el del backfill y, dentro, el más reciente.

## 🔄 Orquestación
El script está automatizado mediante un *cron job* en GitHub Actions (`.github/workflows/pipeline_diario.yml`) que levanta un contenedor Ubuntu diariamente, instala las dependencias, ejecuta el navegador fantasma, valida la calidad y realiza un *auto-commit* del fichero bronze de la ejecución, del informe de calidad y de `infojobs_historico_ofertas.csv` en la rama principal. Después, el *gate* de calidad hace fallar el job (y GitHub envía un email) si la ejecución del día no es válida.

## 📂 Estructura de Datos (Esquema de Salida)
El archivo resultante genera métricas diarias con el siguiente esquema:
* `Timestamp`: Fecha de la ingesta (YYYY-MM-DD). Sin hora al ser una ejecución diaria.
* `Total_Resultados`: Volumen global de ofertas activas.
* `Ofertas_[Provincia]`: Desglose regional (Madrid, Barcelona, Valencia, Málaga, Otras).
* `Telework`: Distribución por modelo de trabajo (Híbrido, 100% Remoto, Presencial).
* `Contrato`: Número de contratos indefinidos y temporales.
* `Tipo_Jornada`: String anidado en formato JSON con la distribución de jornadas.
