# src/stlhub/core/adapters/makerworld.py — adaptador MakerWorld, invitado con límite (T7)
# Revalidación: los resultados de búsqueda están server-side en el HTML
# (<script id="__NEXT_DATA__"> → props.pageProps.designs + total), con los
# parámetros keyword + offset medidos en vivo.
# T28 (C3): descarga real RF-35 — endpoint medido de descarga con headers
# X-BBL-*; el enlace real (`url` del body) se resuelve en `download()` vía el
# helper compartido `download_resolving` (T25), que valida la extensión RF-36.
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.errors import DownloadError, NetworkError, PlatformError
from stlhub.core.models import Model3D, PlatformCapability

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_RESULTS_PER_PAGE = 20  # diseños por página medidos en vivo

# Cabeceras medidas en vivo contra el endpoint de descarga (plan §2, sonda T24)
_DOWNLOAD_HEADERS = {
    "X-BBL-Client-Type": "web",
    "X-BBL-Client-Version": "00.00.00.01",
    "X-BBL-App-Source": "makerworld",
    "X-BBL-Client-Name": "MakerWorld",
}


class MakerWorldAdapter(HttpGuestAdapter):
    """MakerWorld: invitado con límite ≈5, auth recomendada (RF-4)."""

    platform_slug = "makerworld"
    platform_name = "MakerWorld"
    base_url = "https://makerworld.com"
    search_path = "/en/search/models"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="token",
        )

    def search_spec(self, query: str, page: int) -> RequestSpec:
        offset = (page - 1) * _RESULTS_PER_PAGE
        return RequestSpec(
            method="GET",
            url=f"{self.base_url}{self.search_path}",
            params={"keyword": query, "offset": str(offset)},
        )

    def parse_search(
        self, resp: Any
    ) -> tuple[list[dict[str, Any]], int | None]:
        match = _NEXT_DATA_RE.search(resp.text)
        if match is None:
            raise PlatformError(
                f"«{self.platform_name}» devolvió una respuesta ilegible."
            )
        try:
            page_props = json.loads(match.group(1))["props"]["pageProps"]
            designs = list(page_props.get("designs") or [])
            total = page_props.get("total")
        except (ValueError, KeyError, TypeError) as exc:
            raise PlatformError(
                f"«{self.platform_name}» devolvió una respuesta ilegible."
            ) from exc
        return designs, int(total) if isinstance(total, (int, float)) else None

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        # La vía real es el HTML (__NEXT_DATA__); este camino queda por si la
        # fuente algún día devuelve JSON con la misma forma.
        return list(data.get("designs") or [])

    def extract_total(self, data: dict[str, Any]) -> int | None:
        total = data.get("total")
        return int(total) if isinstance(total, (int, float)) else None

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        creator = raw.get("designCreator") or {}
        # RF-43 (C5): patrón VERIFICADO en vivo (T46, 2026-12-05) — 200 con la
        # ficha en `…/en/models/{id}-{slug}`; sin `slug` → None (nunca inventar).
        slug = raw.get("slug") or ""
        page_url = (
            f"https://www.makerworld.com/en/models/{raw['id']}-{slug}" if slug else None
        )
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["title"],
            author=creator["name"],
            platform=self.platform_name,
            thumbnail=raw.get("cover"),
            # T28 (RF-35, plan §4): endpoint MEDIDO de descarga; el enlace real
            # (`url` del body) se resuelve en `download()` con los headers X-BBL-*
            download_url=(
                f"{self.base_url}/api/v1/design-service/design/{raw['id']}/model"
            ),
            page_url=page_url,
            license=raw.get("license"),
            formats=["stl"],
            published_at=raw.get("createTime"),
            download_count=raw.get("downloadCount"),
        )

    # -- descarga real (C3/T28: RF-35, RF-36)
    async def download(
        self,
        model: Model3D,
        dest: Path,
        *,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """RF-35: resuelve el enlace real en el endpoint y descarga (RF-15).

        La URL del modelo es el endpoint `…/model` (sin extensión): el helper
        compartido la pasa por `_resolve_download_link`, valida la extensión
        del resultado (RF-36) y solo entonces escribe en `dest`.
        """
        return await self.download_resolving(
            model, dest, self._resolve_download_link, on_progress=on_progress
        )

    async def _resolve_download_link(self, model: Model3D) -> str:
        """RF-35: `GET …/design/{id}/model?type=download` (headers X-BBL-*) → `url`.

        `[NECESITA ACLARACIÓN: shape del 200 de MakerWorld]`: el gate de
        invitado (403 `Please log in to download models.`, re-sondeado en vivo
        el 2026-11-19) impide verificarlo sin credenciales; el 200 se diseña
        según la especificación declarada `{url, name}` (inferida del JS).
        """
        try:
            resp = await self._send(
                RequestSpec(
                    "GET",
                    model.download_url,
                    params={"type": "download"},
                    headers=_DOWNLOAD_HEADERS,
                )
            )
        except (httpx.HTTPError, OSError) as exc:
            # las excepciones de curl_cffi descienden de OSError (RF-31/RF-32)
            raise NetworkError(
                f"«{self.platform_name}» no responde. "
                "No se pudo resolver el enlace de descarga.",
                detail=str(exc),
            ) from exc
        if resp.status_code == 403:
            # Gate medido en vivo (sondas T24/T28): «Please log in to download
            # models.» → motivo real traducido, sin el error crudo en inglés y
            # SIN reintento en bucle (la cola lo deja «Fallida» reintenable).
            raise DownloadError(
                f"«{self.platform_name}» no permite descargar sin iniciar "
                f"sesión (HTTP 403): la plataforma pide iniciar sesión para "
                "bajar este modelo. Puedes reintentar la descarga."
            )
        if resp.status_code >= 400:
            # RF-36: fallo honesto en español (demás errores del endpoint)
            raise DownloadError(
                f"«{self.platform_name}» no pudo resolver la descarga "
                f"(HTTP {resp.status_code}); reinténtalo más tarde."
            )
        try:
            data = resp.json()
        except ValueError:
            data = None
        url = data.get("url") if isinstance(data, dict) else None
        # sin `url` usable → el helper emite su mensaje honesto (RF-36)
        return url if isinstance(url, str) else ""
