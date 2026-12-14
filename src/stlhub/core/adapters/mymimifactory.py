# src/stlhub/core/adapters/mymimifactory.py — adaptador invitado MyMiniFactory (T6)
# Revalidación: búsqueda real en https://www.myminifactory.com/api/search
# (objectResults + totalObjects, paginado con page), medido en vivo.
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.models import Model3D, PlatformCapability


class MyMiniFactoryAdapter(HttpGuestAdapter):
    """MyMiniFactory en modo invitado con auth opcional por API key (RF-4 / RF-3)."""

    platform_slug = "mymimifactory"
    platform_name = "MyMiniFactory"
    base_url = "https://www.myminifactory.com"
    search_path = "/api/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    def search_spec(self, query: str, page: int) -> RequestSpec:
        # Parámetros medidos en el search.js de la web: query/page/print
        # (con `q` el servidor ignora la consulta y devuelve todo sin filtrar)
        return RequestSpec(
            method="GET",
            url=f"{self.base_url}{self.search_path}",
            params={"query": query, "page": str(page), "print": "1"},
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("objectResults") or [])

    def extract_total(self, data: dict[str, Any]) -> int | None:
        total = data.get("totalObjects")
        return int(total) if isinstance(total, (int, float)) else None

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["name"],
            author=raw["user_username"],
            platform=self.platform_name,
            thumbnail=raw.get("obj_img"),
            # T26 (RF-35): enlace DIRECTO al fichero descargable. `obj_id` es el
            # id del fichero (string, medido en vivo) y NO el id del print; sin
            # extensión → RF-17 usa `formats` para el nombre del archivo.
            download_url=f"{self.base_url}/download/{raw['obj_id']}",
            # RF-43 (C5): el payload TRAE la página (medido 2026-12-05); prioridad
            # `url` → `absolute_url`. `download_url` sigue siendo el fichero (T26).
            page_url=raw.get("url") or raw.get("absolute_url"),
            license=None,  # /api/search no informa licencia
            formats=["stl"],
            published_at=raw.get("date_published"),
            download_count=None,  # la fuente no informa descargas
        )

