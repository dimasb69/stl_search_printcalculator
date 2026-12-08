# tests/test_auth_adapters.py — T7 (M2): adaptadores auth/mejor-esfuerzo
# Cults3D, Creality Cloud y Thingiverse (requieren auth → RF-5 auto-omisión;
# Thingiverse exige token desde T30/RF-37) y
# MakerWorld, Thangs, MakerOnline (invitado/mejor-esfuerzo → RF-4).
# Sin red real: httpx.MockTransport. Revalidación: MakerWorld se parsea desde
# el HTML server-side (__NEXT_DATA__) medido en vivo.
import asyncio
import json

import httpx
import pytest

from stlhub.core.adapters.crealitycloud import CrealityCloudAdapter
from stlhub.core.adapters.cults3d import Cults3DAdapter
from stlhub.core.adapters.makeronline import MakerOnlineAdapter
from stlhub.core.adapters.makerworld import MakerWorldAdapter
from stlhub.core.adapters.thangs import ThangsAdapter
from stlhub.core.adapters.thingiverse import ThingiverseAdapter
from stlhub.core.errors import AuthRequiredError, DownloadError, NetworkError, PlatformError
from stlhub.core.models import Credentials
from stlhub.core.search import parallel_search

# T30 (RF-5/RF-37): Thingiverse exige token → sale de GUEST y entra aquí
AUTH_ADAPTERS = [Cults3DAdapter, CrealityCloudAdapter, ThingiverseAdapter]
GUEST_ADAPTERS = [MakerWorldAdapter, ThangsAdapter, MakerOnlineAdapter]  # RF-4
ALL_ADAPTERS = AUTH_ADAPTERS + GUEST_ADAPTERS

CULTS_PAYLOAD = {
    "objects": [
        {
            "id": 777,
            "title": "Dragon Figurine",
            "author": {"username": "sculptor"},
            "image_url": "https://cdn.example/dragon.png",
            "download_url": "https://cdn.example/dragon.stl",
            "license": "CC-BY",
            "formats": ["stl"],
            "created_at": "2024-03-01T09:00:00Z",
            "download_count": 42,
        }
    ]
}

CREALITY_PAYLOAD = {
    "data": [
        {
            "id": 555,
            "name": "Planter Box",
            "creator": "maker_joe",
            "cover": "https://cdn.example/planter.png",
            "fileUrl": "https://cdn.example/planter.3mf",
            "licenseName": "CC-BY-SA",
            "exts": ["3mf"],
            "updatedAt": "2024-06-15T12:00:00Z",
            "downloadCount": 10,
        }
    ]
}

# Forma real medida: la página de búsqueda de MakerWorld embebe los resultados
# de búsqueda en <script id="__NEXT_DATA__"> → props.pageProps.designs + total.
MAKERWORLD_DESIGNS = {
    "designs": [
        {
            "id": 888,
            "title": "Phone Stand",
            "slug": "phone-stand",
            "designCreator": {"name": "desk_guy"},
            "cover": "https://cdn.example/stand.png",
            "license": "CC-BY",
            "createTime": "2024-02-02T02:02:02Z",
            "downloadCount": 300,
        },
        {
            "id": 889,
            "title": "Foldable Box",
            "slug": "foldable-box",
            "designCreator": {"name": "fold_guy"},
            "cover": "https://cdn.example/box.png",
            "license": "CC0",
            "createTime": "2024-03-03T03:03:03Z",
            "downloadCount": 50,
        },
    ],
    "total": 12345,
}
MAKERWORLD_HTML = (
    '<html><head><script id="__NEXT_DATA__" type="application/json">'
    + json.dumps({"props": {"pageProps": MAKERWORLD_DESIGNS}})
    + "</script></head><body></body></html>"
)

