# src/stlhub/core/adapters/printables.py — adaptador invitado Printables (T6)
# Revalidación: búsqueda real vía GraphQL `searchPrints2` (POST /graphql/),
# con offset por página y totalCount; medido en vivo en la revalidación.
import json
from typing import Any

from stlhub.core.adapters.base import PAGE_SIZE, HttpGuestAdapter, RequestSpec
from stlhub.core.models import Model3D, PlatformCapability


class PrintablesAdapter(HttpGuestAdapter):
    """Printables en modo invitado con auth opcional por API key (RF-4 / RF-3)."""

    platform_slug = "printables"
    platform_name = "Printables"
    base_url = "https://api.printables.com"
    search_path = "/graphql/"

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self.platform_name,
            requires_auth=False,
            allows_guest=True,
            auth_kind="api_key",
        )

    def search_spec(self, query: str, page: int) -> RequestSpec:
        offset = (page - 1) * PAGE_SIZE
        gql_query = (
            "query { result: searchPrints2(query: "
            + json.dumps(query)
            + f", printType: print, limit: {PAGE_SIZE}, offset: {offset}, "
            "ordering: best_match) { totalCount items { id name slug "
            "downloadCount datePublished user { handle } image { filePath } } } }"
        )
        return RequestSpec(
            method="POST",
            url=f"{self.base_url}{self.search_path}",
            json_body={"query": gql_query},
        )

    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        result = data.get("data")
        result = result.get("result") if isinstance(result, dict) else None
        items = result.get("items") if isinstance(result, dict) else None
        return list(items or [])

    def extract_total(self, data: dict[str, Any]) -> int | None:
        result = data.get("data")
        result = result.get("result") if isinstance(result, dict) else None
        total = result.get("totalCount") if isinstance(result, dict) else None
        return int(total) if isinstance(total, (int, float)) else None

    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        user = raw.get("user") or {}
        image = raw.get("image") or {}
        slug = raw.get("slug") or ""
        file_path = image.get("filePath")
        # La búsqueda no expone el fichero: se enlaza la página del modelo
        page_url = f"https://www.printables.com/model/{raw['id']}-{slug}"
        return Model3D(
            id=f"{self.platform_slug}:{raw['id']}",
            title=raw["name"],
            author=user["handle"],
            platform=self.platform_name,
            thumbnail=(
                f"https://media.printables.com/{file_path}" if file_path else None
            ),
            download_url=page_url,
            page_url=page_url,  # RF-43 (C5): misma cadena por diseño (plan §6.2)
            license=None,  # el GraphQL de búsqueda no informa licencia
            formats=["stl"],
            published_at=raw.get("datePublished"),
            download_count=raw.get("downloadCount"),
        )

