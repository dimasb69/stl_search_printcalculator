# src/stlhub/ui/app.py — arranque de STL-Hub Unified (spec 001, T16)
# RF-28: el bucle asyncio se integra en el de Qt con qasync → la red y las
#        descargas corren sin bloquear el hilo de la interfaz.
# RF-29: tema nativo del SO (claro/oscuro y controles nativos): NO se fuerza
#        estilo ni paleta propios.
# Ventana: 3 vistas navegables (Explorador, Descargas, Bóveda/Config, RF-30).
# T22 (M9): la ventana CABLEA la UI con el núcleo — búsqueda → `parallel_search`,
#        bóveda → `test_connection`/vault, configuración → `save_config`.
from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from uuid import uuid4

import httpx
import qasync
from PySide6.QtCore import QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from stlhub.core.adapters import ADAPTER_CLASSES
from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.config import AppConfig, load_config, save_config
from stlhub.core.download import DownloadQueue, build_download_worker
from stlhub.core.errors import StlHubError, VaultError, to_user_message
from stlhub.core.models import Credentials, DownloadTask, Model3D, Page
from stlhub.core.printing_cost import PrintCostInputs
from stlhub.core.search import (
    SearchOutcome,
    no_results_message,
    parallel_search,
    unified_page,
)
from stlhub.core.thumbnails import ThumbnailCache, fetch_thumbnail
from stlhub.core.vault import VaultSession, test_connection
from stlhub.ui.bridge import Bridge
from stlhub.ui.views.calculator import CalculatorWindow
from stlhub.ui.views.downloads import DownloadsView
from stlhub.ui.views.explorer import ExplorerView
from stlhub.ui.views.vault_view import VaultView

APP_NAME = "STL-Hub Unified"
ORG_NAME = "STL-Hub"

VIEW_LABELS = {
    "explorer": "Explorador",
    "downloads": "Descargas",
    "vault": "Bóveda / Configuración",
}


