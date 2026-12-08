# tests/test_download_resolving.py — T25 (C3): helper de resolución de enlaces.
# RF-35: la descarga resuelve primero el enlace real del fichero; si la URL ya
#        apunta a un fichero permitido, se baja tal cual (sin resolver).
# RF-36: enlace no resoluble o con extensión no permitida (.stl/.3mf/.zip) →
#        `DownloadError` con mensaje honesto en español, nunca un HTML como malla.
# RequestSpec (C3): campos aditivos `headers` y `follow`, compatibles con todos
#        los constructores existentes; `_send` los respeta (merge + redirects).
import asyncio
from pathlib import Path

import httpx
import pytest

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.errors import DownloadError
from stlhub.core.models import Credentials, Model3D, PlatformCapability

VALID_STL = b"solid tri\nendsolid tri\n"
PAGE_HTML = b"<html>pagina del modelo</html>"
PAGE_URL = "https://www.probe.test/model/42-widget"
FILE_URL = "https://cdn.example/files/widget.stl"


def make_model(url: str = PAGE_URL) -> Model3D:
    return Model3D(
        id="probe:42",
        title="Widget",
        author="tester",
        platform="Probe",
        download_url=url,
        formats=["stl"],
    )


class ResolvingProbeAdapter(HttpGuestAdapter):
    """Doble para ejercitar `download_resolving` con un resolver controlable."""

    platform_slug = "probe"
    platform_name = "Probe"
    base_url = "https://www.probe.test"
    search_path = "/search"

    def __init__(
        self,
        link: str | None,
        transport: httpx.AsyncBaseTransport,
        credentials: Credentials | None = None,
    ) -> None:
        super().__init__(credentials=credentials, transport=transport)
        self.link = link
        self.resolver_calls: list[str] = []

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

    async def resolver(self, model: Model3D) -> str:
        """Doble de resolver: registra la llamada y devuelve `self.link`."""
        self.resolver_calls.append(model.download_url)
        if self.link is None:
            raise DownloadError(
                f"«{self.platform_name}» no expone archivos para este modelo."
            )
        return self.link


def file_transport() -> httpx.MockTransport:
    """El CDN sirve el STL; cualquier otra URL devuelve la página (HTML)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "cdn.example":
            return httpx.Response(
                200,
                content=VALID_STL,
                headers={"content-length": str(len(VALID_STL))},
            )
        return httpx.Response(
            200,
            content=PAGE_HTML,
            headers={"content-length": str(len(PAGE_HTML))},
        )

    return httpx.MockTransport(handler)


# ---------- RequestSpec: campos aditivos compatibles (C3) ----------


def test_request_spec_new_fields_are_optional_and_backwards_compatible():
    """Constructores de 2 y 4 argumentos siguen funcionando ( NamedTuple aditivo )."""
    two = RequestSpec("GET", "https://x.test/api")
    assert two.params is None and two.json_body is None
    assert two.headers is None
    assert two.follow is True

    four = RequestSpec("POST", "https://x.test/api", {"q": "x"}, {"a": 1})
    assert four.params == {"q": "x"} and four.json_body == {"a": 1}
    assert four.headers is None and four.follow is True

    custom = RequestSpec(
        "GET", "https://x.test/api", headers={"X-BBL-Client-Type": "web"}, follow=False
    )
    assert custom.headers == {"X-BBL-Client-Type": "web"}
    assert custom.follow is False


def test_send_merges_spec_headers_with_auth_headers():
    """RF-37 (base): las cabeceras del spec conviven con las de credenciales."""
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(dict(request.headers))
        return httpx.Response(200, json={"items": []})

    adapter = ResolvingProbeAdapter(
        link=None,
        transport=httpx.MockTransport(handler),
        credentials=Credentials(platform="Probe", token="tok-123"),
    )
    spec = RequestSpec(
        "GET",
        "https://www.probe.test/search",
        params={"q": "x"},
        headers={"X-BBL-Client-Type": "web"},
    )
    asyncio.run(adapter._send(spec))
    assert captured.get("authorization") == "Bearer tok-123"
    assert captured.get("x-bbl-client-type") == "web"


def test_send_honors_follow_false_and_defaults_to_following():
    """`follow=False` deja la 302 en pie (para seguir el `Location` a mano)."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(
                302, headers={"location": "https://www.probe.test/final"}
            )
        return httpx.Response(200, json={"ok": True})

    adapter = ResolvingProbeAdapter(link=None, transport=httpx.MockTransport(handler))

    followed = asyncio.run(adapter._send(RequestSpec("GET", "https://www.probe.test/start")))
    assert followed.status_code == 200  # por omisión se sigue la redirección

    direct = asyncio.run(
        adapter._send(RequestSpec("GET", "https://www.probe.test/start", follow=False))
    )
    assert direct.status_code == 302
    assert direct.headers["location"] == "https://www.probe.test/final"


