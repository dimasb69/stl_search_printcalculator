# src/stlhub/core/adapters/base.py — BaseRepositoryAdapter + selección de modo
# RF-1 (tres modos), RF-2 (capacidad declarada), RF-3 (autenticado),
# RF-4 (invitado), RF-5 (auto-omisión + notificación).
# T25 (C3): `RequestSpec` con `headers`/`follow` aditivos y el helper
#           `download_resolving` (RF-35 resolución de enlace real, RF-36
#           guardia honesta de extensión) compartido por los adaptadores.
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any, Literal, NamedTuple
from urllib.parse import urlparse

import httpx
from curl_cffi import requests as creq
from pydantic import ValidationError

from stlhub.core.errors import (
    AuthRejectedError,
    AuthRequiredError,
    DownloadError,
    NetworkError,
    PlatformError,
)
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability

Mode = Literal["authenticated", "guest", "skip"]
MODES: tuple[Mode, ...] = ("authenticated", "guest", "skip")

_SECRET_FIELDS = ("api_key", "token", "username", "password")
PAGE_SIZE = 24  # RF-9


class RequestSpec(NamedTuple):
    """Descripción de la petición que emite un adaptador.

    `headers` y `follow` son aditivos (C3/T25): todos los constructores
    existentes de 2..4 argumentos siguen funcionando sin cambios.
    """

    method: str
    url: str
    params: dict[str, Any] | None = None
    json_body: dict[str, Any] | None = None
    headers: dict[str, str] | None = None  # cabeceras extra de la plataforma
    follow: bool = True  # ¿seguir redirecciones automáticamente?


def has_credentials(credentials: Credentials | None) -> bool:
    """¿Hay credenciales reales para la plataforma? (RF-3)"""
    if credentials is None:
        return False
    return any(getattr(credentials, field) for field in _SECRET_FIELDS)


def select_mode(capability: PlatformCapability, credentials: Credentials | None) -> Mode:
    """Elige el modo según capacidad declarada y credenciales (RF-2..RF-5).

    1. Si hay credenciales → autenticado (RF-3).
    2. Si no hay y `allows_guest` → invitado (RF-4).
    3. Si no hay y `requires_auth` → auto-omisión sin error (RF-5).
    """
    if has_credentials(credentials):
        return "authenticated"
    if capability.allows_guest:
        return "guest"
    return "skip"


def skip_message(capability: PlatformCapability) -> str | None:
    """Aviso para la barra de estado cuando la plataforma se auto-omite (RF-5)."""
    if capability.allows_guest or not capability.requires_auth:
        return None  # no se omite → sin aviso
    return (
        f"«{capability.platform}» requiere iniciar sesión; "
        "se omite de la búsqueda (configura sus credenciales en la Bóveda)."
    )


