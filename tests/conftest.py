# tests/conftest.py — entorno de pruebas.
# Sin display en CI/servidor → plataforma «offscreen» de Qt para que
# QApplication y los tests de UI (T16) funcionen sin escritorio real.
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _teardown_qt_objects():
    """Elimina los widgets vivos al terminar la sesión, con Qt aún sano.

    Sin esto, PySide6 apaga sus QObject en orden arbitrario durante la
    finalización de Python y el proceso aborta (SIGBUS/segfault) DESPUÉS de
    «N passed» → pytest devolvería 139/134 en lugar de 0 (regresión T20).
    """
    yield
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        # Sin señales: cerrar widgets al terminar jamás debe escribir la
        # config real del usuario (los tests que guardan, guardan a propósito).
        widget.blockSignals(True)
        widget.close()
        widget.deleteLater()
    app.processEvents()
