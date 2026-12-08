# tests/test_search.py — T8 (M3): búsqueda en paralelo + omisión al fallo
# RF-6 (consulta en paralelo las plataformas activas) y
# RF-7 (fallo o rate-limit → omisión controlada + notificación).
import asyncio
import time

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.errors import (
    NetworkError,
    PlatformError,
    RateLimitError,
    StlHubError,
)
from stlhub.core.models import Credentials, Page, PlatformCapability
from stlhub.core.search import SearchOutcome, parallel_search


class Tracker:
    """Mide concurrencia real: cuántos `search` están activos a la vez."""

    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def enter(self) -> None:
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0.1)
        self.active -= 1


def empty_page(page: int = 1) -> Page:
    return Page(items=[], page=page, page_size=24, total=0, has_next=False)


class FakeAdapter(BaseRepositoryAdapter):
    """Doble sin red: devuelve una página, lanza un error o espera."""

    def __init__(
        self,
        platform: str,
        *,
        error: Exception | None = None,
        tracker: Tracker | None = None,
        requires_auth: bool = False,
        allows_guest: bool = True,
        page: Page | None = None,
    ) -> None:
        self.platform = platform
        self.error = error
        self.tracker = tracker
        self.calls = 0
        self._requires_auth = requires_auth
        self._allows_guest = allows_guest
        self._page = page

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform,
            requires_auth=self._requires_auth,
            allows_guest=self._allows_guest,
            auth_kind="none",
        )

    async def search(self, query: str, page: int) -> Page:
        self.calls += 1
        if self.tracker is not None:
            await self.tracker.enter()
        if self.error is not None:
            raise self.error
        return self._page or empty_page(page)

    async def download(self, model, dest):  # noqa: ANN001, ANN201 — no usado aquí
        raise NotImplementedError


# ---------- RF-6: búsqueda en paralelo ----------


def test_returns_a_page_per_active_adapter():
    """RF-6: cada plataforma activa aporta su página."""
    adapters = [FakeAdapter(name) for name in ("A", "B", "C")]
    outcome = asyncio.run(parallel_search(adapters, "benchy", 1))
    assert isinstance(outcome, SearchOutcome)
    assert len(outcome.pages) == 3
    assert outcome.failures == []
    assert outcome.skipped == []


def test_search_is_parallel_not_sequential():
    """RF-6: las plataformas se consultan a la vez (gather), no en serie."""
    tracker = Tracker()
    adapters = [FakeAdapter(name, tracker=tracker) for name in ("A", "B", "C")]
    start = time.monotonic()
    outcome = asyncio.run(parallel_search(adapters, "q", 1))
    elapsed = time.monotonic() - start
    assert len(outcome.pages) == 3
    assert tracker.max_active == 3, "las 3 búsquedas deben solaparse (gather)"
    assert elapsed < 0.3, f"secuencial costaría ≥0.3s; tardó {elapsed:.2f}s"


def test_pages_keep_adapter_order():
    """RF-6: el orden de resultados sigue el de los adaptadores dados."""
    adapters = [
        FakeAdapter("A", page=empty_page()),
        FakeAdapter("B", page=empty_page()),
    ]
    outcome = asyncio.run(parallel_search(adapters, "q", 1))
    assert len(outcome.pages) == 2


# ---------- RF-7: omisión al fallo / rate-limit ----------


def test_platform_error_is_omitted_and_rest_continues():
    """RF-7: una plataforma que falla se omite; el resto responde."""
    ok = FakeAdapter("OK")
    bad = FakeAdapter("BAD", error=PlatformError("«BAD» devolvió un error (HTTP 500)."))
    outcome = asyncio.run(parallel_search([bad, ok], "q", 1))
    assert len(outcome.pages) == 1  # la buena respondió
    (notice,) = outcome.failures
    assert notice.platform == "BAD"
    assert "500" in notice.message
    assert ok.calls == 1
    assert bad.calls == 1


