# tests/test_zoom_window.py — T69 (M16, C8): ventana de zoom de miniaturas.
# RF-64: clic en la miniatura → ventana aparte con la imagen al mayor tamaño
#        posible conservando la proporción (sin red: solo la caché local).
# RF-65: la rueda del ratón hace zoom (1×…8×, factor 1.25, centrado en cursor).
# RF-66: arrastrar el ratón desplaza la imagen.
# RF-67: Escape o el botón «✕ Cerrar» cierran; el Explorador queda operativo.
# RF-12: abrir el zoom NO toca la cuadrícula, el orden ni la paginación.
# Qt en modo offscreen (tests/conftest.py); sin peticiones de red (RF-34).
from pathlib import Path

import httpx
import pytest
from PySide6.QtCore import QBuffer, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsPixmapItem, QGraphicsView

from stlhub.core.models import Model3D, Page
from stlhub.core.thumbnails import ThumbnailCache
from stlhub.ui.app import build_window, create_application
from stlhub.ui.views.zoom import ZoomWindow

URL_A = "https://cdn.example.com/t/a.png"
URL_B = "https://cdn.example.com/t/b.png"


def image_bytes(width: int, height: int) -> bytes:
    """PNG real de tamaño arbitrario (offscreen)."""
    from PySide6.QtGui import QImage

    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFF3366)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    data = bytes(buffer.data())
    buffer.close()
    return data


def make_model(i: int, thumbnail: str) -> Model3D:
    return Model3D(
        id=str(i),
        title=f"Modelo {i}",
        author=f"Autor {i}",
        platform="Printables",
        thumbnail=thumbnail,
        download_url=f"https://cdn.example.com/f/{i}.stl",
        formats=["stl"],
    )


def open_explorer(
    tmp_path: Path,
    monkeypatch,
    *,
    cached: dict[str, bytes] | None = None,
    count: int = 2,
    has_next: bool = False,
):
    """Ventana real con el Explorador poblado y, opcionalmente, caché poblada."""
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    create_application()
    cache = ThumbnailCache(tmp_path / "thumbs")
    for url, data in (cached or {}).items():
        cache.put(url, data)
    window = build_window(cache=cache)
    window.resize(1100, 720)
    window.show()
    items = [
        make_model(0, URL_A),
        make_model(1, URL_B),
        make_model(2, "https://cdn.example.com/t/c.png"),
    ][:count]
    window.explorer_view.set_page(
        Page(
            items=items,
            page=1,
            page_size=24,
            total=count if not has_next else None,
            has_next=has_next,
        )
    )
    QApplication.processEvents()
    return window


