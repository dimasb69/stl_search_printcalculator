# src/stlhub/ui/views/downloads.py — Gestor de descargas (spec 001, T18)
# RF-15: barras de progreso por descarga (una fila por tarea de la cola).
# RF-18/RF-20: las filas fallidas muestran «Reintentar» (T23) → resubmit.
# RF-30: es una de las tres vistas navegables.
# Capa fina: solo pinta `DownloadTask`; la cola vive en core (RF-14, sin Qt).
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from stlhub.core.models import DownloadTask

STATUS_TEXT = {
    "queued": "En cola",
    "running": "Descargando",
    "done": "Completada",
    "failed": "Fallida",
}
EMPTY_TEXT = "Sin descargas todavía."


class DownloadRow(QFrame):
    """Fila de una descarga: título, plataforma, estado, progreso y detalle."""

    retry_requested = Signal(str)  # id de la tarea que el usuario quiere reintentar

    def __init__(self, task: DownloadTask, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task = task
        self.title_label = QLabel(task.model.title)
        self.platform_label = QLabel(task.model.platform)
        self.status_label = QLabel(STATUS_TEXT[task.status])
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(round(task.progress * 100))
        self.detail_label = QLabel(self._detail_for(task))
        self.detail_label.setWordWrap(True)
        self.retry_button = QPushButton("Reintentar")
        self.retry_button.clicked.connect(
            lambda: self.retry_requested.emit(self.task.id)
        )
        self.retry_button.setVisible(task.status == "failed")

        layout = QVBoxLayout(self)
        layout.addWidget(self.title_label)
        layout.addWidget(self.platform_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.retry_button)

    @staticmethod
    def _detail_for(task: DownloadTask) -> str:
        if task.status == "failed" and task.error:
            return task.error
        if task.status == "done" and task.path:
            return task.path
        return ""

    def refresh(self, task: DownloadTask) -> None:
        """Actualiza la fila con el estado/avance más reciente de la tarea."""
        self.task = task
        self.title_label.setText(task.model.title)
        self.status_label.setText(STATUS_TEXT[task.status])
        self.progress_bar.setValue(round(task.progress * 100))
        self.detail_label.setText(self._detail_for(task))
        self.retry_button.setVisible(task.status == "failed")


class DownloadsView(QWidget):
    """RF-15: lista de descargas con su barra de progreso individual."""

    retry_requested = Signal(str)  # reenvía el «Reintentar» de una fila (RF-18/20)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[DownloadRow] = []
        self.empty_label = QLabel(EMPTY_TEXT)

        self._list_layout = QVBoxLayout()
        host = QWidget()
        host.setLayout(self._list_layout)

        root = QVBoxLayout(self)
        root.addWidget(self.empty_label)
        root.addWidget(host)
        root.addStretch(1)

    def rows(self) -> list[DownloadRow]:
        return list(self._rows)

    def set_tasks(self, tasks: list[DownloadTask]) -> None:
        """Repinta la lista completa (estado inicial o refresco de la cola)."""
        self._clear()
        for task in tasks:
            self._append_row(task)
        self.empty_label.setVisible(not self._rows)

    def update_task(self, task: DownloadTask) -> None:
        """Actualiza la fila existente (o la añade si es nueva)."""
        for row in self._rows:
            if row.task.id == task.id:
                row.refresh(task)
                return
        self._append_row(task)
        self.empty_label.setVisible(not self._rows)

    def _append_row(self, task: DownloadTask) -> None:
        row = DownloadRow(task)
        row.retry_requested.connect(self.retry_requested.emit)
        self._list_layout.addWidget(row)
        self._rows.append(row)

    def _clear(self) -> None:
        for row in self._rows:
            self._list_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
