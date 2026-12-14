# src/stlhub/ui/views/explorer.py — vista Explorador (spec 001, T17)
# RF-12: cuadrícula paginada de tarjetas con miniatura, título, autor y
#        plataforma (enmienda C8: el botón de descarga queda fuera).
# RF-13 (en la vista): la miniatura se sirve de la caché local si existe
#        (sin volver a descargarla). Capa fina: sin red ni lógica de negocio.
# RF-64 (C8): pulsar la miniatura pide la ventana de zoom (la ventana decide).
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from stlhub.core.models import Model3D, Page
from stlhub.core.thumbnails import ThumbnailCache

GRID_COLUMNS = 4
THUMBNAIL_SIZE = 128
NO_THUMBNAIL_TEXT = "Sin miniatura"


class ModelCard(QFrame):
    """Tarjeta de resultado: miniatura + título + autor + plataforma."""

    # RF-45 (C5): piden abrir la página pública del diseño (la ventana decide)
    page_open_requested = Signal(str)  # URL de la página (nunca download_url)
    # RF-64 (C8): piden ampliar la miniatura pulsada (la ventana decide)
    thumbnail_zoom_requested = Signal(object)  # Model3D

    def __init__(self, model: Model3D, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self._has_thumbnail = False

        self.thumbnail_label = QLabel(NO_THUMBNAIL_TEXT)
        self.thumbnail_label.setFixedSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
        self.thumbnail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumbnail_label.setWordWrap(True)
        # RF-64 (C8): la miniatura es clicable (cursor de mano) solo cuando
        # hay imagen; el filtro emite la petición de zoom en el clic izquierdo.
        self.thumbnail_label.installEventFilter(self)

        self.title_label = QLabel(model.title)
        self.title_label.setWordWrap(True)
        self.author_label = QLabel(model.author)
        self.platform_label = QLabel(model.platform)

        layout = QVBoxLayout(self)
        layout.addWidget(self.thumbnail_label, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        layout.addWidget(self.author_label)
        layout.addWidget(self.platform_label)

        # RF-44 (C5): control de enlace SOLO si la plataforma conoce la URL de
        # la página; sin ella no se crea jamás (nunca un enlace roto).
        self.page_button: QPushButton | None = None
        if model.page_url:
            self.page_button = QPushButton("🔗 Abrir página")
            self.page_button.setToolTip(model.page_url)
            self.page_button.setAccessibleName(
                "Abrir la página del diseño en el navegador"
            )
            self.page_button.clicked.connect(
                lambda: self.page_open_requested.emit(self.model.page_url or "")
            )
            layout.addWidget(self.page_button)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt)
        """RF-64: clic en la miniatura con imagen → pide el zoom (RF-64)."""
        if (
            obj is self.thumbnail_label
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._has_thumbnail
        ):
            self.thumbnail_zoom_requested.emit(self.model)
            return True
        return super().eventFilter(obj, event)

    def set_thumbnail(self, path: Path | None) -> None:
        """Muestra la miniatura desde disco (caché local, RF-13) o el aviso."""
        self._has_thumbnail = False
        self.thumbnail_label.clear()
        if path is not None and Path(path).exists():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.thumbnail_label.setPixmap(
                    pixmap.scaled(
                        THUMBNAIL_SIZE,
                        THUMBNAIL_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                self._has_thumbnail = True
        if not self._has_thumbnail:
            self.thumbnail_label.setText(NO_THUMBNAIL_TEXT)
        self.thumbnail_label.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self._has_thumbnail
            else Qt.CursorShape.ArrowCursor
        )

    def has_thumbnail(self) -> bool:
        return self._has_thumbnail


class ExplorerView(QWidget):
    """RF-12: cuadrícula paginada de tarjetas + controles de paginación."""

    page_requested = Signal(int)  # la UI pide otra página (nunca bloquea: RF-28)
    page_open_requested = Signal(str)  # RF-45 (C5): abrir la página del diseño
    search_requested = Signal(str)  # el usuario lanza una búsqueda (texto recortado)
    # RF-64 (C8): miniatura pulsada → (model, path|None) resuelto en la caché
    thumbnail_zoom_requested = Signal(object)

    def __init__(
        self, cache: ThumbnailCache | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._cache = cache
        self._cards: list[ModelCard] = []
        self._page = 1

        # Barra de búsqueda (RF-6): solo emite; la ventana decide y ejecuta.
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("Busca modelos 3D… (p. ej. soporte para celular)")
        self.search_field.setClearButtonEnabled(True)
        self.search_button = QPushButton("Buscar")
        self.search_button.clicked.connect(self._emit_search)
        self.search_field.returnPressed.connect(self._emit_search)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)

        self.previous_button = QPushButton("◀ Anterior")
        self.next_button = QPushButton("Siguiente ▶")
        self.page_label = QLabel("Página 1")
        self.previous_button.clicked.connect(self.previous_page)
        self.next_button.clicked.connect(self.next_page)

        pagination = QHBoxLayout()
        pagination.addWidget(self.previous_button)
        pagination.addWidget(self.page_label)
        pagination.addWidget(self.next_button)
        pagination.addStretch(1)

        self._grid = QGridLayout()
        grid_host = QWidget()
        grid_host.setLayout(self._grid)

        # RF-40 (C4): la cuadrícula Y la paginación viven dentro de un área de
        # desplazamiento; sin ella, 24 tarjetas (≈1500 px) empujaban los
        # botones ◀/▶ fuera de una ventana de 720 px (defecto medido en vivo).
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.addWidget(grid_host)
        content_layout.addLayout(pagination)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)  # la altura la mide el contenido
        self.scroll_area.setWidget(content)
        # Cambiar de página NO reinicia el scroll (no se toca `setValue`):
        # quien está junto a los botones no debe bajar de nuevo (RF-40).

        search_row = QHBoxLayout()
        search_row.addWidget(self.search_field, stretch=1)
        search_row.addWidget(self.search_button)

        # Búsqueda y estado quedan FUERA del scroll (siempre visibles).
        root = QVBoxLayout(self)
        root.addLayout(search_row)
        root.addWidget(self.status_label)
        root.addWidget(self.scroll_area)

    def cards(self) -> list[ModelCard]:
        """Tarjetas actuales (en el orden de la página)."""
        return list(self._cards)

    def grid_layout(self) -> QGridLayout:
        return self._grid

    def set_page(self, page: Page) -> None:
        """RF-12: pinta la página completa (cuadrícula + miniaturas + paginación)."""
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._cards.clear()

        for index, model in enumerate(page.items):
            card = ModelCard(model)
            card.page_open_requested.connect(self.page_open_requested.emit)
            card.thumbnail_zoom_requested.connect(self._on_card_thumbnail_zoom)
            card.set_thumbnail(self._thumbnail_for(model))
            self._grid.addWidget(card, index // GRID_COLUMNS, index % GRID_COLUMNS)
            self._cards.append(card)

        self._page = page.page
        self.page_label.setText(f"Página {page.page}")
        self.previous_button.setEnabled(page.page > 1)
        self.next_button.setEnabled(page.has_next)

    def previous_page(self) -> None:
        if self.previous_button.isEnabled():
            self.page_requested.emit(self._page - 1)

    def next_page(self) -> None:
        if self.next_button.isEnabled():
            self.page_requested.emit(self._page + 1)

    def set_status(self, text: str) -> None:
        """Resumen de la última búsqueda para el usuario (RF-11, RF-32)."""
        self.status_label.setText(text)

    def _emit_search(self) -> None:
        """Botón Buscar / Enter: emite la consulta recortada (aunque esté vacía)."""
        self.search_requested.emit(self.search_field.text().strip())

    def _thumbnail_for(self, model: Model3D) -> Path | None:
        """RF-13: sirve de la caché local; nunca descarga aquí (RF-28: sin bloqueo)."""
        if self._cache is None or not model.thumbnail:
            return None
        return self._cache.get(model.thumbnail)

    def _on_card_thumbnail_zoom(self, model: Model3D) -> None:
        """RF-64: resuelve el path en la caché local (sin red) y lo re-emite."""
        self.thumbnail_zoom_requested.emit((model, self._thumbnail_for(model)))

    def set_thumbnail_for(self, model_id: str, path: Path) -> None:
        """RF-41 (C4): pinta la miniatura resolviendo la tarjeta por `id`.

        Se resuelve SIEMPRE después del `await`, contra `cards()` actual:
        `set_page()` elimina las tarjetas viejas con `deleteLater`, así que
        nunca se mantiene una referencia a un widget entre corutinas.
        """
        for card in self._cards:
            if card.model.id == model_id:
                card.set_thumbnail(path)
                return
