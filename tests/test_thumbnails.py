# tests/test_thumbnails.py — T17 (M6): caché local de miniaturas.
# RF-13: miniaturas en el directorio de caché de `platformdirs` con límite de
#        tamaño configurable; la caché evita volver a descargar (solo reduce
#        tráfico, no habilita uso sin conexión).
import asyncio
import os

import httpx

from stlhub.core.config import AppConfig
from stlhub.core.thumbnails import ThumbnailCache, fetch_thumbnail

URL_A = "https://cdn.example.com/thumbs/benchy.png"
URL_B = "https://cdn.example.com/thumbs/caliber.png"


def make_cache(tmp_path, max_bytes: int = 100 * 1024) -> ThumbnailCache:
    return ThumbnailCache(tmp_path / "thumbs", max_bytes=max_bytes)


def png_bytes() -> bytes:
    """PNG real de 16×16 generado con Qt (offscreen)."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0xFF3366)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    data = bytes(buffer.data())
    buffer.close()
    return data


# ---------- RF-13: ubicación y claves ----------


def test_default_cache_directory_is_platformdirs_cache_dir(monkeypatch, tmp_path):
    """RF-13: la caché vive en el directorio de caché de platformdirs."""
    monkeypatch.setattr(
        "stlhub.core.thumbnails.thumbnail_cache_dir", lambda: tmp_path / "thumbs"
    )
    config = AppConfig(thumbnail_cache_max_bytes=4096)
    cache = ThumbnailCache.default(config)
    assert cache.directory == tmp_path / "thumbs"  # resuelve la ruta de platformdirs
    assert cache.max_bytes == 4096  # límite configurable desde AppConfig


def test_path_for_is_deterministic_unique_and_inside_cache(tmp_path):
    cache = make_cache(tmp_path)
    path_a = cache.path_for(URL_A)
    assert path_a == cache.path_for(URL_A)  # determinista → se reutiliza
    assert path_a != cache.path_for(URL_B)  # urls distintas → ficheros distintos
    assert path_a.parent == cache.directory  # dentro de la caché
    assert path_a.suffix == ".png"  # extensión derivada de la url
    # nombre seguro para el sistema de ficheros (sin caracteres de la url)
    assert "/" not in path_a.name and ":" not in path_a.name


def test_get_returns_none_when_not_cached(tmp_path):
    cache = make_cache(tmp_path)
    assert cache.get(URL_A) is None


def test_put_then_get_roundtrip(tmp_path):
    data = png_bytes()
    cache = make_cache(tmp_path)
    path = cache.put(URL_A, data)
    assert path.exists()
    assert path.read_bytes() == data
    assert cache.get(URL_A) == path  # ya cacheada: se sirve de disco


def test_get_touches_entry_for_lru_ordering(tmp_path):
    """Acceder a una miniatura la marca como reciente (evicción LRU)."""
    import time

    cache = make_cache(tmp_path, max_bytes=15)
    old = cache.put(URL_A, b"a" * 10)
    os.utime(old, (1000, 1000))  # entrada antigua
    before = old.stat().st_mtime

    time.sleep(0.01)
    assert cache.get(URL_A) == old  # se usa → se refresca (touch)
    assert old.stat().st_mtime > before

    # la marcamos como lo más reciente (posterior a la nueva entrada)
    os.utime(old, (time.time() + 1000, time.time() + 1000))
    new = cache.put(URL_B, b"b" * 10)  # total 20 > 15 → hay que evictar

    assert old.exists()  # usada recientemente → se conserva
    assert not new.exists()  # la menos usada (recién puesta) se evictó


# ---------- RF-13: límite de tamaño configurable ----------


def test_cache_stays_within_configured_size_limit(tmp_path):
    cache = make_cache(tmp_path, max_bytes=300)
    first = cache.put(URL_A, b"a" * 120)
    os.utime(first, (1000, 1000))
    second = cache.put(URL_B, b"b" * 120)
    os.utime(second, (2000, 2000))
    third = cache.put("https://cdn.example.com/thumbs/x.png", b"c" * 120)

    total = sum(f.stat().st_size for f in cache.directory.iterdir())
    assert total <= 300  # nunca supera el límite
    assert not first.exists()  # la más antigua se evictó
    assert second.exists() and third.exists()  # lo más reciente se conserva


def test_never_evicts_the_only_thumbnail_even_if_oversized(tmp_path):
    """Un único ítem grande se conserva (mejor una miniatura que ninguna)."""
    cache = make_cache(tmp_path, max_bytes=50)
    only = cache.put(URL_A, b"x" * 120)
    assert only.exists()


def test_limit_comes_from_app_config(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "stlhub.core.thumbnails.thumbnail_cache_dir", lambda: tmp_path / "thumbs"
    )
    cache = ThumbnailCache.default(AppConfig(thumbnail_cache_max_bytes=200))
    assert cache.max_bytes == 200
    assert cache.directory == tmp_path / "thumbs"


# ---------- RF-13: no volver a descargar ----------


def test_fetch_downloads_once_then_serves_from_cache(tmp_path):
    """RF-13: la segunda visualización NO vuelve a pedir la miniatura."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=png_bytes())

    cache = make_cache(tmp_path)
    transport = httpx.MockTransport(handler)

    async def scenario():
        async with httpx.AsyncClient(transport=transport) as client:
            first = await fetch_thumbnail(cache, URL_A, client)
            second = await fetch_thumbnail(cache, URL_A, client)
            return first, second

    first, second = asyncio.run(scenario())
    assert first is not None and second is not None
    assert first == second
    assert len(calls) == 1  # solo UNA descarga para dos visualizaciones
    assert first.read_bytes() == png_bytes()


def test_fetch_returns_none_on_http_error_without_caching(tmp_path):
    transport = httpx.MockTransport(lambda request: httpx.Response(404))
    cache = make_cache(tmp_path)

    async def scenario():
        async with httpx.AsyncClient(transport=transport) as client:
            return await fetch_thumbnail(cache, URL_A, client)

    assert asyncio.run(scenario()) is None
    assert cache.get(URL_A) is None  # no cachea basura


def test_fetch_returns_none_on_network_failure(tmp_path):
    """La miniatura es decorativa: un fallo de red no debe romper la vista."""
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    cache = make_cache(tmp_path)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_thumbnail(cache, URL_A, client)

    assert asyncio.run(scenario()) is None
    assert cache.get(URL_A) is None