def create_application(argv: list[str] | None = None) -> QApplication:
    """QApplication única con metadatos (UI en español: nombre en español)."""
    existing = QApplication.instance()
    if existing is not None:
        app = existing
    else:
        app = QApplication(list(sys.argv) if argv is None else argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    return app


def apply_native_theme(app: QApplication) -> QApplication:
    """RF-29: respeta el tema nativo del sistema operativo.

    Garantía por omisión (verificable en tests): no se llama a `setStyle` ni a
    `setPalette`; Qt conserva el estilo y la paleta del SO (claro/oscuro).
    """
    return app


def setup_loop(app: QApplication) -> qasync.QEventLoop:
    """RF-28: bucle asyncio integrado en el bucle de eventos de Qt (qasync)."""
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    return loop


class MainWindow(QMainWindow):
    """RF-30: tres vistas navegables — Explorador, Descargas, Bóveda/Config.

    T22: es quien CABLEA la UI con el núcleo (señales de las vistas →
    corutinas en `Bridge` → actualización de la UI al volver, sin bloquear).
    """

    VIEW_NAMES = ("explorer", "downloads", "vault")

    def __init__(
        self,
        cache: ThumbnailCache | None = None,
        *,
        adapter_classes: Sequence[type[BaseRepositoryAdapter]] | None = None,
        vault: VaultSession | None = None,
        thumbnail_client: httpx.AsyncClient | None = None,
        open_url: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)

        # Estado de integración (T22): adaptadores, bóveda y último término.
        self._adapter_classes: tuple[type[BaseRepositoryAdapter], ...] = (
            tuple(adapter_classes) if adapter_classes else ADAPTER_CLASSES
        )
        self._vault = vault if vault is not None else VaultSession()
        self._bridge = Bridge(self)
        self._bridge.failed.connect(self._on_bridge_failed)
        self._last_query = ""
        # RF-41 (C4/T38): cliente HTTP de miniaturas inyectable en tests;
        # sin él (o sin caché) no se emite ninguna petición de miniatura.
        self._thumb_client = thumbnail_client
        self._own_thumb_client = False  # ¿creado por la app (no inyectado)?
        # RF-45 (C5): apertura de la página del diseño con opener INYECTABLE
        # (patrón C4 del thumbnail_client); la suite nunca invoca el navegador.
        self._open_url: Callable[[str], bool] = open_url or self._default_open_url
        # RF-41 (C4/T39): estado del worker de miniaturas.
        self._cache = cache
        self._search_generation = 0  # guardia anti-tarde (nunca pintar páginas viejas)
        self._inflight_thumbnails: dict[str, asyncio.Future[Path | None]] = {}
        # URL → futuro compartido: dos workers sobre la misma URL comparten
        # UNA descarga (RF-41/T40), jamás dos peticiones en vuelo.

        self.explorer_view = ExplorerView(cache=cache)
        self.downloads_view = DownloadsView()
        self.vault_view = VaultView()

        self._views = {
            "explorer": self.explorer_view,
            "downloads": self.downloads_view,
            "vault": self.vault_view,
        }
        self._stack = QStackedWidget()
        for name in self.VIEW_NAMES:
            self._stack.addWidget(self._views[name])

        # --- cableado UI↔núcleo (T22) ---
        self.explorer_view.search_requested.connect(self._on_search_requested)
        self.explorer_view.page_requested.connect(self._on_page_requested)
        # RF-45 (C5): el icono de la tarjeta llega aquí; la ventana decide.
        self.explorer_view.page_open_requested.connect(self._on_page_open_requested)
        self.vault_view.choose_downloads_root_requested.connect(
            self._choose_downloads_root
        )
        self.vault_view.test_connection_requested.connect(self._on_test_connection)
        self.vault_view.save_requested.connect(self._on_save_credentials)

        # --- cola real de descargas (T23, M10) ---
        # Una sola cola para toda la ventana → RF-14 (máx. 3 simultáneas).
        self._download_tasks: dict[str, DownloadTask] = {}
        self.download_queue = DownloadQueue(on_progress=self._on_download_progress)
        self.explorer_view.download_requested.connect(self._on_download_requested)
        self.downloads_view.retry_requested.connect(self._on_retry_requested)

        # Raíz de descargas actual (RF-25); ajustes ilegibles → aviso, sin crashe.
        try:
            self.vault_view.set_downloads_root(load_config().downloads_root)
        except StlHubError as exc:
            self.vault_view.set_downloads_root(AppConfig().downloads_root)
            self.vault_view.set_status(to_user_message(exc))

        self._nav_buttons = {
            name: QPushButton(VIEW_LABELS[name]) for name in self.VIEW_NAMES
        }
        nav = QVBoxLayout()
        for name, button in self._nav_buttons.items():
            button.clicked.connect(lambda checked=False, key=name: self.switch_view(key))
            nav.addWidget(button)
        nav.addStretch(1)
        # RF-47 (C6): botón FUERA del grupo de las 3 vistas (RF-30 intacto).
        self.calculator_button = QPushButton("Calculadora")
        self.calculator_button.clicked.connect(self._open_calculator)
        self._calculator_window: CalculatorWindow | None = None
        nav.addWidget(self.calculator_button)
        nav_host = QWidget()
        nav_host.setLayout(nav)
        nav_host.setMaximumWidth(220)

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.addWidget(nav_host)
        central_layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        self.switch_view("explorer")

    # ---------- RF-47 (C6): ventana de la calculadora ----------

    def _open_calculator(self) -> None:
        """Abre (o eleva) la ventana independiente de la calculadora (RF-47).

        Una sola instancia: re-pulsar eleva la existente. No modal y sin
        tocar la pila de vistas (RF-30) ni la cuadrícula (RF-12).
        Los valores persisten en `config.json` (RF-58/RF-59); un fichero
        corrupto no bloquea: defaults + aviso en la barra de estado (RF-32).
        """
        if self._calculator_window is None:
            inputs = PrintCostInputs()
            try:
                inputs = load_config().calculator
            except StlHubError as exc:
                self.statusBar().showMessage(to_user_message(exc), 8000)
            window = CalculatorWindow(inputs, parent=None)
            window.save_requested.connect(self._on_calculator_save)
            self._calculator_window = window
        self._calculator_window.show()
        self._calculator_window.raise_()
        self._calculator_window.activateWindow()

    def _on_calculator_save(self, inputs: PrintCostInputs) -> None:
        """RF-58: guardar los valores al cerrar la calculadora (solo números)."""
        try:
            config = load_config()
        except StlHubError:
            config = AppConfig()  # config corrupto → defaults + sobrescribir
        config.calculator = inputs
        try:
            save_config(config)
        except OSError as exc:
            self.statusBar().showMessage(
                f"No se pudieron guardar los ajustes: {exc}", 8000
            )

    # ---------- RF-6/RF-11: búsqueda → motor → cuadrícula ----------

    def _on_search_requested(self, query: str) -> None:
        self._start_search(query, page=1)

    def _on_page_requested(self, page: int) -> None:
        if self._last_query:  # paginar repite la última búsqueda (RF-9)
            self._start_search(self._last_query, page)

    def _start_search(self, query: str, page: int = 1) -> asyncio.Future[None] | None:
        """Lanza la búsqueda en el bucle qasync y YA devuelve (RF-28)."""
        query = query.strip()
        if not query:
            self.explorer_view.set_status("Escribe un término para buscar.")
            return None
        self._last_query = query
        self.explorer_view.set_status(f"Buscando «{query}»…")
        credentials = self._current_credentials()
        adapters = [
            cls(credentials=credentials.get(cls.platform_name))
            for cls in self._adapter_classes
        ]
        return self._bridge.schedule(
            self._search_worker(query, page, adapters, credentials)
        )

    async def _search_worker(
        self,
        query: str,
        page: int,
        adapters: list[BaseRepositoryAdapter],
        credentials: dict[str, Credentials],
    ) -> None:
        """Consulta en paralelo y pinta; NUNCA propaga un fallo a la UI."""
        try:
            outcome = await parallel_search(adapters, query, page, credentials)
            result = unified_page(outcome.pages, page)
        except Exception as exc:  # noqa: BLE001 — RF-32: mensaje claro, sin cerrar
            self.explorer_view.set_status(to_user_message(exc))
            return
        self.explorer_view.set_page(result)
        self.explorer_view.set_status(self._search_summary(outcome, query, result))
        notices = [notice.message for notice in (*outcome.skipped, *outcome.failures)]
        if notices:  # RF-5/RF-7: se notifica en la barra de estado
            self.statusBar().showMessage(" · ".join(notices), 8000)
        # RF-41 (C4): en SEGUNDO PLANO se pueblan las miniaturas de ESTA
        # página (la cuadrícula ya está pintada: RF-28, sin bloquear Qt).
        self._search_generation += 1
        if self._cache is not None:
            self._bridge.schedule(
                self._thumbnails_worker(result, self._search_generation)
            )

    async def _thumbnails_worker(self, page: Page, generation: int) -> None:
        """RF-41 (C4): descarga las miniaturas de la página en segundo plano.

        Decorativa y defensiva: nunca guarda referencias a tarjetas entre
        `await` (resuelve por `id` contra `cards()` actual) y usa el cliente
        HTTP inyectable o uno propio con timeout de 5 s.
        """
        if self._cache is None:
            return  # sin caché no se pide ni una miniatura (RF-41/T38)
        cache = self._cache
        client = self._thumbnail_client()
        for model in page.items:
            if generation != self._search_generation:
                return  # página nueva: NO se pinta sobre tarjetas ya borradas
            if not model.thumbnail:
                continue  # sin URL: el marcador «Sin miniatura» ya está pintado
            url = model.thumbnail
            path: Path | None
            shared = self._inflight_thumbnails.get(url)
            if shared is not None:
                # RF-41/T40: otra corutina ya está descargando ESTA URL →
                # se espera el futuro compartido (una sola petición en vuelo).
                try:
                    await shared
                except Exception:  # noqa: BLE001 — decorativa (RF-32/RF-42)
                    path = None
                else:
                    path = cache.get(url)
            else:
                future: asyncio.Future[Path | None] = asyncio.ensure_future(
                    fetch_thumbnail(cache, url, client)
                )
                self._inflight_thumbnails[url] = future
                try:
                    path = await future
                except Exception:  # noqa: BLE001 — RF-42/RF-32: el fallo de
                    path = None    # disco/red JAMÁS llega al `Bridge.failed`
                finally:
                    self._inflight_thumbnails.pop(url, None)
            if path is not None and generation == self._search_generation:
                self.explorer_view.set_thumbnail_for(model.id, path)

    def _thumbnail_client(self) -> httpx.AsyncClient:
        """Cliente de miniaturas: el inyectado o uno propio (timeout 5 s)."""
        if self._thumb_client is None:
            self._thumb_client = httpx.AsyncClient(timeout=5.0)
            self._own_thumb_client = True
        return self._thumb_client

    @staticmethod
    def _search_summary(outcome: SearchOutcome, query: str, result: Page) -> str:
        total = result.total or 0
        if total > 0:
            noun = "resultado" if total == 1 else "resultados"
            return f"{total} {noun} para «{query}»."
        if outcome.failures:
            messages = " · ".join(notice.message for notice in outcome.failures)
            return f"La búsqueda ha fallido: {messages}"  # RF-31/RF-32
        return no_results_message(query, 0) or "Sin resultados."  # RF-11

    def _current_credentials(self) -> dict[str, Credentials]:
        """Credenciales de la bóveda si está desbloqueada (RF-3, RF-21)."""
        if not self._vault.unlocked:
            return {}
        stored: dict[str, Credentials] = {}
        for cls in self._adapter_classes:
            credentials = self._vault.get_credentials(cls.platform_name)
            if credentials is not None:
                stored[cls.platform_name] = credentials
        return stored

    # ---------- RF-25: carpeta de descargas ----------

    def _choose_downloads_root(self) -> None:
        """«Cambiar…» → diálogo de carpetas → persiste la raíz en los ajustes."""
        current = self.vault_view.downloads_root() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self, "Elegir carpeta de descargas", current
        )
        if not chosen:
            return  # cancelado: no se cambia nada
        try:
            config = load_config()
            config.downloads_root = Path(chosen)
            save_config(config)
        except (StlHubError, OSError) as exc:
            self.vault_view.set_status(to_user_message(exc))
            return
        self.vault_view.set_downloads_root(chosen)
        self.vault_view.set_status(f"Carpeta de descargas: {chosen}")

    # ---------- RF-23/RF-24/RF-26: bóveda de credenciales ----------

    def _on_test_connection(self, platform: str, secret: str) -> None:
        adapter_cls = self._adapter_class_for(platform)
        if adapter_cls is None:
            self.vault_view.set_status(f"Plataforma desconocida: «{platform}».")
            return
        credentials = self._credentials_for(adapter_cls, secret)
        self.vault_view.set_status(f"Probando la conexión con «{platform}»…")
        self._bridge.schedule(self._test_connection_worker(adapter_cls, credentials))

    async def _test_connection_worker(
        self,
        adapter_cls: type[BaseRepositoryAdapter],
        credentials: Credentials,
    ) -> None:
        platform = credentials.platform
        try:
            ok = await test_connection(
                adapter_cls(credentials=credentials), credentials
            )
        except Exception as exc:  # noqa: BLE001 — RF-32: error claro en la UI
            self.vault_view.set_status(to_user_message(exc))
            return
        if ok:
            self.vault_view.set_status(f"Conexión verificada con «{platform}».")
        else:
            self.vault_view.set_status(
                f"Credenciales inválidas o caducadas para «{platform}»; "
                "introdúcelas de nuevo."
            )

    def _on_save_credentials(self, platform: str, secret: str) -> None:
        adapter_cls = self._adapter_class_for(platform)
        if adapter_cls is None:
            self.vault_view.set_status(f"Plataforma desconocida: «{platform}».")
            return
        if not self._ensure_vault_unlocked():
            return  # el estado ya explica qué falta (RF-26)
        credentials = self._credentials_for(adapter_cls, secret)
        self.vault_view.set_status(f"Guardando credenciales de «{platform}»…")
        self._bridge.schedule(self._save_worker(adapter_cls, credentials))

    async def _save_worker(
        self,
        adapter_cls: type[BaseRepositoryAdapter],
        credentials: Credentials,
    ) -> None:
        """RF-23/RF-24: probar ANTES de guardar; si rechaza → nada se persiste."""
        try:
            await self._vault.set_credentials_if_valid(
                adapter_cls(credentials=credentials), credentials
            )
        except Exception as exc:  # noqa: BLE001 — mensaje claro, sin guardar
            self.vault_view.set_status(to_user_message(exc))
            return
        self.vault_view.set_status(
            f"Credenciales guardadas para «{credentials.platform}»."
        )

    def _ensure_vault_unlocked(self) -> bool:
        """RF-26: primero el llavero del SO; si no hay, contraseña maestra."""
        if self._vault.unlocked:
            return True
        try:
            self._vault.unlock()  # intenta el llavero del SO
            return True
        except VaultError:
            pass  # sin llavero disponible → se pide la contraseña maestra
        password, ok = QInputDialog.getText(
            self,
            "Bóveda de credenciales",
            "Contraseña maestra:",
            QLineEdit.EchoMode.Password,
        )
        if not ok or not password:
            self.vault_view.set_status(
                "Se necesita la contraseña maestra para guardar credenciales."
            )
            return False
        try:
            self._vault.unlock(password)
        except VaultError as exc:
            self.vault_view.set_status(to_user_message(exc))
            return False
        return True

    # ---------- RF-14..RF-20: cola real de descargas (T23, M10) ----------

    def _on_download_requested(self, model: Model3D) -> None:
        """«Descargar» (tarjeta) → tarea en cola; YA devuelve (RF-28)."""
        adapter_cls = self._adapter_class_for(model.platform)
        if adapter_cls is None:
            self.statusBar().showMessage(
                f"Plataforma desconocida: «{model.platform}».", 8000
            )
            return
        task = DownloadTask(id=uuid4().hex, model=model, status="queued", progress=0.0)
        self._download_tasks[task.id] = task
        self.downloads_view.update_task(task)  # aparece en la vista Descargas
        self.switch_view("downloads")  # RF-30: se ve la cola
        self._submit_download(task, adapter_cls)

    @staticmethod
    def _default_open_url(url: str) -> bool:
        """RF-45: navegador del sistema por defecto (llamada local al SO)."""
        return QDesktopServices.openUrl(QUrl(url))

    def _on_page_open_requested(self, url: str) -> None:
        """RF-45/RF-46: abrir la página del diseño; fallo → mensaje ES, intacta.

        `False` o excepción del opener → aviso en la barra de estado (mismo
        canal/duración que RF-5/RF-32). NUNCA se propaga: `bridge.failed` no
        se emite por este camino y la vista sigue operativa.
        """
        try:
            opened = bool(self._open_url(url))
        except Exception:  # noqa: BLE001 — RF-46: degradar, no romper
            opened = False
        if not opened:
            self.statusBar().showMessage(
                "No se pudo abrir la página en el navegador.", 8000
            )

    def _submit_download(
        self, task: DownloadTask, adapter_cls: type[BaseRepositoryAdapter]
    ) -> None:
        """Encola la tarea con el worker real; nunca espera (RF-28)."""
        credentials = self._current_credentials().get(adapter_cls.platform_name)
        worker = build_download_worker(
            adapter_cls(credentials=credentials), self._downloads_config()
        )
        self._bridge.schedule(self.download_queue.submit(task, worker))

    def _downloads_config(self) -> AppConfig:
        """Raíz de descargas vigente (RF-16); ajustes ilegibles → por omisión."""
        try:
            return load_config()
        except StlHubError:
            return AppConfig()

    def _on_download_progress(self, task: DownloadTask) -> None:
        """La cola notifica → la fila repinta su barra/estado (RF-15)."""
        self.downloads_view.update_task(task)

    def _on_retry_requested(self, task_id: str) -> None:
        """«Reintentar» (RF-18/RF-20): limpia el estado y vuelve a encolar."""
        task = self._download_tasks.get(task_id)
        if task is None or task.status != "failed":
            return
        adapter_cls = self._adapter_class_for(task.model.platform)
        if adapter_cls is None:
            return
        task.status = "queued"
        task.progress = 0.0
        task.error = None
        task.path = None
        self.downloads_view.update_task(task)
        self._submit_download(task, adapter_cls)

    # ---------- utilidades de integración ----------

    def _adapter_class_for(
        self, platform: str
    ) -> type[BaseRepositoryAdapter] | None:
        for cls in self._adapter_classes:
            if cls.platform_name == platform:
                return cls
        return None

    @staticmethod
    def _credentials_for(
        adapter_cls: type[BaseRepositoryAdapter], secret: str
    ) -> Credentials:
        """Coloca el secreto en el campo que exige la capacidad (RF-2)."""
        capability = adapter_cls().capability
        field = {"api_key": "api_key", "token": "token", "password": "password"}.get(
            capability.auth_kind, "api_key"
        )
        return Credentials(platform=capability.platform, **{field: secret})

    def _on_bridge_failed(self, error: BaseException) -> None:
        """Red de seguridad: ningún fallo inesperado cierra la app (RF-32)."""
        self.statusBar().showMessage(to_user_message(error), 8000)

    def closeEvent(self, event: QCloseEvent) -> None:
        """RF-41 (C4): cierra el cliente HTTP de miniaturas creado por la app."""
        if self._own_thumb_client and self._thumb_client is not None:
            try:
                asyncio.get_running_loop().create_task(self._thumb_client.aclose())
            except RuntimeError:
                pass  # sin bucle asincrónico no hay cliente en uso que cerrar
        super().closeEvent(event)

    def stack(self) -> QStackedWidget:
        return self._stack

    def view_names(self) -> tuple[str, ...]:
        return self.VIEW_NAMES

    def nav_buttons(self) -> dict[str, QPushButton]:
        return dict(self._nav_buttons)

    def current_view_name(self) -> str:
        return self.VIEW_NAMES[self._stack.currentIndex()]

    def current_view(self) -> QWidget:
        return self._stack.currentWidget()

    def switch_view(self, name: str) -> None:
        if name not in self._views:
            raise ValueError(f"Vista desconocida: «{name}».")
        self._stack.setCurrentWidget(self._views[name])