THANGS_PAYLOAD = {
    "hits": [
        {
            "id": "abc-123",
            "name": "Gear",
            "owner": "gearhead",
            "thumbnailUrl": "https://cdn.example/gear.png",
            "downloadUrl": "https://cdn.example/gear.stl",
            "license": "CC0",
            "fileTypes": ["stl"],
            "createdAt": "2024-04-04T04:04:04Z",
            "downloads": 12,
        }
    ]
}

MAKERONLINE_PAYLOAD = {
    "results": [
        {
            "id": 9,
            "title": "Cable Clip",
            "author": "tidy",
            "thumbnail": "https://cdn.example/clip.png",
            "url": "https://cdn.example/clip.stl",
            "license": "MIT",
            "formats": ["stl"],
            "date": "2024-05-05T05:05:05Z",
            "downloads": 3,
        }
    ]
}

# Forma real medida: /things/search devuelve `hits` (API de Thingiverse).
THINGIVERSE_PAYLOAD = {
    "hits": [
        {
            "id": 42,
            "name": "Wall Hook",
            "creator": {"name": "ana"},
            "thumbnail": "https://cdn.example/hook.png",
            "downloadUrl": "https://cdn.example/hook.stl",
            "license": "CC-BY-SA",
            "formats": ["stl"],
            "createdAt": "2024-01-02T08:00:00Z",
            "downloads": 99,
        }
    ]
}

PAYLOAD_BY_ADAPTER = {
    Cults3DAdapter: CULTS_PAYLOAD,
    CrealityCloudAdapter: CREALITY_PAYLOAD,
    MakerWorldAdapter: MAKERWORLD_HTML,  # HTML server-side, no JSON
    ThangsAdapter: THANGS_PAYLOAD,
    MakerOnlineAdapter: MAKERONLINE_PAYLOAD,
    ThingiverseAdapter: THINGIVERSE_PAYLOAD,  # T30: ahora en AUTH_ADAPTERS
}


def make_adapter(cls, payload=None, status=200, requests=None, credentials=None):
    """Adaptador con transporte HTTP simulado (fakes, sin red).

    `payload` str → respuesta text/html (MakerWorld); dict → application/json.
    """
    if payload is None:
        payload = PAYLOAD_BY_ADAPTER[cls]

    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, str):
            return httpx.Response(status, text=payload)
        return httpx.Response(status, json=payload)

    return cls(credentials=credentials, transport=httpx.MockTransport(handler))


def run(coro):
    return asyncio.run(coro)


# ---------- RF-5: Cults3D, Creality Cloud y Thingiverse requieren auth ----------


@pytest.mark.parametrize("cls", AUTH_ADAPTERS, ids=lambda c: c.__name__)
def test_auth_required_capability(cls):
    """RF-5: capability con requires_auth y sin modo invitado."""
    cap = cls().capability
    assert cap.requires_auth is True
    assert cap.allows_guest is False
    assert cap.platform in {"Cults3D", "Creality Cloud", "Thingiverse"}


@pytest.mark.parametrize("cls", AUTH_ADAPTERS, ids=lambda c: c.__name__)
def test_skip_mode_without_credentials(cls):
    """RF-5: sin credenciales → auto-omisión (skip), sin excepción."""
    adapter = cls()
    assert adapter.select_mode(None) == "skip"
    assert adapter.select_mode(Credentials(platform=cap_platform(adapter))) == "skip"


def cap_platform(adapter) -> str:
    return adapter.capability.platform


@pytest.mark.parametrize("cls", AUTH_ADAPTERS, ids=lambda c: c.__name__)
def test_skip_notification_in_status_bar(cls):
    """RF-5: la omisión se notifica en la barra de estado, en español."""
    adapter = cls()
    notice = adapter.skip_message()
    assert notice is not None
    assert adapter.capability.platform in notice
    assert "omite" in notice  # mensaje claro en español (constitución nº 6)


@pytest.mark.parametrize("cls", AUTH_ADAPTERS, ids=lambda c: c.__name__)
def test_authenticated_mode_with_credentials(cls):
    """RF-3: con credenciales → modo autenticado (puede operar)."""
    platform = cls().capability.platform
    adapter = cls(credentials=Credentials(platform=platform, api_key="k"))
    assert adapter.select_mode(adapter.credentials) == "authenticated"
    assert adapter.skip_message() is None  # no se omite → sin aviso


