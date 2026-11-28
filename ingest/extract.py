"""Extracción: solo red/navegador. Devuelve el HTML en memoria y el estado de la ejecución.

No parsea ni persiste nada: eso permite testear el parseo sin red y decidir
dónde guardar sin tocar la lógica de scraping.
"""

import os
from dataclasses import dataclass
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

from ingest.parse import TOTAL_SELECTOR

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
SIDEBAR_COUNT_SELECTOR = "span.ij-SidebarFilter-filter-label-count"
MANUAL_CAPTCHA_WAIT_MS = 25_000

STATUS_OK = "ok"
STATUS_CAPTCHA = "captcha"
STATUS_ERROR = "error"


@dataclass
class RawCapture:
    url: str
    extracted_at: datetime
    status: str
    final_url: str | None = None
    html: str | None = None
    error: str | None = None


def is_captcha_url(url: str) -> bool:
    url = url.lower()
    return "captcha" in url or "challenge" in url


def extract(url: str, headless: bool | None = None) -> RawCapture:
    """Abre la página de resultados y devuelve su HTML.

    En CI (headless) un CAPTCHA aborta la extracción; en local se da tiempo a resolverlo a mano.
    Nunca lanza excepción: cualquier fallo queda reflejado en `status` y `error`.
    """
    is_ci = os.getenv("CI") == "true"
    if headless is None:
        headless = is_ci
    capture = RawCapture(url=url, extracted_at=datetime.now(timezone.utc), status=STATUS_ERROR)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=headless,
                args=["--disable-blink-features=AutomationControlled"],
            )
            try:
                context = browser.new_context(
                    user_agent=USER_AGENT, viewport={"width": 1920, "height": 1080}
                )
                page = context.new_page()
                page.add_init_script(
                    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
                )

                print(f"Abriendo {url} ...")
                page.goto(url)
                page.wait_for_timeout(5000)  # deja pasar el challenge invisible
                _accept_cookies(page)

                if is_captcha_url(page.url):
                    if is_ci:
                        print("CAPTCHA bloqueante en CI: se aborta la extracción.")
                        capture.final_url = page.url
                        capture.status = STATUS_CAPTCHA
                        return capture
                    print("CAPTCHA detectado: tienes 25 segundos para resolverlo a mano.")
                    page.wait_for_timeout(MANUAL_CAPTCHA_WAIT_MS)
                    if is_captcha_url(page.url):
                        capture.final_url = page.url
                        capture.status = STATUS_CAPTCHA
                        return capture

                page.locator(TOTAL_SELECTOR).wait_for(state="visible", timeout=10_000)
                try:
                    page.locator(SIDEBAR_COUNT_SELECTOR).first.wait_for(state="visible", timeout=5_000)
                except Exception:
                    # Sin filtros visibles el parseo devolverá None en esos campos.
                    print("Aviso: no se han encontrado contadores de la barra lateral.")

                capture.final_url = page.url
                capture.html = page.content()
                capture.status = STATUS_OK
            finally:
                browser.close()
    except Exception as e:  # noqa: BLE001 - el fallo se registra en bronze, no se pierde
        capture.status = STATUS_ERROR
        capture.error = f"{type(e).__name__}: {e}"
        print(f"Error en la extracción: {capture.error}")

    return capture


def _accept_cookies(page) -> None:
    try:
        button = page.locator(
            'button:has-text("Aceptar"), button:has-text("Consentir"), '
            'button:has-text("Aceptar y continuar")'
        )
        if button.count() > 0:
            button.first.click()
            page.wait_for_timeout(1000)
    except Exception:
        pass