class BaseRepositoryAdapter(ABC):
    """Contrato de todo adaptador de repositorio (RF-1, RF-2)."""

    @property
    @abstractmethod
    def capability(self) -> PlatformCapability:
        """Capacidad declarada: requiere-auth / permite-invitado (RF-2)."""

    @abstractmethod
    async def search(self, query: str, page: int) -> Page:
        """Busca en la plataforma y devuelve una página normalizada (RF-8)."""

    @abstractmethod
    async def download(
        self,
        model: Model3D,
        dest: Path,
        *,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """Descarga el modelo a `dest` y devuelve la ruta final.

        `on_progress(fraction)` informa el avance 0.0..1.0 (RF-15) mientras se
        recorren los trozos; es opcional para no romper implementaciones viejas.
        """

    def select_mode(self, credentials: Credentials | None) -> Mode:
        """Modo de operación de ESTE adaptador (RF-1..RF-5)."""
        return select_mode(self.capability, credentials)

    def skip_message(self) -> str | None:
        """Aviso de auto-omisión de ESTE adaptador (RF-5).

        Solo avisa si ESTA instancia se omitiría de verdad (sin credenciales).
        """
        if self.select_mode(getattr(self, "credentials", None)) == "skip":
            return skip_message(self.capability)
        return None


class HttpGuestAdapter(BaseRepositoryAdapter, ABC):
    """Adaptador HTTP asíncrono reutilizable para plataformas invitado (T6).

    Sin red en tests: inyectar `transport` (p. ej. `httpx.MockTransport`).
    TLS verificado siempre (security.md nº 4): se usa el `verify` por defecto.
    """

    platform_slug: str
    platform_name: str
    base_url: str
    search_path: str

    def __init__(
        self,
        credentials: Credentials | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.credentials = credentials
        self._transport = transport

    # -- cabeceras de auth (RF-3 modo autenticado / RF-4 invitado sin credenciales)
    def _headers(self) -> dict[str, str]:
        if not has_credentials(self.credentials):
            return {}
        assert self.credentials is not None
        if self.credentials.token:
            return {"Authorization": f"Bearer {self.credentials.token}"}
        if self.credentials.api_key:
            return {"X-API-Key": self.credentials.api_key}
        return {}

    def _client(self, timeout: float = 15.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            transport=self._transport,
            timeout=timeout,
            follow_redirects=True,
        )

    # -- contrato por plataforma
    @abstractmethod
    def extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extrae la lista de resultados del JSON de la plataforma."""

    @abstractmethod
    def parse_item(self, raw: dict[str, Any]) -> Model3D:
        """Normaliza un resultado crudo a Model3D (RF-8)."""

    def extract_total(self, data: dict[str, Any]) -> int | None:
        """Total de resultados si la fuente lo informa (None si no lo hace)."""
        return None

    def search_spec(self, query: str, page: int) -> RequestSpec:
        """Petición por defecto (GET con q/page); cada plataforma la sobrescribe."""
        return RequestSpec(
            method="GET",
            url=f"{self.base_url}{self.search_path}",
            params={"q": query, "page": str(page)},
        )

    def parse_search(
        self, resp: httpx.Response | creq.Response
    ) -> tuple[list[dict[str, Any]], int | None]:
        """Interpreta la respuesta de búsqueda → (items crudos, total o None)."""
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
            # Un error explícito (p. ej. GraphQL) NO es «sin resultados»
            raise PlatformError(
                f"«{self.platform_name}» rechazó la consulta de búsqueda."
            )
        return self.extract_items(data), self.extract_total(data)

    async def _send(self, spec: RequestSpec) -> httpx.Response | creq.Response:
        """Envía la petición: transporte inyectado (tests) o red real (RF-34).

        La red real usa `curl_cffi` con firma TLS de navegador: los sitios
        medidos bloquean con Cloudflare a `httpx` plano. `spec.headers` se
        añade a las de credenciales y `spec.follow` decide el seguimiento de
        redirecciones (T25/C3: MMF sigue el `302` a mano, `follow=False`).
        """
        headers = {**self._headers(), **(spec.headers or {})}
        if self._transport is not None:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=15.0,
                follow_redirects=spec.follow,
            ) as client:
                return await client.request(
                    spec.method,
                    spec.url,
                    params=spec.params,
                    json=spec.json_body,
                    headers=headers,
                )
        session = creq.AsyncSession(impersonate="chrome")
        try:
            return await session.request(
                spec.method,
                spec.url,
                params=spec.params,
                json=spec.json_body,
                headers=headers,
                timeout=20.0,
                allow_redirects=spec.follow,
            )
        finally:
            await session.close()

    # -- búsqueda (RF-6..RF-9 se componen en T8/T9; aquí la fuente individual)
    async def search(self, query: str, page: int) -> Page:
        spec = self.search_spec(query, page)
        try:
            resp = await self._send(spec)
        except (httpx.HTTPError, OSError) as exc:
            # las excepciones de curl_cffi descienden de OSError
            raise NetworkError(
                f"«{self.platform_name}» no responde. Se omite de la búsqueda.",
                detail=str(exc),
            ) from exc
        if resp.status_code in (401, 403):
            if has_credentials(self.credentials):
                # RF-24: se enviaron credenciales y fueron rechazadas
                raise AuthRejectedError(
                    f"Credenciales rechazadas por «{self.platform_name}» "
                    f"(HTTP {resp.status_code})."
                )
            # Honestidad: no se envió nada → faltan credenciales, no se rechazan
            raise AuthRequiredError(
                f"«{self.platform_name}» requiere credenciales para buscar "
                f"(HTTP {resp.status_code}); configúralas en la Bóveda."
            )
        if resp.status_code >= 400:
            raise PlatformError(
                f"«{self.platform_name}» devolvió un error (HTTP {resp.status_code})."
            )
        raw_items, total = self.parse_search(resp)

        items: list[Model3D] = []
        for raw in raw_items:
            try:
                items.append(self.parse_item(raw))
            except (ValidationError, KeyError, TypeError, ValueError):
                continue  # mejor esfuerzo: ítem inválido → se omite (RF-7/RF-32)
        if total is not None:
            has_next = bool(items) and page * len(items) < total
        else:
            has_next = len(items) >= PAGE_SIZE
        return Page(
            items=items,
            page=page,
            page_size=PAGE_SIZE,
            total=total,
            has_next=has_next,
        )

    # -- descarga en streaming (progreso → barra, RF-15)
    async def download(
        self,
        model: Model3D,
        dest: Path,
        *,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """Descarga directa de `model.download_url` (streaming, RF-15)."""
        return await self._download_streaming(model, dest, on_progress)

    async def _download_streaming(
        self,
        model: Model3D,
        dest: Path,
        on_progress: Callable[[float], None] | None,
    ) -> Path:
        """Cuerpo de descarga real (NO sobreescrito por las subclases).

        Los adaptadores que resuelven enlaces (Printables, MMF, MakerWorld)
        sobrescriben `download` para pasar por `download_resolving`; si este
        llamara a `self.download` entraría en recursión infinita.
        """
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if self._transport is not None:
            await self._download_httpx(model, dest, on_progress)  # tests (mock)
        else:
            await self._download_curl(model, dest, on_progress)  # red real (RF-34)
        return dest

    # -- resolución del enlace real (C3/T25: RF-35, RF-36)
    async def download_resolving(
        self,
        model: Model3D,
        dest: Path,
        resolver: Callable[[Model3D], Awaitable[str]],
        *,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """Descarga resolviendo primero el enlace real del fichero (RF-35).

        1. Si `model.download_url` ya apunta a un fichero permitido
           (`.stl`/`.3mf`/`.zip`) → se baja tal cual, sin resolver.
        2. Si no (URL de página) → `resolver(model)` obtiene el enlace real.
        3. Enlace vacío o con extensión no permitida → `DownloadError` honesto
           en español (RF-36); nunca se escribe un HTML como malla.
        4. Enlace válido → se descarga con `model_copy(download_url=link)`.

        `resolver` es el método por plataforma (p. ej. Printables
        `getDownloadLink`); sus errores se propagan sin restos en disco.
        """
        # Import perezoso: `core.download` importa a los adaptadores (ciclo).
        from stlhub.core.download import ALLOWED_EXTENSIONS

        suffix = Path(urlparse(model.download_url).path).suffix.lower()
        if suffix in ALLOWED_EXTENSIONS:
            return await self._download_streaming(model, dest, on_progress)

        link = str(await resolver(model) or "")
        link_suffix = Path(urlparse(link).path).suffix.lower()
        if not link:
            raise DownloadError(
                f"«{self.platform_name}» no pudo resolver un enlace de "
                "descarga para este modelo."
            )
        if not link_suffix:
            raise DownloadError(
                f"«{self.platform_name}» devolvió un enlace sin extensión "
                "descargable; solo se admiten .stl, .3mf y .zip."
            )
        if link_suffix not in ALLOWED_EXTENSIONS:
            raise DownloadError(
                f"«{self.platform_name}» devolvió un enlace con formato no "
                f"soportado ({link_suffix}); solo se admiten .stl, .3mf y .zip."
            )
        resolved = model.model_copy(update={"download_url": link})
        return await self._download_streaming(resolved, dest, on_progress)

    def _raise_for_download_status(self, status_code: int) -> None:
        """Clasifica un fallo HTTP del paso de descarga (T29: RF-36/RF-20).

        - `403`/`410`: enlace firmado caducado o denegado (plan §8) →
          `DownloadError` en español, reintenable (la cola lo deja «Fallida»);
          sin reintento en bucle, que decide el usuario.
        - resto `>=400`: la plataforma rechazó la descarga → `PlatformError`.
        """
        if status_code in (403, 410):
            raise DownloadError(
                f"«{self.platform_name}» no permitió bajar el fichero "
                f"(HTTP {status_code}): el enlace caducó o fue denegado. "
                "Reintenta la descarga."
            )
        if status_code >= 400:
            raise PlatformError(
                f"Descarga rechazada por «{self.platform_name}» "
                f"(HTTP {status_code})."
            )

    async def _download_httpx(
        self,
        model: Model3D,
        dest: Path,
        on_progress: Callable[[float], None] | None,
    ) -> None:
        try:
            async with self._client(timeout=60.0) as client:
                async with client.stream(
                    "GET", model.download_url, headers=self._headers()
                ) as resp:
                    self._raise_for_download_status(resp.status_code)
                    with dest.open("wb") as fh:
                        await self._drain(
                            resp.aiter_bytes(), resp.headers, fh, on_progress
                        )
        except httpx.HTTPError as exc:
            raise NetworkError(
                f"«{self.platform_name}» no responde. Descarga interrumpida.",
                detail=str(exc),
            ) from exc

    async def _download_curl(
        self,
        model: Model3D,
        dest: Path,
        on_progress: Callable[[float], None] | None,
    ) -> None:
        """Red real con firma TLS de navegador (los CDN bloquean a httpx)."""
        session = creq.AsyncSession(impersonate="chrome")
        try:
            async with session.stream(
                "GET",
                model.download_url,
                headers=self._headers(),
                timeout=60.0,
                allow_redirects=True,
            ) as resp:
                self._raise_for_download_status(resp.status_code)
                with dest.open("wb") as fh:
                    await self._drain(
                        resp.aiter_content(), resp.headers, fh, on_progress
                    )
        except OSError as exc:  # las excepciones de curl_cffi descienden de OSError
            raise NetworkError(
                f"«{self.platform_name}» no responde. Descarga interrumpida.",
                detail=str(exc),
            ) from exc
        finally:
            await session.close()

    @staticmethod
    async def _drain(
        chunks: AsyncIterator[bytes],
        headers: Any,
        fh: Any,
        on_progress: Callable[[float], None] | None,
    ) -> None:
        """Vuelca los trozos a `fh` informando el avance (RF-15).

        Con `Content-Length` el progreso es exacto; sin él, la barra solo
        llegará al 100 % al terminar (lo pone la cola).
        """
        try:
            total = int(headers.get("content-length") or 0)
        except (TypeError, ValueError):
            total = 0
        received = 0
        async for chunk in chunks:
            fh.write(chunk)
            received += len(chunk)
            if on_progress is not None and total > 0:
                on_progress(min(received / total, 1.0))
