# tests/test_thumbnail_wiring.py — T38 (M12/C4): cableado de miniaturas.
# RF-41: `run()` construye la ventana con `ThumbnailCache.default()` real y
#        la ventana acepta un cliente HTTP inyectable (sin red en tests).
# RF-42: con `cache=None` no se emite NINGUNA petición de miniatura
#        (regresión del defecto B: `build_window()` sin caché).
import asyncio
import inspect
from pathlib import Path

import httpx

from stlhub.core.models import Model3D, Page
from stlhub.core.thumbnails import ThumbnailCache
from stlhub.core.vault import VaultSession
from stlhub.ui.app import MainWindow
from test_thumbnails import png_bytes
from test_ui_wiring import OkAdapter, finish, fresh_loop

# ---------- Dobles: adaptador cuyos modelos SÍ traen miniatura ----------


class ThumbAdapter(OkAdapter):
    """Igual que `OkAdapter` pero con URL de miniatura en cada modelo."""

    # Knob de test: permite cambiar la URL de miniatura entre búsquedas
    # (lo usa el test del worker viejo para distinguir páginas).
    THUMB_PREFIX = "https://cdn.example/t/"

    async def search(self, query: str, page: int) -> Page:
        items = [
            Model3D(
                id=f"{self.platform_name}:{i}",
                title=f"Modelo {i}",
                author=f"Autor {i}",
                platform=self.platform_name,
                thumbnail=f"{self.THUMB_PREFIX}{i}.png",
                download_url=f"https://cdn.example/f/{i}.stl",
                formats=["stl"],
            )
            for i in range(self.total)
        ]
        return Page(
            items=items, page=page, page_size=24, total=self.total, has_next=self.has_next
        )


class PagedThumbAdapter(ThumbAdapter):
    """25 resultados: con más de 24 ítems la paginación unificada (RF-8/9)
    habilita «Siguiente» en la página 1 (igual que `NextPageAdapter`)."""

    total = 25
    has_next = True