def test_thingiverse_auto_omission_sends_no_http_request():
    """RF-5/RF-37 (T30): Thingiverse sin credenciales → auto-omisión, CERO peticiones.

    Antes (modo invitado) se gastaba un 401 en cada búsqueda; ahora la
    plataforma se auto-omite notificando su motivo en español, sin petición
    alguna y sin contarlo como fallo (RF-5). Con `Credentials.token` presente
    (token de desarrollador) sí opera en modo autenticado (RF-37).
    """
    requests: list[httpx.Request] = []
    adapter = make_adapter(ThingiverseAdapter, {"hits": []}, requests=requests)
    outcome = asyncio.run(parallel_search([adapter], "hook", 1))

    assert requests == []  # ninguna petición HTTP (sin 401 desperdiciado)
    (notice,) = outcome.skipped
    assert notice.platform == "Thingiverse"
    assert "iniciar sesión" in notice.message  # el motivo real, en español
    assert outcome.failures == []  # la auto-omisión no es un fallo

    # RF-37: el campo `token` de Credentials sí lo pone en modo autenticado
    with_token = ThingiverseAdapter(
        credentials=Credentials(platform="Thingiverse", token="dev-token")
    )
    assert with_token.select_mode(with_token.credentials) == "authenticated"
    assert with_token.skip_message() is None  # no se omite → sin aviso


# ---------- T31 (C3): token de desarrollador en cabecera (RF-37) ----------


def test_thingiverse_search_sends_bearer_token_header():
    """RF-37 (T31): con `Credentials.token`, la búsqueda lleva `Bearer` exacto.

    Sin campos nuevos en contratos: el secreto guardado en el campo `token`
    sale como cabecera `Authorization: Bearer <token>` (y nada más).
    """
    requests: list[httpx.Request] = []
    adapter = make_adapter(
        ThingiverseAdapter,
        THINGIVERSE_PAYLOAD,
        requests=requests,
        credentials=Credentials(platform="Thingiverse", token="dev-token-123"),
    )
    run(adapter.search("hook", 1))

    assert requests, "no se emitió petición"
    headers = requests[0].headers
    assert headers.get("authorization") == "Bearer dev-token-123"  # exacta (RF-37)
    assert "x-api-key" not in headers  # solo el token, sin mezclar credenciales


def test_thingiverse_download_sends_bearer_token_header(tmp_path):
    """RF-37 (T31): la petición de descarga también lleva `Bearer` exacto."""
    requests: list[httpx.Request] = []
    file_bytes = b"solid hook\nendsolid hook\n"

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith(".stl"):
            return httpx.Response(
                200,
                content=file_bytes,
                headers={"content-length": str(len(file_bytes))},
            )
        return httpx.Response(200, json=THINGIVERSE_PAYLOAD)

    adapter = ThingiverseAdapter(
        credentials=Credentials(platform="Thingiverse", token="dev-token-123"),
        transport=httpx.MockTransport(handler),
    )
    m = run(adapter.search("hook", 1)).items[0]
    dest = tmp_path / "hook.stl"
    run(adapter.download(m, dest))

    assert dest.read_bytes() == file_bytes
    downloads = [r for r in requests if r.url.path.endswith(".stl")]
    assert downloads, "no se emitió la petición de descarga"
    assert downloads[0].headers.get("authorization") == "Bearer dev-token-123"


# ---------- RF-4: MakerWorld, Thangs, MakerOnline operan como invitado ----------


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_guest_capability(cls):
    """RF-4: capability permite invitado (mejor esfuerzo)."""
    cap = cls().capability
    assert cap.allows_guest is True
    assert cap.requires_auth is False
    assert cap.platform in {"MakerWorld", "Thangs", "MakerOnline"}


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_guest_mode_without_credentials(cls):
    """RF-4: sin credenciales → modo invitado; sin aviso de omisión."""
    adapter = cls()
    assert adapter.select_mode(None) == "guest"
    assert adapter.skip_message() is None


