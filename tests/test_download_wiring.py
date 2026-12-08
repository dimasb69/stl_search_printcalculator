# tests/test_download_wiring.py — T23 (M10): cola real conectada a la UI.
# RF-14: máximo 3 descargas simultáneas (una sola cola para toda la ventana).
# RF-15: barra de progreso por descarga en la vista Descargas.
# RF-16: se guarda bajo la raíz configurable de descargas.
# RF-18/RF-20: fallida con error en español y «Reintentar» → resubmit.
# RF-28: pulsar «Descargar» devuelve ya; la descarga corre en el bucle qasync.
import asyncio
import json
from pathlib import Path

import httpx
import pytest
import qasync

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.adapters.makerworld import MakerWorldAdapter
from stlhub.core.config import AppConfig
from stlhub.core.errors import DownloadError
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability
from stlhub.core.vault import VaultSession
from stlhub.ui import app as app_module
from stlhub.ui.app import MainWindow, create_application, setup_loop

VALID_STL = b"""solid tri
  facet normal 0 0 1
    outer loop
      vertex 0 0 0
      vertex 1 0 0
      vertex 0 1 0
    endloop
  endfacet
endsolid tri
"""

# Comportamiento del doble de adaptador (se limpia antes/después de cada test).
BEHAVIOR: dict = {}

# Gate de login de MakerWorld (T29): True → el endpoint devuelve el 403 medido.
GATE: dict = {"blocked": True}


def default_behavior() -> dict:
    return {
        "total": 1,
        "content": VALID_STL,
        "error": None,
        "mid_progress": None,
        "gate": None,
        "sleep": 0.0,
        "started": 0,
        "concurrent": 0,
        "max_concurrent": 0,
    }


@pytest.fixture(autouse=True)
def _clean_behavior():
    BEHAVIOR.clear()
    BEHAVIOR.update(default_behavior())
    GATE["blocked"] = True
    yield
    BEHAVIOR.clear()
    BEHAVIOR.update(default_behavior())
    GATE["blocked"] = True


def make_model(i: int) -> Model3D:
    return Model3D(
        id=f"printables:{1000 + i}",
        title=f"Modelo {i}",
        author="tester",
        platform="Printables",
        download_url="https://cdn.example/files/modelo.stl",
        formats=["stl"],
    )


class UiFakeAdapter(BaseRepositoryAdapter):
    """Doble invitado: N resultados y descarga controlable por `BEHAVIOR`."""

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
        total = BEHAVIOR["total"]
        items = [make_model(i) for i in range(1, total + 1)]
        return Page(
            items=items, page=page, page_size=24, total=total, has_next=False
        )

    async def download(
        self, model: Model3D, dest: Path, *, on_progress=None
    ) -> Path:
        behavior = BEHAVIOR
        behavior["started"] += 1
        behavior["concurrent"] += 1
        behavior["max_concurrent"] = max(
            behavior["max_concurrent"], behavior["concurrent"]
        )
        try:
            if behavior["sleep"]:
                await asyncio.sleep(behavior["sleep"])
            if on_progress is not None and behavior["mid_progress"] is not None:
                on_progress(behavior["mid_progress"])
            if behavior["gate"] is not None:
                await behavior["gate"].wait()
            if behavior["error"] is not None:
                raise behavior["error"]
            dest = Path(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(behavior["content"])
            return dest
        finally:
            behavior["concurrent"] -= 1


# ---------- helpers de bucle qasync (patrón T16/T22) ----------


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


async def wait_for(predicate, timeout: float = 5.0) -> None:
    """Espera activa en el bucle de Qt hasta que `predicate` se cumple."""
    for _ in range(int(timeout / 0.05)):
        if predicate():
            return
        await asyncio.sleep(0.05)
    assert predicate(), "la condición esperada no se cumplió a tiempo"


def make_window(tmp_path: Path) -> MainWindow:
    create_application()  # QApplication única (offscreen) antes de cualquier widget
    return MainWindow(
        adapter_classes=(UiFakeAdapter,),
        vault=VaultSession(path=tmp_path / "vault.enc"),
    )


def use_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: AppConfig(downloads_root=tmp_path / "Descargas"),
    )


async def search(window: MainWindow, query: str = "soporte") -> list:
    window.explorer_view.search_field.setText(query)
    window.explorer_view.search_button.click()
    await wait_for(lambda: window.explorer_view.cards())
    return window.explorer_view.cards()


