# src/stlhub/core/adapters/makerworld.py — adaptador MakerWorld, invitado con límite (T7)
# Revalidación: los resultados de búsqueda están server-side en el HTML
# (<script id="__NEXT_DATA__"> → props.pageProps.designs + total), con los
# parámetros keyword + offset medidos en vivo.
import json
import re
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.errors import PlatformError
from stlhub.core.models import Model3D, PlatformCapability

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_RESULTS_PER_PAGE = 20  # diseños por página medidos en vivo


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
            # RF-8: enlace normalizado del fichero (endpoint MEDIDO `…/model`).
            download_url=(
                f"{self.base_url}/api/v1/design-service/design/{raw['id']}/model"
            ),
            page_url=page_url,
            license=raw.get("license"),
            formats=["stl"],
            published_at=raw.get("createTime"),
            download_count=raw.get("downloadCount"),
        )

