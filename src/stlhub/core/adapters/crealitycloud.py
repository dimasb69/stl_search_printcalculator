# src/stlhub/core/adapters/crealitycloud.py — adaptador Creality Cloud, requiere auth (T7)
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter
from stlhub.core.models import Model3D, PlatformCapability


class CrealityCloudAdapter(HttpGuestAdapter):
    """Creality Cloud: cuenta obligatoria (RF-5 auto-omite sin credenciales)."""

    platform_slug = "crealitycloud"
    platform_name = "Creality Cloud"
    base_url = "https://api.crealitycloud.com"
    search_path = "/api/v1/models/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=True,
            allows_guest=False,
            auth_kind="password",
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("data") or [])

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["name"],
            author=raw["creator"],
            platform=self.platform_name,
            thumbnail=raw.get("cover"),
            download_url=raw["fileUrl"],
            license=raw.get("licenseName"),
            formats=list(raw.get("exts") or ["stl"]),
            published_at=raw.get("updatedAt"),
            download_count=raw.get("downloadCount"),
        )