# ---------- RF-28/RF-16: «Descargar» encola, cambia de vista y no bloquea ----------


def test_download_click_enqueues_row_switches_view_and_returns_immediately(
    tmp_path, monkeypatch
):
    use_root(tmp_path, monkeypatch)
    window = make_window(tmp_path)

    async def scenario():
        cards = await search(window)
        gate = asyncio.Event()
        BEHAVIOR["gate"] = gate

        cards[0].download_button.click()  # RF-28: el clic devuelve YA
        await wait_for(lambda: BEHAVIOR["started"] == 1)

        # la descarga sigue en marcha (gate cerrado) → nada se bloqueó
        assert window.current_view_name() == "downloads"
        rows = window.downloads_view.rows()
        assert len(rows) == 1
        assert rows[0].task.status == "running"
        assert rows[0].progress_bar.value() < 100

        gate.set()
        await wait_for(lambda: rows[0].task.status == "done")
        assert rows[0].progress_bar.value() == 100

        # RF-16: guardado bajo la raíz configurada
        path = Path(rows[0].task.path)
        assert path.is_relative_to(tmp_path / "Descargas" / "Printables")
        assert path.read_bytes() == VALID_STL

    _app, loop = fresh_loop()
    finish(loop, scenario())


# ---------- RF-15: la barra avanza con el progreso de streaming ----------


def test_download_progress_moves_the_bar_to_100(tmp_path, monkeypatch):
    use_root(tmp_path, monkeypatch)
    window = make_window(tmp_path)

    async def scenario():
        cards = await search(window)
        BEHAVIOR["mid_progress"] = 0.5
        gate = asyncio.Event()
        BEHAVIOR["gate"] = gate

        cards[0].download_button.click()
        rows = window.downloads_view.rows()
        await wait_for(
            lambda: rows and rows[0].progress_bar.value() == 50,
            timeout=5.0,
        )
        assert rows[0].task.status == "running"
        assert rows[0].status_label.text() == "Descargando"

        gate.set()
        await wait_for(lambda: rows[0].task.status == "done")
        assert rows[0].progress_bar.value() == 100
        assert rows[0].status_label.text() == "Completada"

    _app, loop = fresh_loop()
    finish(loop, scenario())


# ---------- RF-18/RF-20: fallida con error en español y «Reintentar» ----------


def test_failed_download_shows_error_and_retry_button(tmp_path, monkeypatch):
    use_root(tmp_path, monkeypatch)
    window = make_window(tmp_path)

    async def scenario():
        cards = await search(window)
        BEHAVIOR["error"] = DownloadError(
            "Conexión perdida a mitad de descarga; el archivo parcial se descartó."
        )

        cards[0].download_button.click()
        rows = window.downloads_view.rows()
        await wait_for(lambda: rows and rows[0].task.status == "failed")

        row = rows[0]
        assert row.status_label.text() == "Fallida"
        assert "parcial se descartó" in row.detail_label.text()
        assert not row.retry_button.isHidden()

    _app, loop = fresh_loop()
    finish(loop, scenario())


def test_retry_resubmits_and_completes(tmp_path, monkeypatch):
    use_root(tmp_path, monkeypatch)
    window = make_window(tmp_path)

    async def scenario():
        cards = await search(window)
        BEHAVIOR["error"] = DownloadError("Fallo transitorio de red.")
        cards[0].download_button.click()
        rows = window.downloads_view.rows()
        await wait_for(lambda: rows and rows[0].task.status == "failed")

        # el usuario corrige el problema y pulsa «Reintentar»
        BEHAVIOR["error"] = None
        row = rows[0]
        row.retry_button.click()
        await wait_for(lambda: row.task.status == "done")

        assert row.progress_bar.value() == 100
        assert row.status_label.text() == "Completada"
        assert row.retry_button.isHidden()  # solo las fallidas lo muestran
        path = Path(row.task.path)
        assert path.is_relative_to(tmp_path / "Descargas")
        assert path.read_bytes() == VALID_STL

    _app, loop = fresh_loop()
    finish(loop, scenario())


# ---------- RF-14: nunca más de 3 simultáneas desde la ventana ----------