def recording_client(seen: list[str]) -> httpx.AsyncClient:
    """Cliente con `MockTransport` que registra cada petición y devuelve PNG."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=png_bytes())

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ---------- RF-41: la ventana de producción nace con caché real ----------


def test_production_window_is_built_with_a_real_cache(tmp_path, monkeypatch):
    """RF-41 (T38): `build_production_window()` usa `ThumbnailCache.default()`.

    Regresión del defecto B1 medido en vivo: `run()` → `build_window()` sin
    caché → `explorer_view._cache is None` → 0/24 miniaturas siempre.
    """
    from stlhub.ui.app import build_production_window, create_application

    create_application()  # Qt exige QApplication antes de cualquier QWidget
    thumbs = tmp_path / "thumbs"
    monkeypatch.setattr(
        ThumbnailCache,
        "default",
        classmethod(lambda cls, config=None: ThumbnailCache(thumbs)),
    )
    window = build_production_window()
    cache = window.explorer_view._cache
    assert cache is not None, "la ventana de producción debe llevar caché"
    assert Path(cache.directory) == thumbs


def test_run_builds_the_window_through_the_production_helper():
    """RF-41 (T38): `run()` compone la ventana con el helper de producción."""
    from stlhub.ui import app as app_module

    source = inspect.getsource(app_module.run)
    assert "build_production_window()" in source, (
        "`run()` debe construir la ventana con `build_production_window()`"
    )


# ---------- RF-41/RF-42: sin caché NO se pide ninguna miniatura ----------


def test_window_without_cache_skips_thumbnail_downloads(tmp_path):
    """RF-41/RF-42 (T38): `MainWindow(cache=None)` → 0 peticiones de miniatura.

    Regresión del defecto B (medido: `cache en run() real -> None`): con la
    caché ausente la app no debe emitir ni un GET de miniatura.
    """
    seen: list[str] = []
    client = recording_client(seen)

    async def scenario():
        window = MainWindow(
            cache=None,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        await asyncio.sleep(0.1)
        await client.aclose()
        return window

    _app, loop = fresh_loop()
    window = finish(loop, scenario())
    assert window.explorer_view._cache is None
    assert seen == [], f"sin caché no debe descargarse ninguna miniatura: {seen}"


# ---------- RF-41/RF-28: worker de miniaturas tras la búsqueda (T39) ----------


def test_search_populates_the_thumbnail_cache_and_shows_images(tmp_path):
    """RF-41 (T39): tras buscar, la caché se puebla y la tarjeta pinta la imagen.

    Regresión del defecto B2 medido en vivo: 0/24 miniaturas porque
    `fetch_thumbnail` nunca se invocaba desde la aplicación.
    """
    seen: list[str] = []
    client = recording_client(seen)
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario():
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        # Espera a que terminen la búsqueda Y las miniaturas (sin bloquear Qt).
        for _ in range(250):
            await asyncio.sleep(0.02)
            cards = window.explorer_view.cards()
            if cards and all(card.has_thumbnail() for card in cards):
                break
        cards = window.explorer_view.cards()
        painted = [card.has_thumbnail() for card in cards]
        urls = [card.model.thumbnail for card in cards]
        await client.aclose()
        return cards, painted, urls, list(seen)

    _app, loop = fresh_loop()
    cards, painted, urls, seen = finish(loop, scenario())
    assert cards, "la búsqueda debe pintar la cuadrícula"
    assert seen, "debe haber peticiones de miniatura (RF-41)"
    assert len(seen) == len(urls), "una petición por miniatura de la página"
    for url in urls:
        assert cache.get(url) is not None, "la caché local debe quedar poblada"
    assert all(painted), "todas las tarjetas deben mostrar su miniatura"


def test_search_paints_grid_before_thumbnails_finish(tmp_path):
    """RF-41/RF-28 (T39): la cuadrícula se pinta mientras la miniatura está
    EN VUELO (transporte retenido con un evento: la UI nunca espera a la red)."""
    gate = asyncio.Event()
    started = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        started.set()
        await gate.wait()
        return httpx.Response(200, content=png_bytes())

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        evidence: dict = {}
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        # 1) La búsqueda pinta la cuadrícula...
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards():
                break
        evidence["grid"] = bool(window.explorer_view.cards())
        evidence["status"] = window.explorer_view.status_label.text()
        # 2) ...y la miniatura queda EN VUELO (retenida por la red).
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
        except TimeoutError:
            pass
        evidence["in_flight"] = started.is_set() and not gate.is_set()
        evidence["painted_while_in_flight"] = any(
            card.has_thumbnail() for card in window.explorer_view.cards()
        )
        # 3) Se suelta la red: las miniaturas aparecen después, sin re-pintar.
        gate.set()
        for _ in range(250):
            await asyncio.sleep(0.02)
            cards = window.explorer_view.cards()
            if cards and all(card.has_thumbnail() for card in cards):
                break
        evidence["after"] = [card.has_thumbnail() for card in window.explorer_view.cards()]
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["grid"], "la cuadrícula debe pintarse sin esperar a la red"
    assert "resultado" in evidence["status"], "el resumen también se pinta antes"
    assert evidence["in_flight"], "la descarga de miniatura debe estar en vuelo"
    assert not evidence["painted_while_in_flight"], "aún no hay imagen (red retenida)"
    assert evidence["after"] and all(evidence["after"]), (
        "al liberarse la red, las miniaturas se pintan (RF-41)"
    )


# ---------- RF-41: anti-duplicados y guardia de generación (T40) ----------


def test_same_url_requested_twice_downloads_once(tmp_path):
    """RF-41 (T40): ida y vuelta de páginas con la misma URL → UN solo GET.

    Regresión: al volver a la página 1 mientras su primera descarga sigue
    EN VUELO, el worker nuevo no debe disparar una segunda petición para la
    misma URL (futuro compartido `_inflight_thumbnails`).
    """
    gate = asyncio.Event()
    counts: dict[str, int] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        counts[url] = counts.get(url, 0) + 1
        await gate.wait()
        return httpx.Response(200, content=png_bytes())

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(PagedThumbAdapter,),
        )
        evidence: dict = {}
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        # 1) Página 1: la primera descarga queda EN VUELO (retenida).
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards() and sum(counts.values()) >= 1:
                break
        evidence["first_in_flight"] = sum(counts.values()) >= 1 and not gate.is_set()
        url_first = next(iter(counts))
        # 2) «Siguiente» → página 2 (mientras la de la pág. 1 sigue en vuelo).
        assert window.explorer_view.next_button.isEnabled(), (
            "con 25 ítems «Siguiente» debe estar habilitado (RF-9)"
        )
        window.explorer_view.next_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.page_label.text() == "Página 2":
                break
        evidence["page2"] = window.explorer_view.page_label.text()
        # 3) «◀ Anterior» → VUELTA a la página 1: nuevo worker, MISMA URL.
        window.explorer_view.previous_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.page_label.text() == "Página 1":
                break
        evidence["page1_back"] = window.explorer_view.page_label.text()
        await asyncio.sleep(0.5)  # deja correr al worker de la vuelta
        evidence["during"] = dict(counts)
        evidence["url_first"] = url_first
        # 4) Se libera la red y todo termina.
        gate.set()
        for _ in range(250):
            await asyncio.sleep(0.02)
            cards = window.explorer_view.cards()
            if cards and all(card.has_thumbnail() for card in cards):
                break
        evidence["after"] = dict(counts)
        evidence["painted"] = [
            card.has_thumbnail() for card in window.explorer_view.cards()
        ]
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["first_in_flight"], "la primera descarga debe estar en vuelo"
    assert evidence["page2"] == "Página 2", "el clic en «Siguiente» debe paginar"
    assert evidence["page1_back"] == "Página 1", "el clic en «◀» debe volver"
    assert evidence["during"].get(evidence["url_first"], 0) >= 1, "hay descargas"
    assert evidence["painted"] and all(evidence["painted"]), (
        "la página 1 de vuelta debe pintar sus miniaturas"
    )
    duplicated = {url: n for url, n in evidence["after"].items() if n != 1}
    assert not duplicated, (
        f"cada URL debe descargarse UNA sola vez (RF-41): {duplicated}"
    )


def test_stale_worker_does_not_paint_on_a_newer_page(tmp_path, monkeypatch):
    """RF-41 (T40): un worker viejo NO pinta sobre la página nueva.

    Nace en VERDE: la guardia `_search_generation` llegó con T39; se conserva
    como test de regresión (transparencia patrón T31–T33).
    """
    gate = asyncio.Event()
    stale_started = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/v1/" in url:  # miniatura de la página VIEJA: retenida
            stale_started.set()
            await gate.wait()
            return httpx.Response(200, content=png_bytes())
        return httpx.Response(404)  # la página NUEVA «falla» → marcador

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")
    monkeypatch.setattr(ThumbAdapter, "THUMB_PREFIX", "https://cdn.example/v1/")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        evidence: dict = {}
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        # 1) Worker VIEJO en vuelo con la miniatura v1 retenida.
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards() and stale_started.is_set():
                break
        evidence["stale_in_flight"] = stale_started.is_set() and not gate.is_set()
        # 2) Búsqueda más reciente: página nueva con miniaturas v2 (404).
        monkeypatch.setattr(ThumbAdapter, "THUMB_PREFIX", "https://cdn.example/v2/")
        window.explorer_view.search_field.setText("jarra")
        window.explorer_view.search_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.status_label.text().startswith("1 resultado"):
                break
        evidence["new_page_cards"] = bool(window.explorer_view.cards())
        # 3) AHORA termina el worker viejo: no debe pintar (guardia).
        gate.set()
        await asyncio.sleep(0.5)
        evidence["painted"] = [
            card.has_thumbnail() for card in window.explorer_view.cards()
        ]
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["stale_in_flight"], "el worker viejo debe estar en vuelo"
    assert evidence["new_page_cards"], "la página nueva debe pintarse"
    assert evidence["painted"] and not any(evidence["painted"]), (
        "ninguna tarjeta de la página nueva debe recibir la miniatura VIEJA "
        "(guardia de generación, RF-41)"
    )


# ---------- RF-42/RF-32: degradación a marcador (T41) ----------


class MixedThumbAdapter(ThumbAdapter):
    """3 modelos para una página MIXTA: uno pinta, otro falla, otro pinta."""

    total = 3


def _collect_bridge_failed(window: MainWindow) -> list:
    """Lista a la que `Bridge.failed` añade cada excepción (RF-32)."""
    failed: list = []
    window._bridge.failed.connect(failed.append)
    return failed


def test_thumbnail_unexpected_error_keeps_placeholder_and_emits_no_failed(
    tmp_path, monkeypatch
):
    """RF-42/RF-32 (T41): `OSError` de disco en la caché → marcador, SIN `failed`.

    Este es el ROJO REAL del C4: hoy la excepción se propagaría desde
    `fetch_thumbnail` → `Bridge.failed` → la barra de estado enseñaría el error.
    """
    seen: list[str] = []
    client = recording_client(seen)
    cache = ThumbnailCache(tmp_path / "thumbs")

    def broken_put(self, url: str, data: bytes):  # noqa: ARG001 — disco lleno
        raise OSError(28, "No queda espacio en el dispositivo")

    monkeypatch.setattr(ThumbnailCache, "put", broken_put)

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        failed = _collect_bridge_failed(window)
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards():
                break
        await asyncio.sleep(0.6)  # el worker intenta guardar y falla
        cards = window.explorer_view.cards()
        evidence = {
            "cards": len(cards),
            "status": window.explorer_view.status_label.text(),
            "painted": [c.has_thumbnail() for c in cards],
            "failed": list(failed),
        }
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["cards"] == 1, "la cuadrícula sigue intacta"
    assert "resultado" in evidence["status"], "el resumen sigue intacto"
    assert evidence["painted"] == [False], (
        "con la caché rota la tarjeta conserva el marcador (RF-42)"
    )
    assert evidence["failed"] == [], (
        f"ninguna excepción debe llegar al Bridge.failed (RF-32): {evidence['failed']}"
    )


def test_thumbnail_http_error_keeps_placeholder_and_view_intact(tmp_path):
    """RF-42 (T41): HTTP 500 → `fetch_thumbnail` devuelve `None` → marcador."""
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"boom")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        failed = _collect_bridge_failed(window)
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards():
                break
        await asyncio.sleep(0.4)
        cards = window.explorer_view.cards()
        evidence = {
            "status": window.explorer_view.status_label.text(),
            "painted": [c.has_thumbnail() for c in cards],
            "failed": list(failed),
        }
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert "resultado" in evidence["status"], "la vista sigue operativa"
    assert evidence["painted"] == [False], "500 → marcador, sin excepción"
    assert evidence["failed"] == []


def test_thumbnail_non_image_body_shows_placeholder(tmp_path):
    """RF-42 (T41): 200 con bytes HTML (captcha/anti-hotlink) → `pixmap.isNull`
    → marcador «Sin miniatura», nunca una imagen rota."""

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>denied</html>")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(ThumbAdapter,),
        )
        failed = _collect_bridge_failed(window)
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            if window.explorer_view.cards():
                break
        await asyncio.sleep(0.4)
        cards = window.explorer_view.cards()
        evidence = {
            "painted": [c.has_thumbnail() for c in cards],
            "label_text": [c.thumbnail_label.text() for c in cards],
            "failed": list(failed),
        }
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["painted"] == [False], "HTML → no es imagen → marcador"
    assert evidence["label_text"] == ["Sin miniatura"], "el marcador sigue visible"
    assert evidence["failed"] == []


def test_mixed_results_paint_ok_cards_and_keep_failed_placeholders(tmp_path):
    """RF-42/RF-31 (T41): en la MISMA página, una tarjeta pinta y otra falla."""
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/1.png" in url:
            return httpx.Response(500, content=b"boom")
        return httpx.Response(200, content=png_bytes())

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = ThumbnailCache(tmp_path / "thumbs")

    async def scenario() -> dict:
        window = MainWindow(
            cache=cache,
            thumbnail_client=client,
            vault=VaultSession(path=tmp_path / "vault.enc"),
            adapter_classes=(MixedThumbAdapter,),
        )
        failed = _collect_bridge_failed(window)
        window.explorer_view.search_field.setText("vaso")
        window.explorer_view.search_button.click()
        for _ in range(250):
            await asyncio.sleep(0.02)
            cards = window.explorer_view.cards()
            if len(cards) == 3 and any(c.has_thumbnail() for c in cards):
                break
        await asyncio.sleep(0.4)
        cards = window.explorer_view.cards()
        evidence = {
            "status": window.explorer_view.status_label.text(),
            "painted": [c.has_thumbnail() for c in cards],
            "failed": list(failed),
        }
        await client.aclose()
        return evidence

    _app, loop = fresh_loop()
    evidence = finish(loop, scenario())
    assert evidence["status"], "hay resumen de la búsqueda"
    assert len(evidence["painted"]) == 3, "las 3 tarjetas están pintadas"
    assert evidence["painted"] == [True, False, True], (
        f"la fallada conserva el marcador y las demás pintan: {evidence['painted']}"
    )
    assert evidence["failed"] == []
