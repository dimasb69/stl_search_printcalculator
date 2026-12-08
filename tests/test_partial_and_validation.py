# tests/test_partial_and_validation.py — T13 (M4): .partial/interrupción,
# validación con trimesh (.stl suelto y .zip → cada malla) y reintento.
# RF-18 (interrupción → descarta parcial, fallida, reintento posible),
# RF-19 (validación de integridad; .zip → extraer y validar cada malla),
# RF-20 (validación fallida → elimina, marca fallida, reintento posible).
import asyncio
import zipfile
from pathlib import Path

import pytest

from stlhub.core.download import (
    DownloadQueue,
    fetch_and_validate,
    partial_path,
    validate_mesh_file,
)
from stlhub.core.errors import DownloadError, NetworkError
from stlhub.core.models import DownloadTask, Model3D

VALID_STL = b"""solid tri
  facet normal 0 0 1
    outer loop
      vertex 0 0 0
      vertex 1 0 0
      vertex 0 1 0
    endloop
  endfacet
endsolid tri
"""

CORRUPT_STL = b"this is definitely not a mesh \x00\xff garbage"


def write_fetch(data: bytes):
    """Fetch que escribe `data` completo en el parcial."""

    async def fetch(partial: Path) -> None:
        partial.write_bytes(data)

    return fetch


def interrupting_fetch(data: bytes = b"half"):
    """Fetch que escribe una parte y luego «se interrumpe»."""

    async def fetch(partial: Path) -> None:
        partial.write_bytes(data)
        raise NetworkError("Conexión perdida a mitad de descarga.")

    return fetch


# ---------- Temporal .partial ----------


def test_partial_path_appends_suffix(tmp_path):
    dest = tmp_path / "benchy.stl"
    assert partial_path(dest) == tmp_path / "benchy.stl.partial"


def test_successful_download_leaves_only_final_file(tmp_path):
    dest = tmp_path / "benchy.stl"
    result = asyncio.run(fetch_and_validate(write_fetch(VALID_STL), dest))
    assert result == dest
    assert dest.exists()
    assert dest.read_bytes() == VALID_STL
    assert not partial_path(dest).exists()  # el .partial ya no existe


# ---------- RF-18: interrupción ----------


def test_interrupted_download_discards_partial(tmp_path):
    """RF-18: interrupción → se descarta el parcial, NO hay archivo final."""
    dest = tmp_path / "benchy.stl"
    with pytest.raises(NetworkError):
        asyncio.run(fetch_and_validate(interrupting_fetch(), dest))
    assert not dest.exists()
    assert not partial_path(dest).exists()  # parcial descartado


def test_cancellation_discards_partial(tmp_path):
    """RF-18: cancelación (Ctrl+C/abort) también descarta el parcial."""

    async def fetch(partial: Path) -> None:
        partial.write_bytes(b"half")
        raise asyncio.CancelledError()

    dest = tmp_path / "benchy.stl"
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(fetch_and_validate(fetch, dest))
    assert not dest.exists()
    assert not partial_path(dest).exists()


def test_retry_after_interruption_succeeds(tmp_path):
    """RF-18: tras el fallo se puede reintentar limpiamente."""
    dest = tmp_path / "benchy.stl"
    with pytest.raises(NetworkError):
        asyncio.run(fetch_and_validate(interrupting_fetch(), dest))
    # reintento con red recuperada
    result = asyncio.run(fetch_and_validate(write_fetch(VALID_STL), dest))
    assert result == dest
    assert dest.read_bytes() == VALID_STL
    assert not partial_path(dest).exists()  # sin restos del intento fallido


# ---------- RF-19: validación de malla suelta ----------


def test_valid_stl_passes_validation(tmp_path):
    """RF-19: malla válida → descarga completa."""
    dest = tmp_path / "tri.stl"
    result = asyncio.run(fetch_and_validate(write_fetch(VALID_STL), dest))
    assert result == dest


def test_validate_mesh_file_accepts_valid_stl(tmp_path):
    stl = tmp_path / "tri.stl"
    stl.write_bytes(VALID_STL)
    validate_mesh_file(stl, ".stl")  # no lanza


def test_validate_mesh_file_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.stl"
    bad.write_bytes(CORRUPT_STL)
    with pytest.raises(DownloadError):
        validate_mesh_file(bad, ".stl")


