# tests/test_ui_wiring.py — T22 (M9): cableado UI↔núcleo.
# RF-6/RF-11: barra de búsqueda → `parallel_search` → cuadrícula + resumen.
# RF-5/RF-7: avisos de auto-omisión/fallo en la barra de estado de la ventana.
# RF-25: «Cambiar…» → `QFileDialog` + `save_config` (la raíz persiste).
# RF-23/RF-24: probar/guardar credenciales → `test_connection` con estado.
# RF-26: sin llavero del SO se pide la contraseña maestra.
import asyncio
from pathlib import Path

import pytest
import qasync
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.config import AppConfig
from stlhub.core.errors import AuthRejectedError, NetworkError
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability
from stlhub.core.vault import VaultSession
from stlhub.ui import app as app_module
from stlhub.ui.app import MainWindow, create_application, setup_loop
from stlhub.ui.views.explorer import ExplorerView

# Registro de llamadas de «red»: los dobles de adaptador escriben aquí.
SEARCH_CALLS: list[tuple[str, int, str]] = []


@pytest.fixture(autouse=True)
def _clean_search_calls():
    SEARCH_CALLS.clear()
    yield
    SEARCH_CALLS.clear()


def make_model() -> Model3D:
    return Model3D(
        id="thingiverse:1",
        title="Castillo medieval",
        author="Ana",
        platform="Thingiverse",
        download_url="https://cdn.example/castle.stl",
        formats=["stl"],
    )


# ---------- Dobles de adaptador (sin red real) ----------


class OkAdapter(BaseRepositoryAdapter):
    """Doble invitado: 1 resultado y registra cada búsqueda."""

    platform_name = "Thingiverse"
    total = 1
    has_next = False

    def __init__(self, credentials: Credentials | None = None) -> None:
        self.credentials = credentials

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="token",
        )

    async def search(self, query: str, page: int) -> Page:
        SEARCH_CALLS.append((query, page, self.platform_name))
        items = [make_model() for _ in range(self.total)]
        return Page(
            items=items,
            page=page,
            page_size=24,
            total=self.total,
            has_next=self.has_next,
        )

    async def download(self, model: Model3D, dest: Path) -> Path:
        return dest


class EmptyAdapter(OkAdapter):
    """Sin resultados (RF-11)."""

    total = 0


class NextPageAdapter(OkAdapter):
    """Hay más páginas: «Siguiente» debe re-ejecutar la búsqueda (RF-9)."""

    total = 25
    has_next = True


class FailingAdapter(OkAdapter):
    """Plataforma inaccesible: omisión con aviso, sin crashear (RF-7/RF-31)."""

    async def search(self, query: str, page: int) -> Page:
        SEARCH_CALLS.append((query, page, self.platform_name))
        raise NetworkError("Sin conexión con «Thingiverse».")


class AuthRequiredAdapter(OkAdapter):
    """Plataforma que exige cuenta: auto-omisión avisada (RF-5)."""

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=True,
            allows_guest=False,
            auth_kind="token",
        )


class RejectedAdapter(OkAdapter):
    """Rechaza las credenciales (401/403) → RF-24."""

    async def search(self, query: str, page: int) -> Page:
        SEARCH_CALLS.append((query, page, self.platform_name))
        raise AuthRejectedError(
            f"Credenciales inválidas o caducadas para «{self.platform_name}»."
        )


class NoKeyringBackend:
    """SO sin llavero: `get_password` falla → fallback a contraseña maestra."""

    def get_password(self, service: str, account: str) -> str:
        raise RuntimeError("SecretService ausente")


# ---------- Helpers de bucle qasync (patrón T16) ----------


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


def make_window(tmp_path: Path, classes=(OkAdapter,), vault: VaultSession | None = None):
    return MainWindow(
        adapter_classes=classes,
        vault=vault if vault is not None else VaultSession(path=tmp_path / "vault.enc"),
    )


def search_in(window: MainWindow, query: str) -> None:
    """Escribe en la barra, pulsa Buscar y deja terminar el worker."""

    async def scenario():
        window.explorer_view.search_field.setText(query)
        window.explorer_view.search_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())


# ---------- RF-6/RF-11: barra de búsqueda en el Explorador ----------


def test_explorer_exposes_search_field_and_button():
    create_application()
    view = ExplorerView()
    assert view.search_field.text() == ""
    assert view.search_button.text() == "Buscar"
    assert view.search_field.placeholderText().strip() != ""


