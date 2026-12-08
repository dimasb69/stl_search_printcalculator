# tests/test_download_queue.py — T11 (M4): cola de descargas con Semaphore(3)
# RF-14 (máx. 3 simultáneas, resto en cola, asíncrono) y RF-15 (progreso por
# descarga para las barras del gestor).
import asyncio

import pytest

from stlhub.core.download import DEFAULT_MAX_CONCURRENT, DownloadQueue
from stlhub.core.errors import NetworkError
from stlhub.core.models import DownloadTask, Model3D


def make_task(task_id: str) -> DownloadTask:
    model = Model3D(
        id=f"p:{task_id}",
        title=task_id,
        author="tester",
        platform="Printables",
        download_url=f"https://cdn.example/{task_id}.stl",
        formats=["stl"],
    )
    return DownloadTask(id=task_id, model=model, status="queued", progress=0.0)


class Tracker:
    """Cuenta cuántos workers están activos a la vez."""

    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    def enter(self) -> None:
        self.active += 1
        self.max_active = max(self.max_active, self.active)

    def leave(self) -> None:
        self.active -= 1


def make_worker(tracker: Tracker, delay: float = 0.05):
    async def worker(task: DownloadTask, report) -> None:
        tracker.enter()
        try:
            report(0.1)
            await asyncio.sleep(delay)
            report(0.9)
        finally:
            tracker.leave()

    return worker


# ---------- RF-14: máximo 3 simultáneas, resto en cola ----------


def test_default_concurrency_is_three():
    """RF-14: la cola limita por defecto a 3 descargas simultáneas."""
    assert DEFAULT_MAX_CONCURRENT == 3
    assert DownloadQueue().max_concurrent == 3


def test_invalid_max_concurrent_rejected():
    with pytest.raises(ValueError):
        DownloadQueue(max_concurrent=0)


def test_never_runs_more_than_three_simultaneously():
    """RF-14: con 10 tareas, NUNCA hay más de 3 activas a la vez."""
    tracker = Tracker()
    queue = DownloadQueue()
    tasks = [make_task(f"t{i}") for i in range(10)]

    async def main() -> list[DownloadTask]:
        return list(
            await asyncio.gather(
                *(queue.submit(t, make_worker(tracker)) for t in tasks)
            )
        )

    results = asyncio.run(main())
    assert tracker.max_active == 3, f"máx observado: {tracker.max_active}"
    assert len(results) == 10
    assert all(t.status == "done" for t in results)  # la cola no pierde tareas


def test_waiting_tasks_stay_queued_until_a_slot_frees():
    """RF-14: las que esperan permanecen `queued`; entran al liberar hueco."""
    gate = asyncio.Event()
    tracker = Tracker()

    async def blocking_worker(task: DownloadTask, report) -> None:
        tracker.enter()
        try:
            await gate.wait()
        finally:
            tracker.leave()

    async def main() -> list[DownloadTask]:
        queue = DownloadQueue()
        tasks = [make_task(f"t{i}") for i in range(6)]
        pending = [
            asyncio.create_task(queue.submit(t, blocking_worker)) for t in tasks
        ]
        # esperar a que las 3 primeras estén realmente ejecutándose
        for _ in range(200):
            if tracker.active == 3:
                break
            await asyncio.sleep(0.005)
        await asyncio.sleep(0.02)  # margen: si hubiera 4.ª, ya habría entrado
        assert tracker.active == 3, f"activas: {tracker.active}"
        assert tasks[0].status == "running"
        assert tasks[3].status == "queued"  # aún sin hueco
        assert tasks[4].status == "queued"
        assert tasks[5].status == "queued"
        gate.set()  # liberar las 3 → las demás entran
        return list(await asyncio.gather(*pending))

    results = asyncio.run(main())
    assert [t.status for t in results] == ["done"] * 6


def test_configurable_concurrency_respected():
    """Límite configurable: con max_concurrent=1 nunca hay 2 activas."""
    tracker = Tracker()
    queue = DownloadQueue(max_concurrent=1)
    tasks = [make_task(f"t{i}") for i in range(4)]

    async def main() -> list[DownloadTask]:
        return list(
            await asyncio.gather(
                *(queue.submit(t, make_worker(tracker, delay=0.01)) for t in tasks)
            )
        )

    results = asyncio.run(main())
    assert tracker.max_active == 1
    assert all(t.status == "done" for t in results)


# ---------- RF-15: progreso por descarga ----------