# ---------- Búsqueda autenticada con respuesta simulada (Cults3D/Creality) ----------


def test_cults3d_authenticated_search_normalizes():
    adapter = make_adapter(
        Cults3DAdapter, credentials=Credentials(platform="Cults3D", api_key="k")
    )
    (m,) = run(adapter.search("dragon", 1)).items
    assert m.id == "cults3d:777"
    assert m.platform == "Cults3D"
    assert m.author == "sculptor"
    assert m.download_url == "https://cdn.example/dragon.stl"
    assert m.formats == ["stl"]
    assert m.download_count == 42


def test_creality_authenticated_search_normalizes():
    adapter = make_adapter(
        CrealityCloudAdapter, credentials=Credentials(platform="Creality Cloud", api_key="k")
    )
    (m,) = run(adapter.search("planter", 1)).items
    assert m.id == "crealitycloud:555"
    assert m.platform == "Creality Cloud"
    assert m.author == "maker_joe"
    assert m.formats == ["3mf"]
    assert m.license == "CC-BY-SA"


@pytest.mark.parametrize("cls", AUTH_ADAPTERS, ids=lambda c: c.__name__)
def test_auth_header_sent_when_authenticated(cls):
    """RF-3: la petición autenticada lleva la API key."""
    requests: list[httpx.Request] = []
    platform = cls().capability.platform
    adapter = make_adapter(
        cls, requests=requests, credentials=Credentials(platform=platform, api_key="sekret")
    )
    run(adapter.search("q", 1))
    assert requests
    assert requests[0].headers.get("x-api-key") == "sekret"


# ---------- Búsqueda invitado con respuesta simulada (mejor esfuerzo) ----------


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_guest_search_normalizes_and_sends_no_credentials(cls):
    """RF-4: invitado normaliza a Model3D y NO envía credenciales."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(cls, requests=requests)
    page = run(adapter.search("q", 1))
    assert page.items, "sin resultados normalizados"
    m = page.items[0]
    assert m.platform == cls().capability.platform
    assert m.id.startswith(m.platform.lower().replace(" ", "") + ":")
    assert m.download_url.startswith("https://")
    assert requests
    assert "authorization" not in requests[0].headers
    assert "x-api-key" not in requests[0].headers


# ---------- Revalidación: scraping del HTML server-side de MakerWorld ----------


def test_makerworld_search_scrapes_next_data_and_total():
    """MakerWorld: resultados en __NEXT_DATA__ → items + total (scraping aprobado)."""
    adapter = make_adapter(MakerWorldAdapter, MAKERWORLD_HTML)
    page = run(adapter.search("foldable", 1))
    assert len(page.items) == 2
    first, second = page.items
    assert first.id == "makerworld:888"
    assert first.title == "Phone Stand"
    assert first.author == "desk_guy"
    assert first.thumbnail == "https://cdn.example/stand.png"
    # T28 (plan §4): la URL de descarga es el ENDPOINT medido, no la página
    assert first.download_url == "https://makerworld.com/api/v1/design-service/design/888/model"
    assert first.license == "CC-BY"
    assert first.download_count == 300
    assert second.id == "makerworld:889"
    assert page.total == 12345
    assert page.has_next is True  # 2 items < total


def test_makerworld_search_sends_keyword_and_offset():
    """MakerWorld: parámetros reales keyword + offset ((página-1)*20)."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(MakerWorldAdapter, MAKERWORLD_HTML, requests=requests)
    run(adapter.search("foldable", 3))
    req = requests[0]
    assert req.method == "GET"
    assert req.url.path == "/en/search/models"
    assert req.url.params.get("keyword") == "foldable"
    assert req.url.params.get("offset") == "40"  # página 3 → (3-1)*20