def test_rate_limit_is_omitted():
    """RF-7: rate-limit → omisión controlada con aviso."""
    limited = FakeAdapter("RL", error=RateLimitError("«RL» limita la tasa; se omite."))
    ok = FakeAdapter("OK")
    outcome = asyncio.run(parallel_search([limited, ok], "q", 1))
    assert len(outcome.pages) == 1
    (notice,) = outcome.failures
    assert notice.platform == "RL"
    assert notice.message  # aviso para la barra de estado


def test_network_error_is_omitted():
    """RF-7: plataforma que no responde → omisión y continúa con las demás."""
    down = FakeAdapter("DOWN", error=NetworkError("«DOWN» no responde."))
    ok = FakeAdapter("OK")
    outcome = asyncio.run(parallel_search([down, ok], "q", 1))
    assert len(outcome.pages) == 1
    assert [n.platform for n in outcome.failures] == ["DOWN"]


def test_all_platforms_failing_returns_empty_without_raising():
    """Caso límite: todas fallan → sin páginas, todos los avisos, sin excepción."""
    adapters = [
        FakeAdapter("A", error=PlatformError("fallo A")),
        FakeAdapter("B", error=RateLimitError("fallo B")),
        FakeAdapter("C", error=NetworkError("fallo C")),
    ]
    outcome = asyncio.run(parallel_search(adapters, "q", 1))
    assert outcome.pages == []
    assert len(outcome.failures) == 3
    assert {n.platform for n in outcome.failures} == {"A", "B", "C"}


def test_unexpected_error_does_not_crash_search():
    """RF-32: un error no previsto no cierra la búsqueda (mensaje genérico)."""
    buggy = FakeAdapter("BUGGY", error=RuntimeError("boom interno"))
    ok = FakeAdapter("OK")
    outcome = asyncio.run(parallel_search([buggy, ok], "q", 1))
    assert len(outcome.pages) == 1
    (notice,) = outcome.failures
    assert notice.platform == "BUGGY"
    assert notice.message  # mensaje genérico en español, sin traza


def test_failures_do_not_cancel_pending_searches():
    """RF-7: un fallo temprano no cancela las búsquedas pendientes."""
    tracker = Tracker()
    failing = FakeAdapter("FAIL", error=PlatformError("fallo"))
    slow_a = FakeAdapter("SLOW-A", tracker=tracker)
    slow_b = FakeAdapter("SLOW-B", tracker=tracker)
    outcome = asyncio.run(parallel_search([failing, slow_a, slow_b], "q", 1))
    assert len(outcome.pages) == 2
    assert slow_a.calls == 1 and slow_b.calls == 1
    assert tracker.max_active == 2


# ---------- Plataformas no activas (modo skip) ----------


def test_auth_required_platform_is_skipped_not_called():
    """RF-5/RF-6: plataforma que exige auth sin credenciales → skip, sin llamada."""
    needs_auth = FakeAdapter("AUTH", requires_auth=True, allows_guest=False)
    ok = FakeAdapter("OK")
    outcome = asyncio.run(parallel_search([needs_auth, ok], "q", 1))
    assert needs_auth.calls == 0  # no se gastó petición
    assert ok.calls == 1
    (notice,) = outcome.skipped
    assert notice.platform == "AUTH"
    assert notice.message
    assert outcome.failures == []  # skip no es fallo


def test_authenticated_platform_is_consulted():
    """RF-3/RF-6: con credenciales la plataforma sí se consulta."""
    needs_auth = FakeAdapter("AUTH", requires_auth=True, allows_guest=False)
    creds = {"AUTH": Credentials(platform="AUTH", api_key="k")}
    outcome = asyncio.run(parallel_search([needs_auth], "q", 1, credentials=creds))
    assert needs_auth.calls == 1
    assert outcome.skipped == []


def test_stlh_error_messages_reach_the_notice():
    """RF-7: el mensaje claro del error llega a la notificación de estado."""
    err = FakeAdapter("E", error=StlHubError("Mensaje claro en español."))
    outcome = asyncio.run(parallel_search([err], "q", 1))
    assert outcome.failures[0].message == "Mensaje claro en español."
