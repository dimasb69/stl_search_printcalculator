# tests/test_page_open_wiring.py — T49 (C5): apertura de la página del diseño.
# RF-45: clic en el icono de la tarjeta → señal encadenada → opener con la URL
#         EXACTA (inyectado; la serie NUNCA invoca navegador ni red real).
# RF-46: opener False o que lanza → mensaje en español en la barra de estado,
#         cuadrícula/paginación intactas y `bridge.failed` NO emitido.
# RF-28: la apertura es una llamada local al SO en el hilo de Qt (sin await).
# Patrones: test_ui_wiring.py (T22) y test_thumbnail_wiring.py (T39).
import asyncio
from pathlib import Path

import qasync

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability
from stlhub.core.vault import VaultSession
from stlhub.ui.app import MainWindow, create_application, setup_loop
from stlhub.ui.views.explorer import ExplorerView, ModelCard

PAGE_URL = "https://www.printables.com/model/3161-3d-benchy"
OPEN_ERROR_MESSAGE = "No se pudo abrir la página en el navegador."


def make_linked_model() -> Model3D:
    """Modelo con `page_url` (RF-43): aquí SÍ debe existir el icono."""
    return Model3D(
        id="printables:3161",
        title="3D Benchy",
        author="CreativeTools",
        platform="Printables",
        download_url=PAGE_URL,
        page_url=PAGE_URL,
        formats=["stl"],
    )


class LinkedAdapter(BaseRepositoryAdapter):
    """Doble invitado: 25 resultados enlazables (24 por página + «Siguiente»)."""

    platform_name = "Printables"

    def __init__(self, credentials: Credentials | None = None) -> None:
        self.credentials = credentials

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    async def search(self, query: str, page: int) -> Page:
        # 25 resultados: la paginación unificada (RF-8/RF-9) solo habilita
        # «Siguiente ▶» con más de 24 ítems (lección T40).
        items = [make_linked_model()]
        items += [
            Model3D(
                id=f"printables:{3161 + i}",
                title=f"Modelo {i}",
                author="CreativeTools",
                platform="Printables",
                download_url=f"https://www.printables.com/model/{3161 + i}-model-{i}",
                page_url=f"https://www.printables.com/model/{3161 + i}-model-{i}",
                formats=["stl"],
            )
            for i in range(1, 25)
        ]
        return Page(
            items=items,
            page=page,
            page_size=24,
            total=100,
            has_next=True,
        )

    async def download(self, model: Model3D, dest: Path) -> Path:
        return dest


def fresh_loop():
    app = create_application()
    loop = setup_loop(app)
    return app, loop


def finish(loop: qasync.QEventLoop, coro):
    try:
        with loop:
            return loop.run_until_complete(coro)
    finally:
        asyncio.set_event_loop(None)


async def search_and_click(window: MainWindow) -> None:
    """Busca, espera la cuadrícula y pulsa el icono de la tarjeta 0."""
    window.explorer_view.search_field.setText("benchy")
    window.explorer_view.search_button.click()
    for _ in range(250):
        await asyncio.sleep(0.02)
        if window.explorer_view.cards():
            break
    card = window.explorer_view.cards()[0]
    assert card.page_button is not None, "la tarjeta enlazable debe tener icono"
    card.page_button.click()


# ---------- RF-45: la señal lleva la URL exacta ----------


def test_clicking_the_card_link_emits_page_open_requested_with_the_url():
    """RF-45: clic en `page_button` → `page_open_requested` con EXACTAMENTE
    `page_url` (nunca `download_url`); «Descargar» sigue emitiendo su señal."""
    create_application()
    view = ExplorerView()
    view.set_page(
        Page(
            items=[make_linked_model()],
            page=1,
            page_size=24,
            total=1,
            has_next=False,
        )
    )
    seen: list[str] = []
    downloads: list[object] = []
    view.page_open_requested.connect(seen.append)
    view.download_requested.connect(downloads.append)

    card: ModelCard = view.cards()[0]
    assert card.page_button is not None
    card.page_button.click()
    assert seen == [PAGE_URL]

    # Regresión: «Descargar» no se toca (RF-12/RF-35)
    card.download_button.click()
    assert downloads == [card.model]


# ---------- RF-45: apertura con el opener inyectado ----------


def test_window_opens_the_page_url_with_the_injected_opener(tmp_path):
    """RF-45: `MainWindow(..., open_url=fake)` → `fake` recibe `page_url` y,
    al devolver True, NO hay mensaje de error en la barra de estado."""
    opened: list[str] = []

    def fake_open(url: str) -> bool:
        opened.append(url)
        return True

    async def scenario() -> MainWindow:
        window = MainWindow(
            adapter_classes=(LinkedAdapter,),
            vault=VaultSession(path=tmp_path / "vault.enc"),
            open_url=fake_open,
        )
        await search_and_click(window)
        return window

    _app, loop = fresh_loop()
    window = finish(loop, scenario())
    assert opened == [PAGE_URL]
    assert OPEN_ERROR_MESSAGE not in window.statusBar().currentMessage()


# ---------- RF-46: fallo honesto ----------


def test_open_failure_shows_spanish_message_and_keeps_the_view_intact(tmp_path):
    """RF-46/RF-32: opener → False → mensaje en español; cuadrícula y
    paginación operativas y `bridge.failed` NO emitido (sin excepción)."""
    failed: list[BaseException] = []

    async def scenario() -> MainWindow:
        window = MainWindow(
            adapter_classes=(LinkedAdapter,),
            vault=VaultSession(path=tmp_path / "vault.enc"),
            open_url=lambda _url: False,
        )
        window._bridge.failed.connect(failed.append)
        await search_and_click(window)
        return window

    _app, loop = fresh_loop()
    window = finish(loop, scenario())
    assert OPEN_ERROR_MESSAGE in window.statusBar().currentMessage()
    assert window.explorer_view.cards(), "la cuadrícula queda intacta (RF-32)"
    assert window.explorer_view.next_button.isEnabled(), "la paginación sigue operativa"
    assert failed == [], "RF-46 no emite por `bridge.failed`"


def test_open_failure_raising_is_also_caught(tmp_path):
    """RF-46: opener que LANZA → mismo resultado: mensaje ES, vista intacta."""
    failed: list[BaseException] = []

    def exploding_open(url: str) -> bool:
        raise RuntimeError("sin navegador disponible")

    async def scenario() -> MainWindow:
        window = MainWindow(
            adapter_classes=(LinkedAdapter,),
            vault=VaultSession(path=tmp_path / "vault.enc"),
            open_url=exploding_open,
        )
        window._bridge.failed.connect(failed.append)
        await search_and_click(window)
        return window

    _app, loop = fresh_loop()
    window = finish(loop, scenario())
    assert OPEN_ERROR_MESSAGE in window.statusBar().currentMessage()
    assert window.explorer_view.cards()
    assert failed == []