# ---------- RF-35: guardia de URL directa vs. resolución ----------


def test_direct_file_url_skips_the_resolver(tmp_path: Path):
    """URL ya permitida (.stl) → se baja tal cual y NO se invoca al resolver."""
    adapter = ResolvingProbeAdapter(link=None, transport=file_transport())
    dest = tmp_path / "widget.stl"

    result = asyncio.run(
        adapter.download_resolving(make_model(url=FILE_URL), dest, adapter.resolver)
    )

    assert result == dest
    assert dest.read_bytes() == VALID_STL
    assert adapter.resolver_calls == []  # guardia: cero peticiones de resolución


def test_page_url_is_resolved_before_downloading(tmp_path: Path):
    """RF-35: URL de página → resolver → descargar el enlace REAL (no la página)."""
    adapter = ResolvingProbeAdapter(link=FILE_URL, transport=file_transport())
    dest = tmp_path / "widget.stl"

    result = asyncio.run(
        adapter.download_resolving(make_model(), dest, adapter.resolver)
    )

    assert adapter.resolver_calls == [PAGE_URL]  # el resolver vio la URL original
    assert result == dest
    assert dest.read_bytes() == VALID_STL  # jamás el HTML de la página


def test_resolution_forwards_progress_to_on_progress(tmp_path: Path):
    """RF-15: el progreso de la descarga resuelta llega al llamante."""
    adapter = ResolvingProbeAdapter(link=FILE_URL, transport=file_transport())
    fractions: list[float] = []
    dest = tmp_path / "widget.stl"

    asyncio.run(
        adapter.download_resolving(
            make_model(), dest, adapter.resolver, on_progress=fractions.append
        )
    )

    assert fractions, "el progreso debe informarse durante la descarga"
    assert fractions[-1] == 1.0
    assert all(0.0 <= f <= 1.0 for f in fractions)


# ---------- RF-36: guardias honestas en español ----------


def test_disallowed_extension_fails_honestly_in_spanish(tmp_path: Path):
    """RF-36: el enlace resuelto con extensión no permitida → DownloadError ES."""
    adapter = ResolvingProbeAdapter(
        link="https://cdn.example/files/widget.obj", transport=file_transport()
    )
    dest = tmp_path / "widget.stl"

    with pytest.raises(DownloadError) as excinfo:
        asyncio.run(adapter.download_resolving(make_model(), dest, adapter.resolver))

    message = excinfo.value.user_message
    assert "formato no soportado" in message.lower()
    assert ".obj" in message  # dice qué llegó de verdad
    assert not dest.exists()  # no se escribe nada


def test_empty_link_fails_honestly_in_spanish(tmp_path: Path):
    """RF-36: resolver sin enlace → DownloadError ES, sin archivo parcial."""
    adapter = ResolvingProbeAdapter(link="", transport=file_transport())
    dest = tmp_path / "widget.stl"

    with pytest.raises(DownloadError) as excinfo:
        asyncio.run(adapter.download_resolving(make_model(), dest, adapter.resolver))

    assert excinfo.value.user_message
    assert not dest.exists()


def test_resolver_error_propagates_without_writing_anything(tmp_path: Path):
    """El error propio del resolver (p. ej. Printables) se propaga sin restos."""
    adapter = ResolvingProbeAdapter(link=None, transport=file_transport())
    dest = tmp_path / "widget.stl"

    with pytest.raises(DownloadError) as excinfo:
        asyncio.run(adapter.download_resolving(make_model(), dest, adapter.resolver))

    assert "no expone archivos" in excinfo.value.user_message
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []
