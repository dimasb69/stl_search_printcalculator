# tests/test_guest_adapters.py — T6 (M2): adaptadores invitado con HTTP simulado
# RF-3 (con credenciales → autenticado) y RF-4 (sin credenciales → invitado)
# para Printables y MyMiniFactory. Thingiverse exige token desde T30 (RF-5/RF-37)
# → su auto-omisión se testea en test_auth_adapters.py. Sin red real: httpx.MockTransport.
# Revalidación de búsqueda: payloads con la FORMA REAL medida de cada endpoint
# (Printables GraphQL searchPrints2, MMF /api/search, Thingiverse /things/search).
import asyncio

import httpx
import pytest

from stlhub.core.adapters import ADAPTER_CLASSES
from stlhub.core.adapters.mymimifactory import MyMiniFactoryAdapter
from stlhub.core.adapters.printables import PrintablesAdapter
from stlhub.core.adapters.thangs import ThangsAdapter
from stlhub.core.adapters.thingiverse import ThingiverseAdapter
from stlhub.core.errors import (
    AuthRejectedError,
    AuthRequiredError,
    NetworkError,
    PlatformError,
)
from stlhub.core.models import Credentials, Page

# Thingiverse sale de aquí en T30 (RF-5/RF-37): exige token → test_auth_adapters.py
GUEST_ADAPTERS = [PrintablesAdapter, MyMiniFactoryAdapter]

# Forma real del GraphQL searchPrints2 (medida en vivo: totalCount + items)
PRINTABLES_PAYLOAD = {
    "data": {
        "result": {
            "totalCount": 1613,
            "items": [
                {
                    "id": 3161,
                    "name": "3D Benchy",
                    "slug": "3d-benchy",
                    "user": {"handle": "CreativeTools"},
                    "image": {"filePath": "media/prints/3161/images/1401698_thumb.png"},
                    "downloadCount": 15230,
                    "datePublished": "2024-05-31T10:00:00Z",
                }
            ],
        }
    }
}

THINGIVERSE_PAYLOAD = {
    "hits": [
        {
            "id": 42,
            "name": "Wall Hook",
            "creator": {"name": "ana"},
            "thumbnail": "https://cdn.example/hook.png",
            "downloadUrl": "https://cdn.example/hook.stl",
            "license": "CC-BY-SA",
            "formats": ["stl", "3mf"],
            "createdAt": "2024-01-02T08:00:00Z",
            "downloads": 99,
        }
    ]
}

# Forma real de https://www.myminifactory.com/api/search (objectResults/totalObjects)
# `obj_id` (string, MEDIDO en vivo 2026-11-17: id "36153" → obj_id "145705") es el
# id del fichero descargable y NO coincide con el id del print → T26 lo usa para
# armar `download_url = /download/{obj_id}` (RF-35).
MYMINIFACTORY_PAYLOAD = {
    "objectResults": [
        {
            "id": 872041,
            "obj_id": "417712",
            "name": "Spiral Vase",
            "user_username": "potter",
            "obj_img": "https://cdn.example/vase.png",
            "absolute_url": "https://www.myminifactory.com/object/3d-print-spiral-vase-872041",
            "date_published": "2023-11-11T11:11:11Z",
            "likes": 5,
        }
    ],
    "totalObjects": 500,
    "page": 1,
}


