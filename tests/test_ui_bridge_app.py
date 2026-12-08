# tests/test_ui_bridge_app.py — T16 (M6): puente qasync, tema nativo, arranque.
# RF-28 (la red y las descargas no bloquean el hilo de la interfaz) y
# RF-29 (el sistema respeta el tema nativo del SO: claro/oscuro y controles).
# El arranque completo con ventana es demo manual (constitución nº 4); aquí se
# automatiza su comportamiento esencial con la plataforma Qt «offscreen».
import asyncio
import time

import pytest
import qasync
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMainWindow

from stlhub.ui.app import (
    APP_NAME,
    apply_native_theme,
    build_window,
    create_application,
    run,
    setup_loop,
    show_window,
)
from stlhub.ui.bridge import Bridge

# ---------- Dobles: «red simulada» y corutinas auxiliares ----------


async def fake_network(delay: float = 0.3) -> str:
    """Simula una llamada de red que tarda (no bloquea: es una corutina)."""
    await asyncio.sleep(delay)
    return "datos"


async def immediate() -> int:
    return 42


async def boom() -> None:
    raise ValueError("fallo de la plataforma simulado")


def fresh_loop() -> tuple[QApplication, qasync.QEventLoop]:
    """Bucle qasync nuevo atado a la QApplication única (RF-28)."""
    app = create_application()
    loop = setup_loop(app)
    return app, loop


def finish(loop: qasync.QEventLoop, coro):  # noqa: ANN001, ANN201
    """Ejecuta `coro` en el bucle qasync y lo cierra limpio."""
    try:
        with loop:
            return loop.run_until_complete(coro)
    finally:
        asyncio.set_event_loop(None)


# ---------- RF-29: tema nativo ----------


def test_create_application_is_singleton_with_spanish_name():
    """Arranque: QApplication única con metadatos en español."""
    app = create_application()
    assert isinstance(app, QApplication)
    assert app.applicationName() == APP_NAME == "STL-Hub Unified"
    assert create_application() is app  # no crea una segunda


def test_apply_native_theme_does_not_force_style_or_palette():
    """RF-29: el tema nativo del SO se respeta (sin forzar estilo ni paleta)."""
    app = create_application()
    style_before = app.style().objectName()
    palette_before = app.palette()

    apply_native_theme(app)

    assert app.style().objectName() == style_before  # nada de Fusion/oscuro forzado
    assert app.palette() == palette_before  # paleta = la del sistema


# ---------- RF-28: puente qasync ----------


def test_setup_loop_integrates_qasync_into_qt():
    """RF-28: el bucle asyncio es el bucle de Qt (qasync), instalado como actual."""
    _app, loop = fresh_loop()
    try:
        assert isinstance(loop, qasync.QEventLoop)
        assert asyncio.get_event_loop_policy().get_event_loop() is loop
    finally:
        loop.close()
        asyncio.set_event_loop(None)


def test_bridge_schedule_returns_immediately_without_waiting():
    """RF-28: schedule() devuelve YA; la «red» corre en segundo plano."""
    _app, loop = fresh_loop()
    bridge = Bridge()

    async def scenario():
        start = time.perf_counter()
        future = bridge.schedule(fake_network())
        elapsed = time.perf_counter() - start
        assert elapsed < 0.1  # no esperó los 0.3 s de la red
        assert not future.done()  # sigue en curso
        return await future

    assert finish(loop, scenario()) == "datos"


def test_ui_event_loop_keeps_ticking_while_network_waits():
    """RF-28: la UI sigue reaccionando (timers) mientras la «red» espera."""
    _app, loop = fresh_loop()
    bridge = Bridge()
    ticks: list[int] = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(1))

    async def scenario():
        future = bridge.schedule(fake_network())
        timer.start()
        result = await future
        timer.stop()
        return result

    assert finish(loop, scenario()) == "datos"
    assert len(ticks) >= 3  # la interfaz no se congeló durante la espera


def test_bridge_emits_finished_signal_with_result():
    """RF-28: el resultado vuelve a la UI mediante signal (no síncrono)."""
    _app, loop = fresh_loop()
    bridge = Bridge()
    received: list[object] = []
    bridge.finished.connect(received.append)

    async def scenario():
        return await bridge.schedule(immediate())

    assert finish(loop, scenario()) == 42
    assert received == [42]


def test_bridge_emits_failed_signal_and_propagates_error():
    """RF-28: el error llega a la UI por signal y a quien esperaba por excepción."""
    _app, loop = fresh_loop()
    bridge = Bridge()
    errors: list[object] = []
    bridge.failed.connect(errors.append)

    async def scenario():
        future = bridge.schedule(boom())
        with pytest.raises(ValueError):
            await future

    finish(loop, scenario())
    assert len(errors) == 1
    assert isinstance(errors[0], ValueError)


def test_bridge_cancellation_is_not_reported_as_failure():
    """Cancelar una descarga/búsqueda no es un error de plataforma."""
    _app, loop = fresh_loop()
    bridge = Bridge()
    received: list[object] = []
    errors: list[object] = []
    bridge.finished.connect(received.append)
    bridge.failed.connect(errors.append)

    async def scenario():
        future = bridge.schedule(fake_network())
        future.cancel()
        with pytest.raises(asyncio.CancelledError):
            await future

    finish(loop, scenario())
    assert received == []
    assert errors == []


# ---------- Arranque (demo T16 automatizada a nivel esencial) ----------


def test_build_window_is_main_window_with_app_title():
    window = build_window()
    assert isinstance(window, QMainWindow)
    assert window.windowTitle() == APP_NAME


def test_app_starts_and_network_does_not_block_ui():
    """Hecho cuando de T16: la app arranca y la red no bloquea la UI."""
    _app, loop = fresh_loop()
    window = build_window()
    bridge = Bridge()
    received: list[object] = []
    bridge.finished.connect(received.append)

    async def scenario():
        future = bridge.schedule(fake_network())  # «red» en marcha
        await show_window(window)
        assert window.isVisible()  # la ventana apareció…
        assert not future.done()  # …sin esperar a la «red»
        return await future

    data = finish(loop, scenario())
    window.close()
    assert data == "datos"
    assert received == ["datos"]


def test_run_entry_point_exists_for_manual_demo():
    """`run()` es el arranque de la demo manual (constitución nº 4)."""
    assert callable(run)
