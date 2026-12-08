# src/stlhub/core/adapters/thingiverse.py — adaptador Thingiverse autenticado (T6/T30)
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter
from stlhub.core.models import Model3D, PlatformCapability


class ThingiverseAdapter(HttpGuestAdapter):
    """Thingiverse con token de desarrollador obligatorio (RF-37 / RF-5).

    T30 (C3): la API exige token (`401 NO_TOKEN_PROVIDED` medido en vivo), así
    que la capacidad pasa a `requires_auth=True, allows_guest=False`: sin
    credenciales la plataforma se auto-omite (RF-5) sin gastar la petición.
    """

    platform_slug = "thingiverse"
    platform_name = "Thingiverse"
    base_url = "https://api.thingiverse.com"
    search_path = "/things/search"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=True,
            allows_guest=False,
            auth_kind="token",
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("hits") or [])

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        creator = raw.get("creator") or {}
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["name"],
            author=creator["name"],
            platform=self.platform_name,
            thumbnail=raw.get("thumbnail"),
            download_url=raw["downloadUrl"],
            license=raw.get("license"),
            formats=list(raw.get("formats") or ["stl"]),
            published_at=raw.get("createdAt"),
            download_count=raw.get("downloads"),
        )