def make_adapter(cls, payload, status=200, requests=None, credentials=None):
    """Adaptador con transporte HTTP simulado (fakes, sin red)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(status, json=payload)

    return cls(credentials=credentials, transport=httpx.MockTransport(handler))


def run(coro):
    """Ejecuta una corrutina en un bucle asyncio limpio (pytest sin plugin async)."""
    return asyncio.run(coro)


# ---------- RF-4: capacidad invitado de los tres adaptadores ----------


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_capability_allows_guest(cls):
    """RF-4: los adaptadores invitado declaran capacidad de invitado."""
    cap = cls().capability
    assert cap.allows_guest is True
    assert cap.requires_auth is False
    assert cap.platform in {"Printables", "MyMiniFactory"}


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_select_mode_is_guest_without_credentials(cls):
    """RF-4: sin credenciales → modo invitado."""
    adapter = cls()
    assert adapter.select_mode(None) == "guest"
    assert adapter.select_mode(Credentials(platform=adapter.capability.platform)) == "guest"


# ---------- RF-3: con credenciales → autenticado ----------


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_select_mode_is_authenticated_with_credentials(cls):
    """RF-3: con credenciales para la plataforma → modo autenticado."""
    adapter = cls(credentials=Credentials(platform=cls().capability.platform, token="tk"))
    assert adapter.select_mode(adapter.credentials) == "authenticated"


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_auth_header_sent_when_authenticated(cls):
    """RF-3: en modo autenticado la petición lleva la credencial."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(
        cls,
        {"items": [], "hits": [], "data": []},
        requests=requests,
        credentials=Credentials(platform="X", token="sekret-token"),
    )
    run(adapter.search("benchy", 1))
    assert requests, "no se emitió petición"
    assert requests[0].headers.get("authorization") == "Bearer sekret-token"


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_no_auth_header_as_guest(cls):
    """RF-4: en modo invitado NO se envía ninguna credencial."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(cls, {"items": [], "hits": [], "data": []}, requests=requests)
    run(adapter.search("benchy", 1))
    assert requests, "no se emitió petición"
    assert "authorization" not in requests[0].headers
    assert "x-api-key" not in requests[0].headers


# ---------- Búsqueda con respuesta simulada (normalización) ----------


def test_printables_search_normalizes_to_model3d():
    adapter = make_adapter(PrintablesAdapter, PRINTABLES_PAYLOAD)
    page = run(adapter.search("benchy", 1))
    assert isinstance(page, Page)
    (m,) = page.items
    assert m.id == "printables:3161"
    assert m.title == "3D Benchy"
    assert m.author == "CreativeTools"
    assert m.platform == "Printables"
    assert m.thumbnail == "https://media.printables.com/media/prints/3161/images/1401698_thumb.png"
    assert m.download_url == "https://www.printables.com/model/3161-3d-benchy"
    assert m.license is None  # el GraphQL de búsqueda no informa licencia
    assert m.formats == ["stl"]
    assert m.published_at is not None
    assert m.download_count == 15230
    assert page.total == 1613  # totalCount del GraphQL


def test_thingiverse_search_normalizes_to_model3d():
    adapter = make_adapter(ThingiverseAdapter, THINGIVERSE_PAYLOAD)
    (m,) = run(adapter.search("hook", 1)).items
    assert m.id == "thingiverse:42"
    assert m.platform == "Thingiverse"
    assert m.author == "ana"
    assert m.formats == ["stl", "3mf"]
    assert m.download_count == 99


def test_mymimifactory_search_normalizes_to_model3d():
    adapter = make_adapter(MyMiniFactoryAdapter, MYMINIFACTORY_PAYLOAD)
    page = run(adapter.search("vase", 1))
    (m,) = page.items
    assert m.id == "mymimifactory:872041"
    assert m.platform == "MyMiniFactory"
    assert m.author == "potter"
    assert m.license is None  # /api/search no informa licencia
    # T26 (RF-8): la descarga apunta al FICHERO (`obj_id`), no a la página
    assert m.download_url == "https://www.myminifactory.com/download/417712"
    assert m.download_count is None  # la fuente no informa descargas
    assert page.total == 500  # totalObjects


def test_search_pagination_fields():
    """RF-9 (contrato): page/page_size/has_next coherentes con la respuesta."""
    payload = {
        "data": {
            "result": {
                "items": [
                    {
                        "id": i,
                        "name": f"Model {i}",
                        "slug": f"model-{i}",
                        "user": {"handle": "a"},
                    }
                    for i in range(24)
                ]
            }
        }
    }
    adapter = make_adapter(PrintablesAdapter, payload)
    page = run(adapter.search("q", 2))
    assert page.page == 2
    assert page.page_size == 24
    assert len(page.items) == 24
    assert page.has_next is True  # página llena → puede haber más

    short = make_adapter(PrintablesAdapter, PRINTABLES_PAYLOAD)
    short_page = run(short.search("q", 1))
    assert short_page.has_next is True  # totalCount 1613 > 24 → hay más
    # sin total y con pocos ítems → no hay más páginas
    only_one = {"data": {"result": {"items": [PRINTABLES_PAYLOAD["data"]["result"]["items"][0]]}}}
    one = make_adapter(PrintablesAdapter, only_one)
    assert run(one.search("q", 1)).has_next is False


def test_invalid_item_is_skipped_best_effort():
    """Mejor esfuerzo: un ítem inválido no rompe toda la respuesta (RF-7/RF-32)."""
    payload = {
        "data": {
            "result": {
                "items": [
                    {"id": 1, "name": ""},  # título vacío → inválido, se omite
                    PRINTABLES_PAYLOAD["data"]["result"]["items"][0],
                ]
            }
        }
    }
    adapter = make_adapter(PrintablesAdapter, payload)
    page = run(adapter.search("q", 1))
    assert len(page.items) == 1
    assert page.items[0].id == "printables:3161"


# ---------- Degradación controlada ante fallo HTTP ----------


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_http_500_raises_platform_error(cls):
    """Fallo de la plataforma → PlatformError con mensaje claro (RF-7/RF-32)."""
    adapter = make_adapter(cls, {"detail": "boom"}, status=500)
    with pytest.raises(PlatformError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


@pytest.mark.parametrize("cls", GUEST_ADAPTERS, ids=lambda c: c.__name__)
def test_connect_error_raises_network_error(cls):
    """Sin conexión → NetworkError con mensaje claro (RF-31/RF-32)."""
    adapter = make_adapter(
        cls,
        httpx.ConnectError("refused", request=httpx.Request("GET", "https://x.test")),
    )
    with pytest.raises(NetworkError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


# ---------- Descarga con respuesta simulada ----------


# ---------- Revalidación de búsqueda: endpoints reales medidos en vivo ----------


def test_printables_search_posts_graphql_with_offset():
    """Printables: POST al GraphQL real (searchPrints2) con offset por página."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(PrintablesAdapter, PRINTABLES_PAYLOAD, requests=requests)
    run(adapter.search("foldable", 3))
    req = requests[0]
    assert req.method == "POST"
    assert req.url.path == "/graphql/"
    body = req.content.decode()
    assert "searchPrints2" in body
    assert "foldable" in body
    assert "offset: 48" in body  # página 3 → (3-1)*24


