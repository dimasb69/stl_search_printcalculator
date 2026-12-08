# src/stlhub/core/search.py — búsqueda paralela con omisión al fallo (spec 001)
# RF-6: consulta en paralelo las plataformas activas (asyncio.gather).
# RF-7: SI una plataforma falla o limita la tasa, ENTONCES se omite y se
#       continúa con las demás, notificando en la barra de estado.
import asyncio
from collections.abc import Collection, Mapping, Sequence

from pydantic import BaseModel

from stlhub.core.adapters.base import PAGE_SIZE, BaseRepositoryAdapter, select_mode
from stlhub.core.errors import StlHubError, to_user_message
from stlhub.core.models import Credentials, Model3D, Page


class Notice(BaseModel):
    """Aviso para la barra de estado (RF-5, RF-7)."""

    platform: str
    message: str


class SearchOutcome(BaseModel):
    """Resultado de una búsqueda: páginas buenas + avisos de omisión/fallo."""

    pages: list[Page] = []
    skipped: list[Notice] = []  # auto-omitidas por falta de credenciales (RF-5)
    failures: list[Notice] = []  # omitidas por fallo/rate-limit (RF-7)


# ---------- RF-8 / RF-9: fusión + paginación en cliente ----------
# Orden de fusión: ESTABLE por plataforma (orden de los adaptadores dados y
# orden interno de cada página), decisión acordada en la fase de implementación.

NO_RESULTS_MESSAGE = "Sin resultados para «{query}»."


def merge_items(pages: Sequence[Page]) -> list[Model3D]:
    """Fusiona las páginas de todas las plataformas en una única lista (RF-8).

    Los items ya vienen normalizados a `Model3D` por cada adaptador (RF-8);
    el orden es estable: plataforma a plataforma, sin reordenar dentro (RF-9).
    """
    merged: list[Model3D] = []
    for single in pages:
        merged.extend(single.items)
    return merged


def paginate(items: Sequence[Model3D], page: int, page_size: int = PAGE_SIZE) -> Page:
    """Paginación en cliente sobre la lista fusionada (RF-9), 24 por página."""
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    window = list(items[start:end])
    return Page(
        items=window,
        page=page,
        page_size=page_size,
        total=total,
        has_next=end < total,
    )


def unified_page(
    pages: Sequence[Page],
    page: int,
    page_size: int = PAGE_SIZE,
    active: Collection[str] | None = None,
) -> Page:
    """De páginas por plataforma a UNA página unificada (RF-8 + RF-9).

    `active` filtra por plataforma activa ANTES de paginar (RF-10);
    `None` = sin filtro.
    """
    merged = filter_by_platform(merge_items(pages), active)
    return paginate(merged, page, page_size)


# ---------- RF-10: filtro por plataforma activa ----------


def filter_by_platform(
    items: Sequence[Model3D], active: Collection[str] | None
) -> list[Model3D]:
    """Filtra los resultados por plataforma activa (RF-10).

    - `None` → sin filtro (todas pasan).
    - colección vacía → ninguna plataforma activa → lista vacía.
    - comparación exacta de nombre (nombres oficiales de `Model3D.platform`).
    """
    if active is None:
        return list(items)
    active_set = set(active)
    return [m for m in items if m.platform in active_set]


def no_results_message(query: str, item_count: int) -> str | None:
    """RF-11: SI la búsqueda no devuelve resultados, ENTONCES mensaje claro."""
    if item_count > 0:
        return None
    return NO_RESULTS_MESSAGE.format(query=query)


async def _run_one(
    adapter: BaseRepositoryAdapter,
    query: str,
    page: int,
    credentials: Credentials | None,
) -> tuple[str, Page | Notice]:
    """Ejecuta UNA plataforma: ok | skipped | failed. Nunca propaga el fallo."""
    platform = adapter.capability.platform
    if select_mode(adapter.capability, credentials) == "skip":
        message = adapter.skip_message() or f"«{platform}» se omite de la búsqueda."
        return "skipped", Notice(platform=platform, message=message)
    try:
        result = await adapter.search(query, page)
    except StlHubError as exc:
        return "failed", Notice(platform=platform, message=exc.user_message)
    except Exception as exc:  # RF-32: un fallo inesperado no cierra la búsqueda
        return "failed", Notice(platform=platform, message=to_user_message(exc))
    return "ok", result


async def parallel_search(
    adapters: Sequence[BaseRepositoryAdapter],
    query: str,
    page: int,
    credentials: Mapping[str, Credentials | None] | None = None,
) -> SearchOutcome:
    """Consulta TODAS las plataformas activas en paralelo (RF-6).

    - Modo skip (sin credenciales en plataforma obligatoria) → sin petición (RF-5).
    - Fallo o rate-limit de UNA plataforma → se omite, el resto continúa (RF-7).
    - Los errores inesperados también se capturan (RF-32), con mensaje genérico.
    """
    credentials = credentials or {}
    runs = [
        _run_one(adapter, query, page, credentials.get(adapter.capability.platform))
        for adapter in adapters
    ]
    results = await asyncio.gather(*runs)  # paralelo; ningún fallo lo cancela

    outcome = SearchOutcome()
    for kind, payload in results:
        if kind == "ok":
            assert isinstance(payload, Page)
            outcome.pages.append(payload)
        else:
            assert isinstance(payload, Notice)
            (outcome.skipped if kind == "skipped" else outcome.failures).append(payload)
    return outcome
