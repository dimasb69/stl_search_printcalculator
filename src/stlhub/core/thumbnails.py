# src/stlhub/core/thumbnails.py — caché local de miniaturas (spec 001, T17)
# RF-13: miniaturas en el directorio de caché de `platformdirs` con límite de
#        tamaño configurable (AppConfig); la caché evita volver a descargar.
#        Solo reduce tráfico: NO habilita uso sin conexión.
# Núcleo sin Qt (constitución nº 3): descarga con `httpx` y disco.
from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import urlparse

import httpx

from stlhub.core.config import (
    DEFAULT_CACHE_LIMIT_BYTES,
    AppConfig,
    thumbnail_cache_dir,
)

_ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}


class ThumbnailCache:
    """Caché de miniaturas por URL con límite de tamaño y evicción LRU."""

    def __init__(self, directory: Path, max_bytes: int = DEFAULT_CACHE_LIMIT_BYTES) -> None:
        self.directory = Path(directory)
        self.max_bytes = max_bytes
        self.directory.mkdir(parents=True, exist_ok=True)

    @classmethod
    def default(cls, config: AppConfig | None = None) -> ThumbnailCache:
        """RF-13: caché en `platformdirs` con el límite de los ajustes."""
        config = config if config is not None else AppConfig()
        return cls(thumbnail_cache_dir(), config.thumbnail_cache_max_bytes)

    def path_for(self, url: str) -> Path:
        """Fichero estable por URL (hash sha256 + extensión de la URL)."""
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
        suffix = Path(urlparse(url).path).suffix.lower()
        if suffix not in _ALLOWED_SUFFIXES:
            suffix = ".img"
        return self.directory / f"{digest}{suffix}"

    def get(self, url: str) -> Path | None:
        """Devuelve la miniatura cacheada (marcándola como usada) o None."""
        path = self.path_for(url)
        if path.exists():
            path.touch()  # LRU: lo reciente se conserva más tiempo
            return path
        return None

    def put(self, url: str, data: bytes) -> Path:
        """Guarda la miniatura y aplica el límite de tamaño (RF-13)."""
        path = self.path_for(url)
        path.write_bytes(data)
        self._enforce_limit()
        return path

    def total_bytes(self) -> int:
        return sum(f.stat().st_size for f in self.directory.glob("*") if f.is_file())

    def _enforce_limit(self) -> None:
        """Elimina las entradas menos usadas hasta respetar `max_bytes`.

        Nunca borra el único fichero restante (mejor una miniatura grande
        que ninguna: el límite es un límite, no un requisito de vaciado).
        """
        files = sorted(
            (f for f in self.directory.glob("*") if f.is_file()),
            key=lambda f: (f.stat().st_mtime, f.name),
        )
        total = sum(f.stat().st_size for f in files)
        while total > self.max_bytes and len(files) > 1:
            oldest = files.pop(0)
            total -= oldest.stat().st_size
            oldest.unlink()


async def fetch_thumbnail(
    cache: ThumbnailCache, url: str, client: httpx.AsyncClient
) -> Path | None:
    """RF-13: sirve de caché o descarga UNA vez; errores → None (decorativa)."""
    cached = cache.get(url)
    if cached is not None:
        return cached
    try:
        response = await client.get(url, follow_redirects=True)
    except httpx.HTTPError:
        return None  # la miniatura no debe romper la vista (RF-32 en tarjetas)
    if response.status_code != 200:
        return None
    return cache.put(url, response.content)