@pytest.mark.parametrize(
    "cls,expected_path",
    [
        (PrintablesAdapter, "/graphql/"),
        (ThingiverseAdapter, "/things/search"),
        (MyMiniFactoryAdapter, "/api/search"),
        (ThangsAdapter, "/api/v4/models/search"),
    ],
    ids=lambda v: v.__name__ if isinstance(v, type) else v,
)
def test_search_hits_the_real_endpoint(cls, expected_path):
    """Cada adaptador apunta al endpoint real medido (no a los antiguos)."""
    requests: list[httpx.Request] = []
    adapter = make_adapter(cls, {"items": [], "hits": [], "data": []}, requests=requests)
    run(adapter.search("benchy", 1))
    assert requests[0].url.path == expected_path


def test_mymimifactory_search_sends_query_and_page():
    """MyMiniFactory: /api/search con los parámetros reales query/page/print.

    Medido en su search.js: `get('/api/search?page=N&print=1&query=...')`
    (el parámetro `q` lo ignora → devolvería resultados sin filtrar).
    """
    requests: list[httpx.Request] = []
    adapter = make_adapter(MyMiniFactoryAdapter, MYMINIFACTORY_PAYLOAD, requests=requests)
    run(adapter.search("llaveros", 2))
    req = requests[0]
    assert req.url.path == "/api/search"
    assert req.url.params.get("query") == "llaveros"
    assert req.url.params.get("page") == "2"
    assert req.url.params.get("print") == "1"


@pytest.mark.parametrize("cls", [ThingiverseAdapter, ThangsAdapter], ids=lambda c: c.__name__)
def test_401_without_credentials_is_auth_required(cls):
    """Honestidad: 401 SIN credenciales → «requiere credenciales» (no «rechazadas»)."""
    adapter = make_adapter(cls, {"hits": []}, status=401)
    with pytest.raises(AuthRequiredError) as excinfo:
        run(adapter.search("q", 1))
    assert "Bóveda" in excinfo.value.user_message


@pytest.mark.parametrize("cls", [ThingiverseAdapter, ThangsAdapter], ids=lambda c: c.__name__)
def test_401_with_credentials_is_auth_rejected(cls):
    """RF-24: 401 CON credenciales enviadas → credenciales rechazadas."""
    adapter = make_adapter(
        cls,
        {"hits": []},
        status=401,
        credentials=Credentials(platform=cls().capability.platform, token="caducada"),
    )
    with pytest.raises(AuthRejectedError):
        run(adapter.search("q", 1))