def test_search_button_emits_stripped_query():
    create_application()
    view = ExplorerView()
    seen: list[str] = []
    view.search_requested.connect(seen.append)
    view.search_field.setText("  castillo  ")
    view.search_button.click()
    assert seen == ["castillo"]


def test_enter_key_in_search_field_triggers_search():
    create_application()
    view = ExplorerView()
    seen: list[str] = []
    view.search_requested.connect(seen.append)
    view.search_field.setText("dragón")
    QTest.keyClick(view.search_field, Qt.Key.Key_Return)
    assert seen == ["dragón"]


def test_empty_search_signals_so_the_window_can_hint():
    """La vista avisa siempre; la ventana decide (mensaje «escribe un término»)."""
    create_application()
    view = ExplorerView()
    seen: list[str] = []
    view.search_requested.connect(seen.append)
    view.search_button.click()
    assert seen == [""]


def test_explorer_status_label_displays_message():
    create_application()
    view = ExplorerView()
    view.set_status("1 resultado para «castillo».")
    assert "1 resultado" in view.status_label.text()


# ---------- MainWindow: búsqueda → motor → cuadrícula ----------


def test_search_paints_results_and_summary(tmp_path):
    window = make_window(tmp_path)
    search_in(window, "castillo")
    assert SEARCH_CALLS == [("castillo", 1, "Thingiverse")]
    assert len(window.explorer_view.cards()) == 1
    assert "1 resultado para «castillo»" in window.explorer_view.status_label.text()


def test_empty_query_shows_hint_and_makes_no_request(tmp_path):
    window = make_window(tmp_path)
    search_in(window, "   ")
    assert SEARCH_CALLS == []
    assert "Escribe un término para buscar" in window.explorer_view.status_label.text()


def test_no_results_message_is_shown(tmp_path):
    """RF-11: búsqueda sin resultados → mensaje claro, no una pantalla vacía."""
    window = make_window(tmp_path, classes=(EmptyAdapter,))
    search_in(window, "nada")
    assert window.explorer_view.cards() == []
    assert "Sin resultados para «nada»" in window.explorer_view.status_label.text()


def test_platform_failure_keeps_app_alive_and_notifies(tmp_path):
    """RF-7/RF-31/RF-32: fallo de red → aviso claro, la app sigue en pie."""
    window = make_window(tmp_path, classes=(FailingAdapter,))
    search_in(window, "castillo")
    assert window.explorer_view.cards() == []
    status = window.explorer_view.status_label.text()
    assert "Sin conexión" in status
    assert "Sin resultados" not in status  # es un error, no una búsqueda vacía
    assert "Sin conexión" in window.statusBar().currentMessage()  # barra de estado


def test_auth_platform_is_auto_skipped_with_notice(tmp_path):
    """RF-5: plataforma que exige cuenta → se omite sin petición y avisa."""
    window = make_window(tmp_path, classes=(AuthRequiredAdapter,))
    search_in(window, "castillo")
    assert SEARCH_CALLS == []  # ni siquiera se consultó
    assert "requiere iniciar sesión" in window.statusBar().currentMessage()


def test_pagination_requests_the_next_page(tmp_path):
    """RF-9/RF-12: «Siguiente» re-ejecuta la búsqueda en la página pedida."""
    window = make_window(tmp_path, classes=(NextPageAdapter,))
    search_in(window, "castillo")
    assert window.explorer_view.next_button.isEnabled()

    async def scenario():
        window.explorer_view.next_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert [call[:2] for call in SEARCH_CALLS] == [("castillo", 1), ("castillo", 2)]
    assert window.explorer_view.page_label.text() == "Página 2"


# ---------- RF-25: carpeta de descargas ----------


def test_choose_downloads_root_persists_config_and_updates_label(
    tmp_path, monkeypatch
):
    chosen = str(tmp_path / "nueva-carpeta")
    monkeypatch.setattr(
        app_module.QFileDialog, "getExistingDirectory", lambda *a, **k: chosen
    )
    monkeypatch.setattr(app_module, "load_config", lambda: AppConfig())
    saved: dict[str, Path] = {}
    monkeypatch.setattr(
        app_module, "save_config", lambda cfg: saved.update(root=cfg.downloads_root)
    )
    window = make_window(tmp_path)

    window.vault_view.choose_root_button.click()

    assert saved["root"] == Path(chosen)
    assert window.vault_view.downloads_root() == chosen
    assert chosen in window.vault_view.downloads_root_label.text()
    assert "Carpeta de descargas" in window.vault_view.status_label.text()


