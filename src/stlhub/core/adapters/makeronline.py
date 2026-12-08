# src/stlhub/core/adapters/makeronline.py — adaptador MakerOnline, mejor esfuerzo (T7)
# Revalidación: su endpoint real /api/search/model responde SIEMPRE 200 con un
# código de error (servidor roto, medido) → se avisa con error claro.
from typing import Any

from stlhub.core.adapters.base import HttpGuestAdapter, RequestSpec
from stlhub.core.errors import PlatformError
from stlhub.core.models import Model3D, PlatformCapability


class MakerOnlineAdapter(HttpGuestAdapter):
    """MakerOnline: mejor esfuerzo, confianza baja (RF-4)."""

    platform_slug = "makeronline"
    platform_name = "MakerOnline"
    base_url = "https://makeronline.com"
    search_path = "/api/search/model"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    def search_spec(self, query: str, page: int) -> RequestSpec:
        return RequestSpec(
            method="POST",
            url=f"{self.base_url}{self.search_path}",
            json_body={
                "printType": 0,
                "keyword": query,
                "page": page,
                "pageSize": 24,
            },
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        code = data.get("code")
        if code not in (None, 0, 200, "0", "200"):
            # 200 con código de error ≠ «sin resultados» (honestidad)
            raise PlatformError(
                f"«{self.platform_name}» devolvió un error interno del "
                "servidor; se omite de la búsqueda."
            )
        payload = data.get("data")
        if isinstance(payload, dict) and payload.get("results"):
            return list(payload["results"])
        return list(data.get("results") or [])

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["title"],
            author=raw["author"],
            platform=self.platform_name,
            thumbnail=raw.get("thumbnail"),
            download_url=raw["url"],
            license=raw.get("license"),
            formats=list(raw.get("formats") or ["stl"]),
            published_at=raw.get("date"),
            download_count=raw.get("downloads"),
        )
