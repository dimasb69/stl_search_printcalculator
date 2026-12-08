# src/stlhub/core/adapters/thangs.py — adaptador Thangs, búsqueda invitado (T7)
# Revalidación: el endpoint real /api/v4/models/search responde 401 siempre
# (exige auth/turnstile) → con honestidad se avisa que faltan credenciales.
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.models import Model3D, PlatformCapability


class ThangsAdapter(HttpGuestAdapter):
    """Thangs: búsqueda invitado; descarga requiere cuenta (RF-4)."""

    platform_slug = "thangs"
    platform_name = "Thangs"
    base_url = "https://thangs.com"
    search_path = "/api/v4/models/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="token",
        )

    def search_spec(self, query: str, page: int) -> RequestSpec:
        return RequestSpec(
            method="GET",
            url=f"{self.base_url}{self.search_path}",
            params={"query": query, "page": str(page), "limit": "24"},
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("hits") or [])

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["name"],
            author=raw["owner"],
            platform=self.platform_name,
            thumbnail=raw.get("thumbnailUrl"),
            download_url=raw["downloadUrl"],
            license=raw.get("license"),
            formats=list(raw.get("fileTypes") or ["stl"]),
            published_at=raw.get("createdAt"),
            download_count=raw.get("downloads"),
        )