def test_printables_graphql_error_raises_platform_error():
    """Un error de GraphQL no se muestra como «sin resultados» (honestidad)."""
    adapter = make_adapter(PrintablesAdapter, {"errors": [{"message": "boom"}]})
    with pytest.raises(PlatformError) as excinfo:
        run(adapter.search("q", 1))
    assert excinfo.value.user_message


# ---------- T45 (C5): RF-43 — page_url con la evidencia del sondeo 2026-12-05 ----------


def test_printables_page_url_is_its_model_page_url():
    """RF-43: Printables expone la página del modelo como `page_url`.

    Convivencia (plan §6.2): en Printables `download_url` ES la página (la
    búsqueda no expone el fichero; T23 lo resuelve al descargar) → ambas
    cadenas son la misma por diseño y la descarga NO usa `page_url`.
    """
    adapter = make_adapter(PrintablesAdapter, PRINTABLES_PAYLOAD)
    (m,) = run(adapter.search("benchy", 1)).items
    assert m.page_url == "https://www.printables.com/model/3161-3d-benchy"
    assert m.download_url == "https://www.printables.com/model/3161-3d-benchy"


def test_mymimifactory_page_url_prefers_payload_url_over_absolute_url():
    """RF-43: MMF usa `url` del payload y, si falta, `absolute_url` (prioridad).

    Medido en vivo 2026-12-05: el payload trae ambas; `download_url` SIGUE
    siendo `/download/{obj_id}` (regresión RF-35/T26: no se confunden).
    """
    base_item = MYMINIFACTORY_PAYLOAD["objectResults"][0]
    with_url = {
        **MYMINIFACTORY_PAYLOAD,
        "objectResults": [
            {**base_item, "url": "https://www.myminifactory.com/prints/spiral-vase-872041"}
        ],
    }
    (m,) = run(make_adapter(MyMiniFactoryAdapter, with_url).search("vase", 1)).items
    assert m.page_url == "https://www.myminifactory.com/prints/spiral-vase-872041"
    assert m.download_url == "https://www.myminifactory.com/download/417712"

    # Sin `url` → fallback a `absolute_url` (fixture de la que parte la suite)
    (fallback,) = run(
        make_adapter(MyMiniFactoryAdapter, MYMINIFACTORY_PAYLOAD).search("vase", 1)
    ).items
    assert fallback.page_url == (
        "https://www.myminifactory.com/object/3d-print-spiral-vase-872041"
    )


# Payload mínimo por adaptador: claves que `parse_item` lee de verdad (T45).
_MINIMAL_RAW = {
    "ThingiverseAdapter": {"id": 42, "name": "Hook", "creator": {"name": "ana"},
                           "downloadUrl": "https://cdn.example/hook.stl"},
    "PrintablesAdapter": {"id": 3161, "name": "Benchy", "user": {"handle": "ct"}},
    "Cults3DAdapter": {"id": 1, "title": "Clip", "author": {"username": "u"},
                       "download_url": "https://cdn.example/c.stl"},
    "MyMiniFactoryAdapter": {"id": 872041, "obj_id": "417712", "name": "Vase",
                             "user_username": "potter"},
    "CrealityCloudAdapter": {"id": 7, "name": "Hook", "creator": "ana",
                             "fileUrl": "https://cdn.example/f.stl"},
    "MakerWorldAdapter": {"id": 1665014, "title": "Vase",
                          "designCreator": {"name": "ana"}},
    "ThangsAdapter": {"id": 5, "name": "Vase", "owner": "ana",
                      "downloadUrl": "https://cdn.example/t.stl"},
    "MakerOnlineAdapter": {"id": 9, "title": "Clip", "author": "tidy",
                            "url": "https://cdn.example/clip.stl"},
}


@pytest.mark.parametrize("cls", ADAPTER_CLASSES, ids=lambda c: c.__name__)
def test_all_adapters_expose_page_url_attribute(cls):
    """RF-43: TODOS los adaptadores normalizan con el atributo `page_url`."""
    model = cls().parse_item(_MINIMAL_RAW[cls.__name__])
    assert hasattr(model, "page_url")
    assert "page_url" in model.model_dump()
