# src/stlhub/ui/views/zoom.py — ventana de ampliación de miniaturas (C8)
# RF-64: al pulsar la miniatura se abre una ventana aparte con la imagen al
#        mayor tamaño posible conservando la proporción (1× inicial, sin red:
#        solo el pixmap ya servido por la caché local, RF-13/RF-34).
# RF-65: la rueda del ratón acerca/aleja entre 1× y 8× (factor 1.25 por
#        muesca) manteniendo el punto bajo el cursor.
# RF-66: arrastrando con el botón izquierdo se desplaza la imagen.
# RF-67: Escape o el botón «✕ Cerrar» cierran la ventana.
# Capa fina de UI: sin red ni lógica de negocio (constitución nº 3).
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ZOOM_MIN = 1.0  # 1× = tamaño natural de la imagen
ZOOM_MAX = 8.0  # tope superior del acercamiento (RF-65)
ZOOM_STEP = 1.25  # factor por muesca de la rueda (RF-65)
MIN_WINDOW = QSize(360, 300)  # la ventana nunca queda minúscula


class _ZoomView(QGraphicsView):
    """Vista con rueda (RF-65), arrastre (RF-66) y Escape (RF-67)."""

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt)
        scene = self.scene()
        if scene is None or not scene.items():
            event.ignore()
            return
        current = self.transform().m11()
        factor = ZOOM_STEP if event.angleDelta().y() > 0 else 1.0 / ZOOM_STEP
        target = max(ZOOM_MIN, min(ZOOM_MAX, current * factor))
        if target != current:
            # `AnchorUnderMouse` conserva el punto bajo el cursor (RF-65).
            self.scale(target / current, target / current)
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.window().close()  # RF-67
            event.accept()
            return
        super().keyPressEvent(event)


class ZoomWindow(QWidget):
    """RF-64: ventana aparte con la miniatura ampliada.

    Instancia única (patrón `_open_calculator`): quien la abre reutiliza la
    existente y solo cambia la imagen. Top-level, no modal, sin tocar el
    Explorador ni la cuadrícula (RF-12 intacto).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Vista ampliada")

        self.graphics_view = _ZoomView()
        self.graphics_view.setDragMode(QGraphicsView.ScrollHandDrag)  # RF-66
        self.graphics_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.graphics_view.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )

        self.close_button = QPushButton("✕ Cerrar")
        self.close_button.clicked.connect(self.close)  # RF-67

        top_row = QHBoxLayout()
        top_row.addStretch(1)
        top_row.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addWidget(self.graphics_view, stretch=1)

        self._image_path: Path | None = None
        self._image_size: QSize | None = None
        self.resize(640, 520)

    # ---------- RF-64: imagen y encaje inicial ----------

    def set_image(self, path: Path | None) -> bool:
        """Carga el pixmap de disco; `False` si no hay imagen (no se abre)."""
        if path is None:
            return False
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return False
        scene = QGraphicsScene(self)
        scene.addPixmap(pixmap)
        self.graphics_view.setScene(scene)
        self.graphics_view.resetTransform()  # vuelve a 1× con cada imagen
        self._image_path = Path(path)
        self._image_size = pixmap.size()
        if self.isVisible():
            self._fit_window_to_image()
        return True

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        """RF-64: al mostrarse, la ventana crece hasta el mayor tamaño posible.

        El ajuste va diferido (timer 0): el viewport solo tiene medidas reales
        cuando el `show()` ya terminó, y con ellas la ventana pasa a medir
        exactamente lo que la imagen necesita para caber entera.
        """
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_window_to_image)

    def _fit_window_to_image(self) -> None:
        """La ventana crece hasta el mayor tamaño posible (la imagen natural
        más un pequeño margen para que quede CONTENIDA en el viewport), sin
        pasar del área disponible de la pantalla; si la imagen es mayor que la
        pantalla, la ventana se queda en pantalla y se navega arrastrando
        (RF-66)."""
        if self._image_size is None or not self.isVisible():
            return
        self.layout().activate()
        viewport = self.graphics_view.viewport().size()
        if viewport.width() <= 0 or viewport.height() <= 0:
            return
        margin = 8  # el borde inferior/derecho también debe caber (QRect)
        delta = QSize(
            self._image_size.width() + margin, self._image_size.height() + margin
        ) - viewport
        target = (self.size() + delta).expandedTo(MIN_WINDOW)
        screen = QApplication.primaryScreen()
        if screen is not None:
            target = target.boundedTo(screen.availableGeometry().size())
        if target != self.size():
            self.resize(target)

    # ---------- RF-65/RF-67: consulta y teclado ----------

    def scale_factor(self) -> float:
        """Escala actual de la imagen (1.0 = tamaño natural)."""
        return self.graphics_view.transform().m11()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)
