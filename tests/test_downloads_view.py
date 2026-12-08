# tests/test_downloads_view.py — T18 (M6): Gestor de descargas.
# RF-15: el sistema muestra barras de progreso POR descarga en el gestor.
# Qt offscreen (tests/conftest.py).
from stlhub.core.models import DownloadTask, Model3D
from stlhub.ui.app import create_application
from stlhub.ui.views.downloads import DownloadsView

STATUS_TEXT = {
    "queued": "En cola",
    "running": "Descargando",
    "done": "Completada",
    "failed": "Fallida",
}


def make_task(
    i: int,
    status: str = "running",
    progress: float = 0.0,
    path: str | None = None,
    error: str | None = None,
) -> DownloadTask:
    model = Model3D(
        id=str(i),
        title=f"Modelo {i}",
        author=f"Autor {i}",
        platform="Printables",
        download_url=f"https://cdn.example.com/f/{i}.stl",
        formats=["stl"],
    )
    return DownloadTask(
        id=f"task-{i}",
        model=model,
        status=status,  # type: ignore[arg-type]
        progress=progress,
        path=path,
        error=error,
    )


def make_view() -> DownloadsView:
    create_application()  # QApplication única (offscreen)
    return DownloadsView()


# ---------- RF-15: una fila con barra de progreso por descarga ----------


def test_shows_one_row_with_progress_bar_per_task():
    view = make_view()
    view.set_tasks([make_task(1), make_task(2), make_task(3)])
    rows = view.rows()
    assert len(rows) == 3
    from PySide6.QtWidgets import QProgressBar

    assert all(isinstance(row.progress_bar, QProgressBar) for row in rows)


def test_progress_bar_reflects_each_download_progress():
    """RF-15: 0.0 → 0 %, 0.5 → 50 %, 1.0 → 100 % en SU barra."""
    view = make_view()
    view.set_tasks(
        [
            make_task(1, status="queued", progress=0.0),
            make_task(2, status="running", progress=0.5),
            make_task(3, status="done", progress=1.0),
        ]
    )
    rows = view.rows()
    assert [row.progress_bar.value() for row in rows] == [0, 50, 100]
    assert rows[0].progress_bar.minimum() == 0
    assert rows[0].progress_bar.maximum() == 100


def test_rows_keep_task_order_and_identity():
    view = make_view()
    view.set_tasks([make_task(1), make_task(2), make_task(3)])
    assert [row.task.id for row in view.rows()] == ["task-1", "task-2", "task-3"]


def test_row_shows_title_and_spanish_status():
    view = make_view()
    view.set_tasks(
        [
            make_task(1, status="queued"),
            make_task(2, status="running"),
            make_task(3, status="done"),
            make_task(4, status="failed"),
        ]
    )
    rows = view.rows()
    assert rows[0].title_label.text() == "Modelo 1"
    assert [row.status_label.text() for row in rows] == [
        STATUS_TEXT["queued"],
        STATUS_TEXT["running"],
        STATUS_TEXT["done"],
        STATUS_TEXT["failed"],
    ]


def test_done_row_shows_path_and_failed_row_shows_error():
    view = make_view()
    view.set_tasks(
        [
            make_task(1, status="done", progress=1.0, path="/home/u/Descargas/P/M/a.stl"),
            make_task(2, status="failed", progress=0.4, error="Malla corrupta"),
        ]
    )
    rows = view.rows()
    assert "/home/u/Descargas/P/M/a.stl" in rows[0].detail_label.text()
    assert "Malla corrupta" in rows[1].detail_label.text()


def test_update_task_refreshes_progress_in_place():
    """La cola actualiza el progreso sin repintar filas de más."""
    view = make_view()
    view.set_tasks([make_task(1, progress=0.25)])
    first_row = view.rows()[0]

    view.update_task(make_task(1, status="running", progress=0.75))

    assert len(view.rows()) == 1  # misma fila, sin duplicados
    assert view.rows()[0] is first_row
    assert first_row.progress_bar.value() == 75


def test_update_task_adds_unknown_task_as_new_row():
    view = make_view()
    view.set_tasks([make_task(1)])
    view.update_task(make_task(9, progress=0.1))
    assert len(view.rows()) == 2


def test_empty_state_shows_placeholder():
    view = make_view()
    view.set_tasks([])  # type: ignore[arg-type]
    assert view.rows() == []
    assert view.empty_label.isVisible() or not view.empty_label.isHidden()

    view.set_tasks([make_task(1)])
    assert view.empty_label.isHidden()


def test_set_tasks_replaces_previous_list():
    view = make_view()
    view.set_tasks([make_task(1), make_task(2)])
    view.set_tasks([make_task(3)])
    assert [row.task.id for row in view.rows()] == ["task-3"]


# ---------- RF-18/RF-20: «Reintentar» en las filas fallidas ----------


def test_retry_button_shown_only_for_failed_rows():
    """El botón aparece al fallar (o al refrescar a fallida) y oculta si no."""
    view = make_view()
    view.set_tasks(
        [
            make_task(1, status="running"),
            make_task(2, status="failed", error="Malla corrupta"),
        ]
    )
    rows = view.rows()
    assert rows[0].retry_button.isHidden()
    assert not rows[1].retry_button.isHidden()

    view.update_task(make_task(1, status="failed", error="Caido"))
    assert not rows[0].retry_button.isHidden()

    view.update_task(make_task(2, status="queued"))
    assert rows[1].retry_button.isHidden()


def test_retry_click_emits_the_task_id():
    """La vista reenvía la petición de reintento con el id de la tarea."""
    view = make_view()
    view.set_tasks([make_task(3, status="failed", error="Malla corrupta")])
    seen: list[str] = []
    view.retry_requested.connect(seen.append)

    view.rows()[0].retry_button.click()

    assert seen == ["task-3"]