def test_ui_never_runs_more_than_three_simultaneous_downloads(
    tmp_path, monkeypatch
):
    use_root(tmp_path, monkeypatch)
    window = make_window(tmp_path)
    BEHAVIOR["total"] = 5
    BEHAVIOR["sleep"] = 0.05

    async def scenario():
        cards = await search(window)
        assert len(cards) == 5
        for card in cards:
            card.download_button.click()

        rows = window.downloads_view.rows()
        await wait_for(
            lambda: len(rows) == 5
            and all(r.task.status == "done" for r in rows),
            timeout=10.0,
        )
        assert BEHAVIOR["started"] == 5
        assert BEHAVIOR["max_concurrent"] <= 3  # RF-14

    _app, loop = fresh_loop()
    finish(loop, scenario())


# ---------- T29 (C3): gate de login de MakerWorld → «Fallida» + «Reintentar」 ----------

# Página de búsqueda real (HTML server-side con __NEXT_DATA__), un solo diseño.
MAKERWORLD_SEARCH_HTML = (
    '<html><head><script id="__NEXT_DATA__" type="application/json">'
    + json.dumps(
        {
            "props": {
                "pageProps": {
                    "designs": [
                        {
                            "id": 888,
                            "title": "Phone Stand",
                            "slug": "phone-stand",
                            "designCreator": {"name": "desk_guy"},
                            "cover": "https://cdn.example/stand.png",
                            "license": "CC-BY",
                            "createTime": "2024-02-02T02:02:02Z",
                            "downloadCount": 300,
                        }
                    ],
                    "total": 1,
                }
            }
        }
    )
    + "</script></head><body></body></html>"
)


class GateMakerWorldAdapter(MakerWorldAdapter):
    """MakerWorld REAL con transporte simulado: gate 403 hasta «iniciar sesión».

    Reproduce el gate medido en vivo (sondas T24/T28): el endpoint de descarga
    contesta `403 {"code":1,"error":"Please log in to download models."}`; con
    la sesión abierta devuelve `200 {url, name}` y el CDN el fichero real.
    """

    def __init__(self, credentials=None, transport=None):
        blocked = GATE["blocked"]

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.startswith("/api/v1/design-service/design/"):
                if blocked:
                    return httpx.Response(
                        403,
                        json={"code": 1, "error": "Please log in to download models."},
                    )
                return httpx.Response(
                    200,
                    json={
                        "url": "https://cdn.example/files/phone-stand.stl",
                        "name": "phone-stand",
                    },
                )
            if path == "/en/search/models":
                return httpx.Response(200, text=MAKERWORLD_SEARCH_HTML)
            return httpx.Response(
                200,
                content=VALID_STL,
                headers={"content-length": str(len(VALID_STL))},
            )

        super().__init__(credentials=credentials, transport=httpx.MockTransport(handler))


def test_makerworld_gate_403_shows_failed_row_and_retry_works(tmp_path, monkeypatch):
    """RF-36/RF-20 (T29): gate 403 → «Fallida» en español y «Reintentar» operativo.

    Cadena completa con el adaptador REAL de MakerWorld: búsqueda → «Descargar»
    → gate → fila «Fallida» con el motivo en español (sin el error crudo en
    inglés) → «Reintentar» reencola y termina «Completada» con el fichero.
    """
    use_root(tmp_path, monkeypatch)
    create_application()  # QApplication única (offscreen) antes del widget
    window = MainWindow(
        adapter_classes=(GateMakerWorldAdapter,),
        vault=VaultSession(path=tmp_path / "vault.enc"),
    )

    async def scenario():
        cards = await search(window)
        cards[0].download_button.click()
        rows = window.downloads_view.rows()
        await wait_for(lambda: rows and rows[0].task.status == "failed")

        row = rows[0]
        detail = row.detail_label.text()
        assert row.status_label.text() == "Fallida"
        assert "iniciar sesión" in detail.lower()  # motivo real, en español
        assert "Please log in" not in detail  # sin el error crudo de la plataforma
        assert not row.retry_button.isHidden()

        # «el usuario inicia sesión» → el gate abre y el reintento termina
        GATE["blocked"] = False
        row.retry_button.click()
        await wait_for(lambda: row.task.status == "done")

        assert row.status_label.text() == "Completada"
        assert row.progress_bar.value() == 100
        assert row.retry_button.isHidden()  # solo las fallidas lo muestran
        path = Path(row.task.path)
        assert path.is_relative_to(tmp_path / "Descargas" / "MakerWorld")
        assert path.read_bytes() == VALID_STL

    _app, loop = fresh_loop()
    finish(loop, scenario())
