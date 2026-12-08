# src/stlhub/core/adapters/cults3d.py — adaptador Cults3D, requiere auth (T7)
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter
from stlhub.core.models import Model3D, PlatformCapability


class Cults3DAdapter(HttpGuestAdapter):
    """Cults3D: requiere API key (RF-5 auto-omite sin credenciales)."""

    platform_slug = "cults3d"
    platform_name = "Cults3D"
    base_url = "https://cults3d.com"
    search_path = "/api/v1/objects/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=True,
            allows_guest=False,
            auth_kind="api_key",
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("objects") or [])

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        author = raw.get("author") or {}
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["title"],
            author=author["username"],
            platform=self.platform_name,
            thumbnail=raw.get("image_url"),
            download_url=raw["download_url"],
            license=raw.get("license"),
            formats=list(raw.get("formats") or ["stl"]),
            published_at=raw.get("created_at"),
            download_count=raw.get("download_count"),
        )