def test_progress_updates_task_and_notifies_bar():
    """RF-15: cada descarga emite progreso (0..1) para SU barra."""
    events: list[tuple[str, float, str]] = []
    queue = DownloadQueue(on_progress=lambda t: events.append((t.id, t.progress, t.status)))

    async def worker(task: DownloadTask, report) -> None:
        report(0.0)
        report(0.5)
        report(0.75)

    async def main() -> DownloadTask:
        return await queue.submit(make_task("dl1"), worker)

    task = asyncio.run(main())
    assert task.status == "done"
    assert task.progress == 1.0  # completada → barra al 100%
    progresses = [p for tid, p, _ in events if tid == "dl1"]
    assert 0.5 in progresses and 0.75 in progresses
    assert progresses[-1] == 1.0
    assert all(0.0 <= p <= 1.0 for p in progresses)  # barra siempre válida


def test_progress_is_per_task_for_parallel_downloads():
    """RF-15: barras independientes por tarea (cada id notifica su progreso)."""
    events: list[tuple[str, float]] = []
    queue = DownloadQueue(on_progress=lambda t: events.append((t.id, t.progress)))

    async def worker(task: DownloadTask, report) -> None:
        report(0.5)
        await asyncio.sleep(0.02)
        report(1.0)

    async def main() -> list[DownloadTask]:
        tasks = [make_task(f"t{i}") for i in range(3)]
        return list(
            await asyncio.gather(*(queue.submit(t, worker) for t in tasks))
        )

    results = asyncio.run(main())
    for task in results:
        mine = [p for tid, p in events if tid == task.id]
        assert len(mine) >= 2, f"tarea {task.id} sin progreso por paso"
    assert all(t.progress == 1.0 for t in results)


def test_progress_clamped_to_valid_range():
    """Progreso fuera de rango se acota a 0..1 (barras siempre válidas)."""
    queue = DownloadQueue()

    async def worker(task: DownloadTask, report) -> None:
        report(-0.5)
        report(3.0)

    task = asyncio.run(queue.submit(make_task("t"), worker))
    assert task.status == "done"
    assert task.progress == 1.0


def test_status_sequence_queued_running_done():
    """RF-14/RF-15: la tarea pasa queued → running → done."""
    statuses: list[str] = []
    queue = DownloadQueue(on_progress=lambda t: statuses.append(t.status))

    async def worker(task: DownloadTask, report) -> None:
        report(0.5)

    task = asyncio.run(queue.submit(make_task("t"), worker))
    assert statuses[0] == "running"
    assert statuses[-1] == "done"
    assert task.status == "done"


# ---------- Fallo de una descarga no rompe la cola ----------


def test_failed_task_records_error_and_queue_continues():
    """Fallo de UNA descarga → fallida con mensaje; el resto termina."""
    queue = DownloadQueue()

    async def worker(task: DownloadTask, report) -> None:
        if task.id == "bad":
            raise NetworkError("Sin conexión al servidor.")
        report(0.5)

    async def main() -> list[DownloadTask]:
        tasks = [make_task("a"), make_task("bad"), make_task("b")]
        return list(
            await asyncio.gather(*(queue.submit(t, worker) for t in tasks))
        )

    results = asyncio.run(main())
    by_id = {t.id: t for t in results}
    assert by_id["bad"].status == "failed"
    assert by_id["bad"].error == "Sin conexión al servidor."
    assert by_id["a"].status == "done"
    assert by_id["b"].status == "done"


def test_failure_releases_slot_for_waiting_tasks():
    """El hueco de una fallida se libera (semáforo) para las que esperaban."""
    queue = DownloadQueue(max_concurrent=1)

    async def worker(task: DownloadTask, report) -> None:
        if task.id == "first":
            raise NetworkError("fallo primero")
        report(0.5)

    async def main() -> list[DownloadTask]:
        tasks = [make_task("first"), make_task("second")]
        return list(
            await asyncio.gather(*(queue.submit(t, worker) for t in tasks))
        )

    results = asyncio.run(main())
    assert [t.status for t in results] == ["failed", "done"]


def test_unexpected_worker_error_marks_failed_without_crashing():
    """RF-32: error inesperado del worker → fallida con mensaje genérico."""
    queue = DownloadQueue()

    async def worker(task: DownloadTask, report) -> None:
        raise RuntimeError("bug interno")

    task = asyncio.run(queue.submit(make_task("t"), worker))
    assert task.status == "failed"
    assert task.error  # mensaje genérico en español, sin traza
