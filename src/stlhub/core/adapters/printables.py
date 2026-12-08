# src/stlhub/core/adapters/printables.py — adaptador invitado Printables (T6)
# Revalidación: búsqueda real vía GraphQL `searchPrints2` (POST /graphql/),
# con offset por página y totalCount; medido en vivo en la revalidación.
# T23 (M10): descarga real vía `print(id){stls}` + `getDownloadLink` (sondado
# en vivo: funciona sin credenciales) porque la búsqueda solo expone la página.
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from stlhub.core.adapters.base import (
    PAGE_SIZE,
    AuthRejectedError,
    AuthRequiredError,
    HttpGuestAdapter,
    RequestSpec,
    has_credentials,
)
from stlhub.core.errors import DownloadError, PlatformError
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

    # -- descarga real (T23): resolver el fichero y descargarlo (RF-15) --

    _STLS_QUERY = (
        "query ModelFiles($id: ID!) { model: print(id: $id) { "
        "stls { id name } } }"
    )
    _LINK_MUTATION = (
        "mutation GetDownloadLink($printId: ID!, $source: DownloadSourceEnum!, "
        "$files: [DownloadFileInput!]) { getDownloadLink(printId: $printId, "
        "source: $source, files: $files) { ok errors { field messages } "
        "output { ttl files { id link ttl fileType } } } }"
    )

    async def download(
        self,
        model: Model3D,
        dest: Path,
        *,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """Descarga el fichero real (la búsqueda solo da la página del modelo).

        Flujo medido en vivo (sondas 27–32): `print(id){stls}` →
        `getDownloadLink(source: model_detail)` → GET del enlace firmado.
        La guardia de URL directa y la validación de extensión viven en el
        helper compartido `download_resolving` (T25/C3).
        """
        return await self.download_resolving(
            model, dest, self._resolve_download_link, on_progress=on_progress
        )

    async def _resolve_download_link(self, model: Model3D) -> str:
        """Enlace directo al STL del modelo o un error honesto (RF-32)."""
        print_id = model.id.split(":", 1)[-1]
        listed = await self._gql(
            RequestSpec(
                method="POST",
                url=f"{self.base_url}{self.search_path}",
                json_body={"query": self._STLS_QUERY, "variables": {"id": print_id}},
            ),
            "los archivos del modelo",
        )
        model_data = listed.get("data")
        model_data = model_data.get("model") if isinstance(model_data, dict) else None
        stls = model_data.get("stls") if isinstance(model_data, dict) else None
        if not isinstance(stls, list) or not stls:
            raise DownloadError(
                f"«{self.platform_name}» no expone archivos STL para este modelo."
            )
        first = stls[0] if isinstance(stls[0], dict) else {}
        file_id = str(first.get("id") or "")
        if not file_id:
            raise DownloadError(
                f"«{self.platform_name}» devolvió un archivo sin identificador."
            )
        linked = await self._gql(
            RequestSpec(
                method="POST",
                url=f"{self.base_url}{self.search_path}",
                json_body={
                    "query": self._LINK_MUTATION,
                    "variables": {
                        "printId": print_id,
                        "source": "model_detail",
                        "files": [{"ids": [file_id], "fileType": "stl"}],
                    },
                },
            ),
            "el enlace de descarga",
        )
        data = linked.get("data")
        mutation = data.get("getDownloadLink") if isinstance(data, dict) else None
        output = mutation.get("output") if isinstance(mutation, dict) else None
        files = output.get("files") if isinstance(output, dict) else None
        first_file = files[0] if isinstance(files, list) and files else None
        link = first_file.get("link") if isinstance(first_file, dict) else None
        if not link:
            raise PlatformError(
                f"«{self.platform_name}» no pudo generar el enlace de descarga."
            )
        return str(link)

    async def _gql(self, spec: RequestSpec, what: str) -> dict[str, Any]:
        """GraphQL de descarga con honestidad de estado (RF-5/RF-24/RF-32)."""
        resp = await self._send(spec)
        if resp.status_code in (401, 403):
            if has_credentials(self.credentials):
                raise AuthRejectedError(
                    f"Credenciales rechazadas por «{self.platform_name}» "
                    f"(HTTP {resp.status_code})."
                )
            raise AuthRequiredError(
                f"«{self.platform_name}» requiere credenciales para descargar "
                f"(HTTP {resp.status_code}); configúralas en la Bóveda."
            )
        if resp.status_code >= 400:
            raise PlatformError(
                f"«{self.platform_name}» devolvió un error (HTTP {resp.status_code})."
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise PlatformError(
                f"«{self.platform_name}» devolvió una respuesta ilegible."
            ) from exc
        if not isinstance(data, dict):
            raise PlatformError(
                f"«{self.platform_name}» devolvió una respuesta ilegible."
            )
        if data.get("errors"):
            raise PlatformError(
                f"«{self.platform_name}» rechazó la consulta de {what}."
            )
        return data