def test_validate_mesh_file_rejects_empty_mesh(tmp_path):
    """Malla sin ningún triángulo → integridad inválida (RF-19)."""
    empty = tmp_path / "empty.stl"
    empty.write_bytes(b"solid empty\nendsolid empty\n")
    with pytest.raises(DownloadError):
        validate_mesh_file(empty, ".stl")


# ---------- RF-20: malla corrupta → elimina y falla ----------


def test_corrupt_stl_marks_failure_and_is_deleted(tmp_path):
    """RF-20: validación falla → se elimina todo y se propaga el error."""
    dest = tmp_path / "bad.stl"
    with pytest.raises(DownloadError) as excinfo:
        asyncio.run(fetch_and_validate(write_fetch(CORRUPT_STL), dest))
    assert "corrupta" in excinfo.value.user_message.lower()
    assert not dest.exists()  # eliminado / nunca creado
    assert not partial_path(dest).exists()


def test_corrupt_download_can_be_retried(tmp_path):
    """RF-20: reintento posible tras descarga corrupta."""
    dest = tmp_path / "bad.stl"
    with pytest.raises(DownloadError):
        asyncio.run(fetch_and_validate(write_fetch(CORRUPT_STL), dest))
    result = asyncio.run(fetch_and_validate(write_fetch(VALID_STL), dest))
    assert result == dest


# ---------- RF-19: .zip → extraer y validar CADA malla ----------


def make_zip_fetch(files: dict[str, bytes]):
    """Fetch que genera un .zip en memoria con los archivos dados."""

    async def fetch(partial: Path) -> None:
        with zipfile.ZipFile(partial, "w") as zf:
            for name, data in files.items():
                zf.writestr(name, data)

    return fetch


def test_zip_with_valid_meshes_passes(tmp_path):
    """RF-19: .zip válido (todas las mallas OK) → descarga completa."""
    dest = tmp_path / "pack.zip"
    fetch = make_zip_fetch({"models/a.stl": VALID_STL, "models/b.stl": VALID_STL})
    result = asyncio.run(fetch_and_validate(fetch, dest))
    assert result == dest
    assert not partial_path(dest).exists()


def test_zip_with_one_corrupt_mesh_fails_and_is_deleted(tmp_path):
    """RF-20: SI alguna malla del .zip es inválida, ENTONCES falla y se borra."""
    dest = tmp_path / "pack.zip"
    fetch = make_zip_fetch({"good.stl": VALID_STL, "broken.stl": CORRUPT_STL})
    with pytest.raises(DownloadError):
        asyncio.run(fetch_and_validate(fetch, dest))
    assert not dest.exists()
    assert not partial_path(dest).exists()


def test_corrupt_zip_file_fails(tmp_path):
    """ZIP dañado (no es un zip) → DownloadError controlado."""
    dest = tmp_path / "pack.zip"
    with pytest.raises(DownloadError):
        asyncio.run(fetch_and_validate(write_fetch(b"PK\x03\x04 not really"), dest))
    assert not dest.exists()


def test_zip_without_any_mesh_fails(tmp_path):
    """Un .zip sin ninguna malla no sirve como modelo → DownloadError."""
    dest = tmp_path / "pack.zip"
    fetch = make_zip_fetch({"README.txt": b"hola"})
    with pytest.raises(DownloadError):
        asyncio.run(fetch_and_validate(fetch, dest))
    assert not dest.exists()


# ---------- Integración con la cola (reintento en la tarea) ----------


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


def test_queue_marks_failed_then_retry_succeeds(tmp_path):
    """RF-18/RF-20: la cola la marca fallida y el reintento termina en done."""
    dest = tmp_path / "tri.stl"
    queue = DownloadQueue()

    async def failing_worker(task, report) -> None:
        await fetch_and_validate(interrupting_fetch(), dest)

    task = make_task("t1")
    asyncio.run(queue.submit(task, failing_worker))
    assert task.status == "failed"
    assert task.error
    assert not dest.exists()

    async def working_worker(task, report) -> None:
        report(0.5)
        await fetch_and_validate(write_fetch(VALID_STL), dest)

    retry = asyncio.run(queue.submit(make_task("t1"), working_worker))
    assert retry.status == "done"
    assert dest.exists()