def click_thumbnail(card) -> None:
    """Clic real en la miniatura de la tarjeta (QTest, no llamada directa)."""
    QTest.mouseClick(card.thumbnail_label, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def wheel(view: QGraphicsView, delta: int) -> None:
    """Envía un evento real de rueda del ratón a la vista de zoom."""
    pos = QPointF(view.viewport().rect().center())
    event = QWheelEvent(
        pos,
        pos,
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    # Los eventos reales de rueda llegan al viewport hijo, que los reenvía a
    # `wheelEvent` de la vista (QAbstractScrollArea::viewportEvent).
    QApplication.sendEvent(view.viewport(), event)
    QApplication.processEvents()


def zoomed_image(window) -> QGraphicsPixmapItem:
    zoom = window._zoom_window
    assert isinstance(zoom, ZoomWindow)
    items = zoom.graphics_view.scene().items()
    assert items, "la escena debe contener la imagen"
    item = items[0]
    assert isinstance(item, QGraphicsPixmapItem)
    return item


# ---------- RF-64: clic en la miniatura → ventana aparte ----------


def test_clicking_a_thumbnail_with_a_cached_image_opens_the_zoom_window(
    tmp_path, monkeypatch
):
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(400, 300)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    zoom = window._zoom_window
    assert isinstance(zoom, ZoomWindow)
    assert zoom.isVisible(), "la ventana de zoom debe estar visible"
    item = zoomed_image(window)
    assert not item.pixmap().isNull()


def test_thumbnail_without_image_does_not_open_the_zoom_window(
    tmp_path, monkeypatch
):
    # Sin caché: la tarjeta queda con el marcador «Sin miniatura» (path=None).
    window = open_explorer(tmp_path, monkeypatch, cached=None, count=1)
    assert not window.explorer_view.cards()[0].has_thumbnail()
    click_thumbnail(window.explorer_view.cards()[0])
    assert window._zoom_window is None, "sin imagen no debe abrirse ventana"
    assert window.explorer_view.isVisible(), "el Explorador queda intacto"


def test_zoom_uses_only_the_local_cache_without_new_network_calls(
    tmp_path, monkeypatch
):
    sent: list[object] = []

    async def counting_send(self, *args, **kwargs):  # noqa: ANN001, ANN003
        sent.append(args)
        raise AssertionError("el zoom no debe emitir peticiones de red")

    monkeypatch.setattr(httpx.AsyncClient, "send", counting_send)
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(64, 64)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    assert window._zoom_window is not None
    assert sent == [], f"peticiones de red nuevas durante el zoom: {len(sent)}"


def test_zoom_fits_the_image_at_the_largest_possible_size_keeping_aspect(
    tmp_path, monkeypatch
):
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(400, 300)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    zoom = window._zoom_window
    view = zoom.graphics_view
    assert view.transform().m11() == pytest.approx(1.0), "escala inicial 1×"
    assert view.transform().m11() == pytest.approx(view.transform().m22())
    item = zoomed_image(window)
    rect = item.sceneBoundingRect()
    assert rect.width() == pytest.approx(400)
    assert rect.height() == pytest.approx(300)
    # la imagen entera cabe en el viewport de la ventana (al mayor tamaño)
    viewport = view.viewport().rect()
    top_left = view.mapFromScene(rect.topLeft())
    bottom_right = view.mapFromScene(rect.bottomRight())
    assert viewport.contains(top_left), top_left
    assert viewport.contains(bottom_right), bottom_right


# ---------- RF-65: rueda del ratón ----------


def test_mouse_wheel_zooms_in_and_out_within_the_limits(tmp_path, monkeypatch):
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(400, 300)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    view = window._zoom_window.graphics_view
    assert view.transform().m11() == pytest.approx(1.0)
    wheel(view, +120)  # una muesca hacia arriba → factor 1.25
    assert view.transform().m11() == pytest.approx(1.25)
    for _ in range(30):
        wheel(view, +120)
    assert view.transform().m11() == pytest.approx(8.0), "tope 8×"
    for _ in range(40):
        wheel(view, -120)
    assert view.transform().m11() == pytest.approx(1.0), "suelo 1×"


# ---------- RF-66: arrastrar ----------


def test_dragging_the_image_pans_it(tmp_path, monkeypatch):
    # Imagen grande (1200×900): la ventana se queda en el tamaño de pantalla
    # → la escena excede el viewport → el arrastre desplaza los scrollbars.
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(1200, 900)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    view = window._zoom_window.graphics_view
    hbar, vbar = view.horizontalScrollBar(), view.verticalScrollBar()
    before = (hbar.value(), vbar.value())
    center = view.viewport().rect().center()
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(view.viewport(), center + QPoint(80, 60))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=center)
    QApplication.processEvents()
    after = (hbar.value(), vbar.value())
    assert after != before, f"el arrastre debe desplazar la imagen: {before} → {after}"


# ---------- RF-67: Escape y botón de cerrar ----------


def test_escape_closes_the_zoom_window_and_the_explorer_stays_usable(
    tmp_path, monkeypatch
):
    window = open_explorer(
        tmp_path,
        monkeypatch,
        cached={URL_A: image_bytes(400, 300)},
        has_next=True,
    )
    view_explorer = window.explorer_view
    click_thumbnail(view_explorer.cards()[0])
    zoom = window._zoom_window
    assert zoom.isVisible()
    zoom.activateWindow()
    QTest.keyClick(zoom, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not zoom.isVisible(), "Escape debe cerrar la ventana de zoom"
    # El Explorador sigue operativo: la paginación responde (RF-12/RF-40).
    requested: list[int] = []
    view_explorer.page_requested.connect(requested.append)
    assert view_explorer.next_button.isEnabled()
    view_explorer.next_button.click()
    assert requested == [2]


def test_close_button_closes_the_zoom_window(tmp_path, monkeypatch):
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(400, 300)}
    )
    click_thumbnail(window.explorer_view.cards()[0])
    zoom = window._zoom_window
    assert zoom.isVisible()
    zoom.close_button.click()
    QApplication.processEvents()
    assert not zoom.isVisible()


# ---------- RF-64: una sola instancia ----------


def test_opening_another_thumbnail_reuses_a_single_zoom_window(
    tmp_path, monkeypatch
):
    window = open_explorer(
        tmp_path,
        monkeypatch,
        cached={URL_A: image_bytes(400, 300), URL_B: image_bytes(64, 48)},
    )
    cards = window.explorer_view.cards()
    click_thumbnail(cards[0])
    zoom = window._zoom_window
    first_size = zoomed_image(window).pixmap().size()
    click_thumbnail(cards[1])
    assert window._zoom_window is zoom, "debe reutilizarse una sola instancia"
    assert zoom.isVisible()
    second_size = zoomed_image(window).pixmap().size()
    assert (second_size.width(), second_size.height()) == (64, 48)
    assert second_size != first_size, "la ventana debe mostrar la nueva imagen"


# ---------- RF-12: la cuadrícula queda intacta ----------


def test_clicking_a_thumbnail_does_not_emit_download_signals(tmp_path, monkeypatch):
    """C8 (RF-64): el clic en miniatura NO emite señales de descarga (fuera)."""
    window = open_explorer(
        tmp_path, monkeypatch, cached={URL_A: image_bytes(400, 300)}
    )
    card = window.explorer_view.cards()[0]
    assert not hasattr(card, "download_requested")  # señal dada de baja (C8)
    assert not hasattr(window.explorer_view, "download_requested")
    click_thumbnail(card)
    assert isinstance(window._zoom_window, ZoomWindow)  # solo el zoom


def test_clicking_a_thumbnail_does_not_change_the_grid_or_pagination(
    tmp_path, monkeypatch
):
    window = open_explorer(
        tmp_path,
        monkeypatch,
        cached={URL_A: image_bytes(400, 300)},
        count=3,
        has_next=True,
    )
    explorer = window.explorer_view
    ids_before = [card.model.id for card in explorer.cards()]
    page_before = explorer.page_label.text()
    grid_before = explorer.grid_layout().count()
    requested: list[int] = []
    explorer.page_requested.connect(requested.append)

    click_thumbnail(explorer.cards()[0])
    assert window._zoom_window is not None

    ids_after = [card.model.id for card in explorer.cards()]
    assert ids_after == ids_before, "el orden de la cuadrícula no cambia"
    assert explorer.page_label.text() == page_before
    assert explorer.grid_layout().count() == grid_before
    assert requested == [], "abrir el zoom no debe pedir páginas"