def test_cancelled_folder_dialog_changes_nothing(tmp_path, monkeypatch):
    window = make_window(tmp_path)
    before = window.vault_view.downloads_root()
    monkeypatch.setattr(
        app_module.QFileDialog, "getExistingDirectory", lambda *a, **k: ""
    )

    def _unexpected(*_args, **_kwargs):
        pytest.fail("no debería guardarse nada al cancelar el diálogo")

    monkeypatch.setattr(app_module, "save_config", _unexpected)
    window.vault_view.choose_root_button.click()
    assert window.vault_view.downloads_root() == before


# ---------- RF-23/RF-24: probar conexión ----------


def test_test_connection_success_shows_verified_status(tmp_path):
    window = make_window(tmp_path, classes=(OkAdapter,))

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("tok-1")
        window.vault_view.test_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert "Conexión verificada con «Thingiverse»" in window.vault_view.status_label.text()


def test_test_connection_rejected_shows_invalid_status(tmp_path):
    """RF-24: credenciales rechazadas → mensaje de error, nada de «verificada»."""
    window = make_window(tmp_path, classes=(RejectedAdapter,))

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("caducada")
        window.vault_view.test_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    status = window.vault_view.status_label.text()
    assert "inválidas o caducadas" in status
    assert "verificada" not in status


# ---------- RF-21/RF-22/RF-24: guardar credenciales ----------


def test_save_credentials_encrypts_and_stores_them(tmp_path):
    vault = VaultSession(path=tmp_path / "vault.enc")
    vault.unlock("maestra-secreta")
    window = make_window(tmp_path, vault=vault, classes=(OkAdapter,))

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("tok-42")
        window.vault_view.save_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert "Credenciales guardadas para «Thingiverse»" in (
        window.vault_view.status_label.text()
    )
    stored = vault.get_credentials("Thingiverse")
    assert stored is not None
    assert stored.token == "tok-42"
    raw = (tmp_path / "vault.enc").read_bytes()
    assert b"tok-42" not in raw  # RF-22: cifrado, el secreto jamás en claro


def test_save_with_invalid_credentials_is_not_stored(tmp_path):
    """RF-24: si la plataforma rechaza las credenciales, NO se guardan."""
    vault = VaultSession(path=tmp_path / "vault.enc")
    vault.unlock("maestra-secreta")
    window = make_window(tmp_path, vault=vault, classes=(RejectedAdapter,))

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("caducada")
        window.vault_view.save_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert "inválidas o caducadas" in window.vault_view.status_label.text()
    assert vault.get_credentials("Thingiverse") is None


# ---------- RF-26: contraseña maestra cuando no hay llavero ----------


def test_save_prompts_master_password_when_no_keyring(tmp_path, monkeypatch):
    vault = VaultSession(path=tmp_path / "vault.enc", keyring_backend=NoKeyringBackend())
    window = make_window(tmp_path, vault=vault, classes=(OkAdapter,))
    prompts: list[tuple] = []

    def fake_get_text(*args, **kwargs):
        prompts.append(args)
        return ("maestra-7", True)

    monkeypatch.setattr(app_module.QInputDialog, "getText", fake_get_text)

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("tok-9")
        window.vault_view.save_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert prompts, "debió pedirse la contraseña maestra (RF-26)"
    assert vault.unlocked
    assert vault.get_credentials("Thingiverse") is not None
    assert "Credenciales guardadas" in window.vault_view.status_label.text()


def test_cancelled_master_password_prompt_saves_nothing(tmp_path, monkeypatch):
    vault = VaultSession(path=tmp_path / "vault.enc", keyring_backend=NoKeyringBackend())
    window = make_window(tmp_path, vault=vault, classes=(OkAdapter,))
    monkeypatch.setattr(
        app_module.QInputDialog, "getText", lambda *a, **k: ("", False)
    )

    async def scenario():
        window.vault_view.set_platform("Thingiverse")
        window.vault_view.set_secret("tok-9")
        window.vault_view.save_button.click()
        await asyncio.sleep(0.05)

    _app, loop = fresh_loop()
    finish(loop, scenario())
    assert not vault.unlocked
    assert vault.get_credentials("Thingiverse") is None
    assert "contraseña maestra" in window.vault_view.status_label.text()
