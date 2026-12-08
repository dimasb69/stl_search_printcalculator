# tests/test_download_worker.py — T23 (M10): worker real de descarga.
# RF-15: progreso de streaming desde el adaptador hasta la cola (barras).
# RF-16: la raíz es configurable y la ruta lleva {Plataforma}/{Modelo}.
# RF-17: extensión desde la URL o desde `formats`; formato no soportado → fallo.
# RF-18/RF-20: contenido corrupto → tarea fallida, sin `.partial` ni restos.
# RF-24 (honestidad): Printables resuelve el fichero real; si la plataforma no
#        lo entrega, el error es claro y en español (nunca un HTML validado).
import asyncio
import json
from pathlib import Path

import httpx
import pytest

from stlhub.core.adapters.base import BaseRepositoryAdapter, HttpGuestAdapter
from stlhub.core.adapters.mymimifactory import MyMiniFactoryAdapter
from stlhub.core.adapters.printables import PrintablesAdapter
from stlhub.core.config import AppConfig
from stlhub.core.download import DownloadQueue, build_download_worker, download_filename
from stlhub.core.errors import DownloadError, PlatformError
from stlhub.core.models import DownloadTask, Model3D, Page, PlatformCapability
from test_guest_adapters import (  # cadena medida en vivo (T24)
    MMF_STL_LOCATION,
    MYMINIFACTORY_PAYLOAD,
    mmf_chain_transport,
)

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

CORRUPT = b"this is definitely not a mesh \x00\xff garbage"
PAGE_URL = "https://www.printables.com/model/3161-3d-benchy"


def make_task(
    url: str = PAGE_URL,
    formats: tuple[str, ...] = ("stl",),
    title: str = "Soporte celular",
) -> DownloadTask:
    model = Model3D(
        id="printables:3161",
        title=title,
        author="tester",
        platform="Printables",
        download_url=url,
        formats=list(formats),
    )
    return DownloadTask(id="task-1", model=model, status="queued", progress=0.0)


class FakeAdapter(BaseRepositoryAdapter):
    """Doble de adaptador: escribe `content` y reporta el progreso indicado."""

    platform_name = "Printables"

    def __init__(
        self,
        content: bytes = VALID_STL,
        progress: tuple[float, ...] = (),
        error: Exception | None = None,
    ) -> None:
        self.content = content
        self.progress = progress
        self.error = error

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    async def search(self, query: str, page: int) -> Page:
        raise NotImplementedError

    async def download(
        self,
        model: Model3D,
        dest: Path,
        *,
        on_progress=None,
    ) -> Path:
        if self.error is not None:
            raise self.error
        for fraction in self.progress:
            if on_progress is not None:
                on_progress(fraction)
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.content)
        return dest


def config_under(tmp_path: Path) -> AppConfig:
    return AppConfig(downloads_root=tmp_path / "Descargas")


def submit(
    task: DownloadTask, adapter: FakeAdapter, tmp_path: Path, on_progress=None
) -> DownloadTask:
    queue = DownloadQueue(on_progress=on_progress)
    asyncio.run(
        queue.submit(task, build_download_worker(adapter, config_under(tmp_path)))
    )
    return task


# ---------- RF-17: nombre de archivo (URL → formats) ----------


def test_download_filename_prefers_the_url_extension():
    task = make_task(url="https://cdn.example/files/benchy.stl")
    assert download_filename(task.model) == "benchy.stl"


def test_download_filename_falls_back_to_declared_formats():
    """URL de página (sin extensión) → usa el formato declarado (RF-17)."""
    task = make_task(url=PAGE_URL, formats=("3mf",))
    assert download_filename(task.model) == "Soporte celular.3mf"


def test_download_filename_rejects_unsupported_extension():
    task = make_task(url="https://cdn.example/files/model.obj")
    with pytest.raises(DownloadError, match="Formato no soportado"):
        download_filename(task.model)


# ---------- RF-16/RF-15: el worker guarda donde toca y reporta ----------