def test_makerworld_html_without_next_data_raises_platform_error():
    """HTML sin __NEXT_DATA__ (bloqueo/cambio) → error claro, no resultados vacíos."""
    adapter = make_adapter(MakerWorldAdapter, "<html><body>sin datos</body></html>")
    with pytest.raises(PlatformError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


# ---------- T28 (C3): descarga real de MakerWorld (RF-35, RF-36) ----------

MAKERWORLD_FILE_BYTES = b"solid phone-stand\nendsolid phone-stand\n"
MAKERWORLD_FILE_URL = "https://cdn.example/files/phone-stand.stl"
MAKERWORLD_ENDPOINT = "https://makerworld.com/api/v1/design-service/design/888/model"
# Headers medidos en vivo contra el endpoint de descarga (plan §2, sonda T24)
MAKERWORLD_DOWNLOAD_HEADERS = {
    "x-bbl-client-type": "web",
    "x-bbl-client-version": "00.00.00.01",
    "x-bbl-app-source": "makerworld",
    "x-bbl-client-name": "MakerWorld",
}


def makerworld_download_transport(
    endpoint_body,
    seen: list[httpx.Request],
    *,
    endpoint_status: int = 200,
    file_status: int = 200,
    file_body: bytes = MAKERWORLD_FILE_BYTES,
) -> httpx.MockTransport:
    """Cadena de descarga MW: búsqueda HTML → endpoint JSON → CDN con el fichero.

    `endpoint_body` puede ser un dict (respuesta JSON) o una excepción.
    `file_status` permite simular un CDN que deniega/caducó (403/410, T29).
    """

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path.startswith("/api/v1/design-service/design/"):
            if isinstance(endpoint_body, Exception):
                raise endpoint_body
            return httpx.Response(endpoint_status, json=endpoint_body)
        if path == "/en/search/models":
            return httpx.Response(200, text=MAKERWORLD_HTML)
        return httpx.Response(
            file_status,
            content=file_body,
            headers={"content-length": str(len(file_body))},
        )

    return httpx.MockTransport(handler)


def test_makerworld_download_resolves_endpoint_and_writes_file(tmp_path):
    """RF-35 (T28): endpoint medido → `url` del body → descarga real del fichero.

    El shape del 200 se diseña según la especificación declarada `{url, name}`
    `[NECESITA ACLARACIÓN: shape del 200 de MakerWorld]`: el gate de invitado
    (403) sigue activo, re-sondeado en vivo el 2026-11-19.
    """
    seen: list[httpx.Request] = []
    adapter = MakerWorldAdapter(
        transport=makerworld_download_transport(
            {"url": MAKERWORLD_FILE_URL, "name": "phone-stand"}, seen
        )
    )
    m = run(adapter.search("phone stand", 1)).items[0]  # fixture con 2 diseños
    fractions: list[float] = []
    dest = tmp_path / "phone stand.stl"

    result = run(adapter.download(m, dest, on_progress=fractions.append))

    # la URL del modelo es el endpoint de descarga medido (plan §4)
    assert m.download_url == MAKERWORLD_ENDPOINT
    endpoint_requests = [
        r for r in seen if r.url.path.startswith("/api/v1/design-service/design/")
    ]
    assert len(endpoint_requests) == 1, "falta la petición al endpoint de descarga"
    endpoint = endpoint_requests[0]
    assert endpoint.url.path == "/api/v1/design-service/design/888/model"
    assert endpoint.url.params.get("type") == "download"
    for header, value in MAKERWORLD_DOWNLOAD_HEADERS.items():
        assert endpoint.headers.get(header) == value, f"falta la cabecera {header}"
    # el fichero se bajó del enlace RESUELTO (no de la página ni del endpoint)
    file_requests = [r for r in seen if r.url.host == "cdn.example"]
    assert file_requests and file_requests[0].url.path == "/files/phone-stand.stl"
    assert result == dest
    assert dest.read_bytes() == MAKERWORLD_FILE_BYTES
    # progreso informado durante la descarga (RF-15)
    assert fractions, "el progreso debe informarse durante la descarga"
    assert fractions[-1] == 1.0
    assert all(0.0 <= f <= 1.0 for f in fractions)


def test_makerworld_download_without_url_in_body_fails_honestly(tmp_path):
    """RF-36: el 200 no trae `url` → DownloadError ES, sin archivo ni CDN."""
    seen: list[httpx.Request] = []
    adapter = MakerWorldAdapter(
        transport=makerworld_download_transport({"code": 0}, seen)
    )
    m = run(adapter.search("phone stand", 1)).items[0]  # fixture con 2 diseños
    dest = tmp_path / "phone stand.stl"

    with pytest.raises(DownloadError) as excinfo:
        run(adapter.download(m, dest))

    message = excinfo.value.user_message
    assert "no pudo resolver un enlace de descarga" in message
    assert "MakerWorld" in message
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []  # ni parcial
    assert not any(r.url.host == "cdn.example" for r in seen)  # jamás el CDN


def test_makerworld_download_endpoint_error_fails_honestly(tmp_path):
    """RF-36: el endpoint de descarga falla (500) → DownloadError ES, sin restos."""
    seen: list[httpx.Request] = []
    adapter = MakerWorldAdapter(
        transport=makerworld_download_transport(
            {"detail": "boom"}, seen, endpoint_status=500
        )
    )
    m = run(adapter.search("phone stand", 1)).items[0]  # fixture con 2 diseños
    dest = tmp_path / "phone stand.stl"

    with pytest.raises(DownloadError) as excinfo:
        run(adapter.download(m, dest))

    message = excinfo.value.user_message
    assert "HTTP 500" in message  # el motivo real, en español
    assert "MakerWorld" in message
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []
    assert not any(r.url.host == "cdn.example" for r in seen)


# ---------- T29 (C3): guardia honesta ante el gate de login (RF-36, RF-20) ----------

# Gate medido en vivo (sondas T24/T28): idéntico en makerworld.com y www
GATE_BODY = {"code": 1, "error": "Please log in to download models."}


def test_makerworld_download_gate_403_explains_login_in_spanish(tmp_path):
    """RF-36 (T29): el gate `403 Please log in…` → DownloadError en español.

    Sin el error crudo de la plataforma (inglés) y sin bucle de reintento: el
    mensaje explica el motivo real (hay que iniciar sesión) para que la cola
    marque «Fallida» y el usuario pueda reintentarla (RF-20).
    """
    seen: list[httpx.Request] = []
    adapter = MakerWorldAdapter(
        transport=makerworld_download_transport(GATE_BODY, seen, endpoint_status=403)
    )
    m = run(adapter.search("phone stand", 1)).items[0]  # fixture con 2 diseños
    dest = tmp_path / "phone stand.stl"

    with pytest.raises(DownloadError) as excinfo:
        run(adapter.download(m, dest))

    message = excinfo.value.user_message
    assert "MakerWorld" in message
    assert "iniciar sesión" in message.lower()  # motivo real, traducido
    assert "Please log in" not in message  # sin el error crudo de la plataforma
    assert "HTTP 403" in message  # causa técnica honesta
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []  # ni parcial
    assert not any(r.url.host == "cdn.example" for r in seen)  # jamás el CDN


@pytest.mark.parametrize("status", [403, 410])
def test_makerworld_cdn_denied_or_expired_fails_as_download_error(tmp_path, status):
    """RF-36/RF-20 (T29): CDN firmado con 403/410 → DownloadError ES, sin restos.

    Enlace caducado o denegado (plan §8): la cola debe tratarlo como tarea
    «Fallida» reintenable, no como error de plataforma ni con reintento en bucle.
    """
    seen: list[httpx.Request] = []
    adapter = MakerWorldAdapter(
        transport=makerworld_download_transport(
            {"url": MAKERWORLD_FILE_URL, "name": "phone-stand"},
            seen,
            file_status=status,
        )
    )
    m = run(adapter.search("phone stand", 1)).items[0]  # fixture con 2 diseños
    dest = tmp_path / "phone stand.stl"

    with pytest.raises(DownloadError) as excinfo:
        run(adapter.download(m, dest))

    message = excinfo.value.user_message
    assert f"HTTP {status}" in message
    assert "MakerWorld" in message
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []  # sin `.partial` ni restos
    # el CDN SÍ se consultó (y contestó 403/410): el fallo es del enlace
    assert any(r.url.host == "cdn.example" for r in seen)


def test_makeronline_error_code_raises_platform_error():
    """MakerOnline devuelve 200 con código de error → error claro (roto, honesto)."""
    payload = {"code": 11111, "message": "The print type must be an integer.", "data": {}}
    adapter = make_adapter(MakerOnlineAdapter, payload)
    with pytest.raises(PlatformError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


# ---------- Degradación controlada (mejor esfuerzo) ----------


@pytest.mark.parametrize("cls", ALL_ADAPTERS, ids=lambda c: c.__name__)
def test_http_500_raises_platform_error(cls):
    """RF-7/RF-32: fallo de plataforma → PlatformError con mensaje claro."""
    adapter = make_adapter(cls, {"detail": "boom"}, status=500)
    with pytest.raises(PlatformError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


@pytest.mark.parametrize("cls", ALL_ADAPTERS, ids=lambda c: c.__name__)
def test_connect_error_raises_network_error(cls):
    """RF-31/RF-32: sin conexión → NetworkError con mensaje claro."""
    adapter = make_adapter(
        cls,
        httpx.ConnectError("refused", request=httpx.Request("GET", "https://x.test")),
    )
    with pytest.raises(NetworkError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


def test_controlled_skip_pattern_for_all_six():
    """RF-5: patrón de omisión controlada (6 plataformas) — ninguna lanza error."""
    outcomes = {}
    for cls in ALL_ADAPTERS:
        adapter = cls()  # sin credenciales
        mode = adapter.select_mode(None)
        assert mode in {"skip", "guest"}
        notice = adapter.skip_message()
        if mode == "skip":
            assert notice, "la omisión debe notificarse"
        else:
            assert notice is None
        outcomes[cls.__name__] = mode
    assert outcomes["Cults3DAdapter"] == "skip"
    assert outcomes["CrealityCloudAdapter"] == "skip"
    assert outcomes["ThingiverseAdapter"] == "skip"  # T30: exige token (RF-37)
    assert outcomes["MakerWorldAdapter"] == "guest"
    assert outcomes["ThangsAdapter"] == "guest"
    assert outcomes["MakerOnlineAdapter"] == "guest"


# ---------- T33 (C3): regresión RF-39 — sin tocar thangs.py/makeronline.py ----------


def test_thangs_401_omits_with_real_reason_and_rest_intact():
    """RF-39 (T33): Thangs 401 (turnstile) → omisión con el motivo real.

    Regresión SIN cambios en `thangs.py`: el adaptador lanza
    `AuthRequiredError` honesto en español y la búsqueda unificada lo omite
    notificándolo, continuando con el resto de resultados intactos.
    """
    denied = {"detail": "turnstile"}

    adapter = make_adapter(ThangsAdapter, denied, status=401)
    with pytest.raises(AuthRequiredError):  # motivo real, en español
        run(adapter.search("vase", 1))

    outcome = run(
        parallel_search(
            [
                make_adapter(ThangsAdapter, denied, status=401),
                make_adapter(MakerOnlineAdapter, MAKERONLINE_PAYLOAD),
            ],
            "vase",
            1,
        )
    )
    (notice,) = outcome.failures
    assert notice.platform == "Thangs"
    assert "requiere credenciales" in notice.message  # el motivo real
    assert "Bóveda" in notice.message  # y la solución, en español
    assert outcome.skipped == []  # fallo honesto, no auto-omisión
    (page,) = outcome.pages  # el resto de resultados sigue intacto
    assert [m.id for m in page.items] == ["makeronline:9"]


def test_makeronline_error_code_omits_with_real_reason_and_rest_intact():
    """RF-39 (T33): MakerOnline `code:11111` → omisión con el motivo real.

    Regresión SIN cambios en `makeronline.py`: el 200 con código de error NO
    pasa por «sin resultados»; la búsqueda unificada lo omite con el motivo
    real y continúa con el resto.
    """
    broken = {
        "code": 11111,
        "message": "The print type must be an integer.",
        "data": {},
    }

    adapter = make_adapter(MakerOnlineAdapter, broken)
    with pytest.raises(PlatformError):  # «error interno del servidor»
        run(adapter.search("vase", 1))

    outcome = run(
        parallel_search(
            [
                make_adapter(MakerOnlineAdapter, broken),
                make_adapter(ThangsAdapter, THANGS_PAYLOAD),
            ],
            "vase",
            1,
        )
    )
    (notice,) = outcome.failures
    assert notice.platform == "MakerOnline"
    assert "error interno" in notice.message  # el motivo real (makeronline.py)
    assert outcome.skipped == []
    (page,) = outcome.pages  # el resto de resultados sigue intacto
    assert [m.id for m in page.items] == ["thangs:abc-123"]


# ---------- T47 (C5): RF-43 — page_url verificada en vivo (T46) y None honesto ----------


def test_makerworld_page_url_follows_the_verified_pattern():
    """RF-43: patrón VERIFICADO en vivo (T46, 2026-12-05, script
    `/tmp/opencode/probe_c5_makerworld_url.py`): `https://www.makerworld.com/
    en/models/{id}-{slug}` devolvió **200 con la ficha** del diseño 1665014
    (las variantes sin `www`/sin slug dieron 403 → no se afirman)."""
    adapter = make_adapter(MakerWorldAdapter, MAKERWORLD_HTML)
    first, second = run(adapter.search("foldable", 1)).items
    assert first.page_url == "https://www.makerworld.com/en/models/888-phone-stand"
    assert second.page_url == "https://www.makerworld.com/en/models/889-foldable-box"
    # Regresión T28 (RF-35): `download_url` sigue siendo el ENDPOINT de descarga
    assert first.download_url == (
        "https://makerworld.com/api/v1/design-service/design/888/model"
    )


# Payload mínimo (claves que `parse_item` lee) para las plataformas SIN URL verificada.
_PAGE_URLLESS_RAW = {
    "ThingiverseAdapter": {"id": 42, "name": "Hook", "creator": {"name": "ana"},
                           "downloadUrl": "https://cdn.example/hook.stl"},
    "ThangsAdapter": {"id": "abc-123", "name": "Gear", "owner": "gearhead",
                      "downloadUrl": "https://cdn.example/gear.stl"},
    "Cults3DAdapter": {"id": 1, "title": "Clip", "author": {"username": "u"},
                       "download_url": "https://cdn.example/c.stl"},
    "CrealityCloudAdapter": {"id": 7, "name": "Hook", "creator": "ana",
                             "fileUrl": "https://cdn.example/f.stl"},
    "MakerOnlineAdapter": {"id": 9, "title": "Clip", "author": "tidy",
                            "url": "https://cdn.example/clip.stl"},
}


@pytest.mark.parametrize(
    "cls",
    [ThingiverseAdapter, ThangsAdapter, Cults3DAdapter,
     CrealityCloudAdapter, MakerOnlineAdapter],
    ids=lambda c: c.__name__,
)
def test_platforms_without_verified_page_url_get_none(cls):
    """RF-43: sin patrón verificado (sondeo 2026-12-05: Thingiverse/Thangs 401,
    Cults3D/Creality 403, MakerOnline roto) → `page_url = None` honesto;
    RF-44 mantendría el icono oculto. `download_url` intacto."""
    model = cls().parse_item(_PAGE_URLLESS_RAW[cls.__name__])
    assert model.page_url is None
    assert model.download_url
