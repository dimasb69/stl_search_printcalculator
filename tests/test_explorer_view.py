# tests/test_explorer_view.py — T17 (M6): vista Explorador.
# RF-12: cuadrícula paginada de tarjetas con miniatura, título, autor,
#        plataforma y botón de descarga.
# RF-13 (en la vista): las miniaturas se muestran desde la caché local
#        (sin volver a descargar). Qt en modo offscreen (tests/conftest.py).
from stlhub.core.models import Model3D, Page
from stlhub.core.thumbnails import ThumbnailCache
from stlhub.ui.app import create_application
from stlhub.ui.views.explorer import ExplorerView, ModelCard
from test_thumbnails import png_bytes  # PNG real ya generado en T17


def make_model(i: int, platform: str = "Printables") -> Model3D:
    return Model3D(
        id=str(i),
        title=f"Modelo {i}",
        author=f"Autor {i}",
        platform=platform,
        thumbnail=f"https://cdn.example.com/t/{i}.png",
        download_url=f"https://cdn.example.com/f/{i}.stl",
        formats=["stl"],
    )


def make_page(count: int, page: int = 1, has_next: bool = False) -> Page:
    return Page(
        items=[make_model(i) for i in range(count)],
        page=page,
        page_size=24,
        total=count if not has_next else None,
        has_next=has_next,
    )


def make_view(tmp_path=None, **kwargs) -> ExplorerView:
    create_application()  # QApplication única (offscreen)
    cache = None
    if tmp_path is not None:
        cache = ThumbnailCache(tmp_path / "thumbs", **kwargs)
    return ExplorerView(cache=cache)


# ---------- RF-12: cuadrícula de tarjetas ----------


def test_grid_shows_one_card_per_result_in_order():
    view = make_view()
    view.set_page(make_page(5))
    cards = view.cards()
    assert len(cards) == 5
    assert all(isinstance(card, ModelCard) for card in cards)
    assert [card.model.id for card in cards] == [str(i) for i in range(5)]


def test_card_shows_title_author_platform_and_download_button():
    view = make_view()
    view.set_page(make_page(1))
    card = view.cards()[0]
    assert card.title_label.text() == "Modelo 0"
    assert card.author_label.text() == "Autor 0"
    assert card.platform_label.text() == "Printables"
    assert card.download_button.text() == "Descargar"
    assert card.download_button.isVisible() or card.download_button.isEnabled()


def test_set_page_replaces_previous_results_without_duplicates():
    view = make_view()
    view.set_page(make_page(5))
    view.set_page(make_page(3, page=2))
    cards = view.cards()
    assert len(cards) == 3  # no se acumulan tarjetas viejas


def test_grid_organizes_cards_in_rows_of_four():
    """Cuadrícula: 5 tarjetas → 2 filas (4 + 1) en una rejilla de 4 columnas."""
    view = make_view()
    view.set_page(make_page(5))
    layout = view.grid_layout()
    assert layout.columnCount() >= 4
    # la última tarjeta ocupa fila 1, columna 1 (0-based: 5º = 4//4=1, 4%4=0)
    last_position = layout.getItemPosition(len(view.cards()) - 1)
    assert last_position[0] == 1  # fila 1
    assert last_position[1] == 0  # columna 0


# ---------- RF-12: paginación ----------


def test_first_page_disables_previous_and_enables_next_when_has_next():
    view = make_view()
    view.set_page(make_page(5, page=1, has_next=True))
    assert not view.previous_button.isEnabled()
    assert view.next_button.isEnabled()
    assert view.page_label.text() == "Página 1"


def test_last_page_enables_previous_and_disables_next():
    view = make_view()
    view.set_page(make_page(2, page=3, has_next=False))
    assert view.previous_button.isEnabled()
    assert not view.next_button.isEnabled()
    assert view.page_label.text() == "Página 3"


def test_clicking_next_requests_next_page():
    view = make_view()
    view.set_page(make_page(5, page=1, has_next=True))
    requested: list[int] = []
    view.page_requested.connect(requested.append)
    view.next_button.click()
    assert requested == [2]


def test_clicking_previous_requests_previous_page():
    view = make_view()
    view.set_page(make_page(5, page=2, has_next=True))
    requested: list[int] = []
    view.page_requested.connect(requested.append)
    view.previous_button.click()
    assert requested == [1]


def test_disabled_buttons_do_not_request_pages():
    view = make_view()
    view.set_page(make_page(5, page=1, has_next=False))
    requested: list[int] = []
    view.page_requested.connect(requested.append)
    view.previous_button.click()
    view.next_button.click()
    assert requested == []  # ambos deshabilitados


# ---------- RF-12: botón de descarga de la tarjeta ----------


def test_download_button_emits_model_from_card():
    view = make_view()
    view.set_page(make_page(1))
    emitted: list[Model3D] = []
    view.download_requested.connect(emitted.append)
    view.cards()[0].download_button.click()
    assert len(emitted) == 1
    assert emitted[0].id == "0"


# ---------- RF-13 en la vista: miniaturas desde caché ----------


def test_card_displays_thumbnail_served_from_cache(tmp_path):
    view = make_view(tmp_path)
    url = make_model(0).thumbnail
    cache = ThumbnailCache(tmp_path / "thumbs")
    path = cache.put(url, png_bytes())  # miniatura ya en caché
    assert path.exists()

    view.set_page(make_page(1))

    card = view.cards()[0]
    assert card.has_thumbnail()  # servida de la caché local, sin red


def test_card_without_cached_thumbnail_shows_placeholder(tmp_path):
    view = make_view(tmp_path)
    view.set_page(make_page(1))  # la url NO está en caché
    assert not view.cards()[0].has_thumbnail()


def test_model_without_thumbnail_url_has_no_image(tmp_path):
    view = make_view(tmp_path)
    without_thumb = make_model(7).model_copy(update={"thumbnail": None})
    page = Page(
        items=[without_thumb], page=1, page_size=24, has_next=False
    )
    view.set_page(page)
    assert not view.cards()[0].has_thumbnail()


# ---------- RF-40 (C4/T37): paginación alcanzable por desplazamiento ----------


def _make_full_view(tmp_path=None, cards: int = 24) -> ExplorerView:
    """Vista con 24 tarjetas (la evidencia en vivo: grid de 1524 px)."""
    create_application()
    cache = ThumbnailCache(tmp_path / "thumbs") if tmp_path else None
    view = ExplorerView(cache=cache)
    view.resize(1100, 720)
    view.show()
    view.set_page(make_page(cards, has_next=True))
    return view


def test_pagination_is_reachable_by_scrolling_in_1100x720():
    """RF-40 (T37): en 1100×720 con 24 tarjetas la paginación es alcanzable.

    Regresión del defecto medido en vivo: los botones ◀/▶ quedaban en
    y≈1713 (fuera de una ventana de 720 px) porque la cuadrícula no estaba
    en un área de desplazamiento.
    """
    from PySide6.QtWidgets import QApplication, QScrollArea

    view = _make_full_view()
    scroll = next(
        (w for w in view.findChildren(QScrollArea) if w.isAncestorOf(view.previous_button)),
        None,
    )
    assert scroll is not None, "la paginación debe vivir dentro de un QScrollArea"
    # El layout necesita dos pasos de eventos para asentar la altura del
    # contenido dentro del área de desplazamiento (medido: 0 → 913).
    for _ in range(3):
        QApplication.processEvents()
    bar = scroll.verticalScrollBar()
    assert bar.maximum() > 0, "con 24 tarjetas el contenido debe exceder el viewport"
    bar.setValue(bar.maximum())  # el usuario desliza hasta el final
    QApplication.processEvents()

    viewport = scroll.viewport()
    for button in (view.previous_button, view.next_button):
        pos = button.mapTo(viewport, button.rect().topLeft())
        bottom = pos.y() + button.height()
        assert 0 <= pos.y() and bottom <= viewport.height(), (
            f"«{button.text()}» queda fuera del viewport tras el scroll (RF-40)"
        )


def test_search_bar_stays_outside_the_scroll_area():
    """RF-40 (T37): barra de búsqueda y estado fijas, FUERA del scroll."""
    from PySide6.QtWidgets import QScrollArea

    view = _make_full_view()
    scroll = next(iter(view.findChildren(QScrollArea)), None)
    assert scroll is not None, "debe existir un área de desplazamiento"
    for widget in (view.search_field, view.search_button, view.status_label):
        assert not widget.isAncestorOf(scroll) and not scroll.isAncestorOf(widget), (
            f"«{widget.objectName() or type(widget).__name__}» no debe desplazarse"
        )


# ---------- T48 (C5): RF-44 — icono de enlace bajo «Descargar» ----------


def _linked_page(count: int = 1) -> Page:
    """Página cuyos modelos SÍ traen `page_url` (RF-43)."""
    items = [
        Model3D(
            id=str(i),
            title=f"Modelo {i}",
            author=f"Autor {i}",
            platform="Printables",
            thumbnail=f"https://cdn.example.com/t/{i}.png",
            download_url=f"https://cdn.example.com/f/{i}.stl",
            page_url=f"https://www.printables.com/model/{i}-modelo-{i}",
            formats=["stl"],
        )
        for i in range(count)
    ]
    return Page(items=items, page=1, page_size=24, total=count, has_next=False)


def test_card_with_page_url_shows_link_button_below_download():
    """RF-44: con `page_url` → control visible DEBAJO de «Descargar»."""
    view = make_view()
    view.set_page(_linked_page())
    card = view.cards()[0]
    assert card.page_button is not None
    assert card.page_button.isEnabled()
    layout = card.layout()
    assert layout.indexOf(card.page_button) > layout.indexOf(card.download_button)
    assert card.page_button.toolTip() == "https://www.printables.com/model/0-modelo-0"
    assert card.page_button.accessibleName() == (
        "Abrir la página del diseño en el navegador"
    )


def test_card_without_page_url_has_no_link_button():
    """RF-44: sin `page_url` → NO existe el control (nunca enlace roto)."""
    view = make_view()
    view.set_page(make_page(3))  # make_model no lleva page_url → None
    for card in view.cards():
        assert card.page_button is None