def build_window(
    cache: ThumbnailCache | None = None,
    *,
    adapter_classes: Sequence[type[BaseRepositoryAdapter]] | None = None,
    vault: VaultSession | None = None,
    thumbnail_client: httpx.AsyncClient | None = None,
    open_url: Callable[[str], bool] | None = None,
) -> MainWindow:
    """Ventana principal con las tres vistas navegables (RF-30, cableada T22)."""
    return MainWindow(
        cache=cache,
        adapter_classes=adapter_classes,
        vault=vault,
        thumbnail_client=thumbnail_client,
        open_url=open_url,
    )


def build_production_window(
    *,
    adapter_classes: Sequence[type[BaseRepositoryAdapter]] | None = None,
    vault: VaultSession | None = None,
    thumbnail_client: httpx.AsyncClient | None = None,
    open_url: Callable[[str], bool] | None = None,
) -> MainWindow:
    """RF-41 (C4): composición de PRODUCCIÓN — ventana con caché real.

    `run()` pasa por aquí para que la caché de miniaturas exista siempre
    (defecto B1 medido en vivo: `build_window()` sin caché → 0 miniaturas).
    """
    return build_window(
        ThumbnailCache.default(),
        adapter_classes=adapter_classes,
        vault=vault,
        thumbnail_client=thumbnail_client,
        open_url=open_url,
    )


async def show_window(window: QMainWindow) -> None:
    """Muestra la ventana desde el bucle qasync (nunca de forma síncrona)."""
    window.show()


def run(argv: list[str] | None = None) -> int:
    """Arranque completo (demo T16): app + tema nativo + bucle qasync + ventana.

    El bucle se ejecuta con `run_forever`; sale al cerrar la ventana
    (quitOnClose de Qt). Uso: `python -c "from stlhub.ui.app import run; run()"`.
    """
    app = create_application(argv)
    apply_native_theme(app)
    loop = setup_loop(app)
    window = build_production_window()  # RF-41: caché de miniaturas real
    with loop:
        loop.create_task(show_window(window))
        loop.run_forever()
    return 0