def test_worker_saves_under_the_configured_root(tmp_path):
    """RF-16: `/Raíz/{Plataforma}/{Modelo}/…stl` con la raíz configurable."""
    task = submit(make_task(), FakeAdapter(), tmp_path)
    assert task.status == "done"
    assert task.path is not None
    path = Path(task.path)
    assert path.parent == tmp_path / "Descargas" / "Printables" / "Soporte celular"
    assert path.suffix == ".stl"
    assert path.read_bytes() == VALID_STL
    assert not path.with_name(path.name + ".partial").exists()


def test_worker_streams_progress_to_the_queue(tmp_path):
    """RF-15: el progreso del adaptador llega a la cola (barra) y termina en 1."""
    seen: list[float] = []
    task = submit(
        make_task(),
        FakeAdapter(progress=(0.25, 0.75)),
        tmp_path,
        on_progress=lambda t: seen.append(t.progress),
    )
    assert task.status == "done"
    assert 0.25 in seen
    assert 0.75 in seen
    assert seen[-1] == 1.0


# ---------- RF-18/RF-20: contenido corrupto → fallida sin restos ----------


def test_worker_corrupt_content_fails_and_leaves_nothing_behind(tmp_path):
    task = submit(make_task(), FakeAdapter(content=CORRUPT), tmp_path)
    assert task.status == "failed"
    assert task.error is not None
    assert "corrupta" in task.error.lower()
    assert task.path is None
    leftovers = [p for p in (tmp_path / "Descargas").rglob("*") if p.is_file()]
    assert leftovers == []  # ni `.partial` ni archivo final


def test_worker_unsupported_format_fails_honestly(tmp_path):
    """RF-17: formato no descargable → fallida con mensaje en español."""
    task = submit(
        make_task(url="https://www.myminifactory.com/object/3d-print-widget-42", formats=("obj",)),
        FakeAdapter(),
        tmp_path,
    )
    assert task.status == "failed"
    assert task.error is not None
    assert "Formato no soportado" in task.error


# ---------- RF-15: progreso de streaming en el adaptador base ----------


class ProbeAdapter(HttpGuestAdapter):
    """Adaptador HTTP mínimo para ejercitar el streaming de `HttpGuestAdapter`."""

    platform_slug = "probe"
    platform_name = "Probe"
    base_url = "https://probe.test"
    search_path = "/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    def extract_items(self, data: dict) -> list[dict]:
        return []

    def parse_item(self, raw: dict) -> Model3D:
        raise NotImplementedError


def test_adapter_download_reports_streaming_progress(tmp_path):
    """RF-15: `download(..., on_progress=…)` informa fracciones 0..1."""
    body = VALID_STL

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=body, headers={"content-length": str(len(body))}
        )

    adapter = ProbeAdapter(transport=httpx.MockTransport(handler))
    model = make_task(url="https://probe.test/files/benchy.stl").model
    fractions: list[float] = []
    dest = tmp_path / "benchy.stl"
    result = asyncio.run(adapter.download(model, dest, on_progress=fractions.append))
    assert result == dest
    assert dest.read_bytes() == body
    assert fractions, "el adaptador debe informar progreso"
    assert fractions[-1] == 1.0
    assert all(0.0 <= f <= 1.0 for f in fractions)


# ---------- Printables: resolución del fichero real (M10, sondeo en vivo) ----------


def printables_transport(
    stls: list[dict],
    link: str | None,
    seen: dict,
):
    """MockTransport: consulta `stls` → mutación `getDownloadLink` → fichero."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "files.printables.com":
            return httpx.Response(
                200, content=VALID_STL, headers={"content-length": str(len(VALID_STL))}
            )
        body = json.loads(request.content)
        query = body.get("query", "")
        if "stls" in query:
            return httpx.Response(200, json={"data": {"model": {"stls": stls}}})
        if "getDownloadLink" in query:
            seen["variables"] = body.get("variables") or {}
            files = (
                [{"id": stls[0]["id"], "link": link, "ttl": 86400, "fileType": "stl"}]
                if link
                else []
            )
            return httpx.Response(
                200,
                json={
                    "data": {
                        "getDownloadLink": {
                            "ok": bool(link),
                            "errors": None,
                            "output": {"ttl": 86400, "files": files},
                        }
                    }
                },
            )
        return httpx.Response(404, json={})

    return handler


def test_printables_download_resolves_real_link_and_writes_file(tmp_path):
    """Flujo verificado en vivo: stls → getDownloadLink → GET del fichero."""
    seen: dict = {}
    adapter = PrintablesAdapter(
        transport=httpx.MockTransport(
            printables_transport(
                stls=[{"id": "49068", "name": "3dbenchy.stl"}],
                link="https://files.printables.com/media/prints/3161/x/3dbenchy.stl",
                seen=seen,
            )
        )
    )
    fractions: list[float] = []
    dest = tmp_path / "3dbenchy.stl"
    result = asyncio.run(
        adapter.download(make_task().model, dest, on_progress=fractions.append)
    )
    assert result == dest
    assert dest.read_bytes() == VALID_STL
    assert fractions and fractions[-1] == 1.0
    # la mutación se emitió con los argumentos medidos en vivo
    assert seen["variables"]["printId"] == "3161"
    assert seen["variables"]["source"] == "model_detail"
    assert seen["variables"]["files"] == [{"ids": ["49068"], "fileType": "stl"}]


def test_printables_download_fails_honestly_when_model_has_no_files(tmp_path):
    seen: dict = {}
    adapter = PrintablesAdapter(
        transport=httpx.MockTransport(printables_transport(stls=[], link=None, seen=seen))
    )
    dest = tmp_path / "x.stl"
    with pytest.raises(DownloadError) as excinfo:
        asyncio.run(adapter.download(make_task().model, dest))
    assert "archivos" in excinfo.value.user_message.lower()
    assert not dest.exists()


def test_printables_download_fails_honestly_when_link_is_denied(tmp_path):
    seen: dict = {}
    adapter = PrintablesAdapter(
        transport=httpx.MockTransport(
            printables_transport(
                stls=[{"id": "49068", "name": "3dbenchy.stl"}], link=None, seen=seen
            )
        )
    )
    dest = tmp_path / "3dbenchy.stl"
    with pytest.raises(PlatformError) as excinfo:
        asyncio.run(adapter.download(make_task().model, dest))
    assert excinfo.value.user_message
    assert not dest.exists()


# ---------- T36 (C3): demo end-to-end MMF → worker → malla válida (RF-35) ----------


def test_mmf_end_to_end_worker_delivers_validated_mesh(tmp_path):
    """RF-35/T36: cadena completa de la demo — búsqueda real de MMF, `302` → CDN
    y publicación SOLO si `trimesh` valida la malla (RF-19).

    El transporte reproduce la cadena medida en vivo de T24/T27:
    `/api/search` → `/download/{obj_id}` → `302 Location` → CDN `206`.
    """
    seen: list[httpx.Request] = []
    adapter = MyMiniFactoryAdapter(
        transport=mmf_chain_transport(MMF_STL_LOCATION, seen, cdn_body=VALID_STL)
    )
    page = asyncio.run(adapter.search("vase", 1))
    model = page.items[0]
    task = DownloadTask(id="demo-1", model=model, status="queued", progress=0.0)
    config = AppConfig(downloads_root=tmp_path / "Descargas")

    queue = DownloadQueue()
    asyncio.run(queue.submit(task, build_download_worker(adapter, config)))

    assert task.status == "done"  # malla validada y publicada (RF-19/RF-20)
    assert MYMINIFACTORY_PAYLOAD["objectResults"][0]["name"] == "Spiral Vase"
    path = Path(task.path)
    assert path.is_relative_to(tmp_path / "Descargas" / "MyMiniFactory")
    assert path.read_bytes() == VALID_STL  # bytes del CDN, no JSON/HTML
    assert not path.with_name(path.name + ".partial").exists()  # sin restos
    paths = [r.url.path for r in seen]
    assert "/download/417712" in paths  # resolución por obj_id (T26)
