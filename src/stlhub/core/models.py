# src/stlhub/core/models.py — contratos Pydantic (spec 001, RF-8 / RF-9)
# Código en inglés; documentos en español (constitución nº 6).
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class PlatformCapability(BaseModel):
    """Capacidad declarada por adaptador (RF-2)."""

    platform: str
    requires_auth: bool
    allows_guest: bool
    auth_kind: Literal["none", "api_key", "token", "password"]


class Model3D(BaseModel):
    """Resultado normalizado único de cualquier plataforma (RF-8)."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    platform: str = Field(min_length=1)
    thumbnail: str | None = None
    download_url: str = Field(min_length=1)
    page_url: str | None = None  # RF-43 (C5): página pública; None si la desconoce
    license: str | None = None
    formats: list[str] = Field(min_length=1)
    published_at: datetime | None = None
    download_count: int | None = None


class Page(BaseModel):
    """Página unificada paginada en cliente, p. ej. 24 por página (RF-9)."""

    items: list[Model3D]
    page: int = Field(ge=1)
    page_size: int = Field(gt=0)
    total: int | None = None
    has_next: bool


class Credentials(BaseModel):
    """Credenciales por plataforma: solo en vault/keyring, nunca en claro (RF-21)."""

    platform: str = Field(min_length=1)
    api_key: str | None = None
    token: str | None = None
    username: str | None = None
    password: str | None = None


class DownloadTask(BaseModel):
    """Tarea de cola de descargas (RF-14, RF-15, RF-18, RF-20)."""

    id: str = Field(min_length=1)
    model: Model3D
    status: Literal["queued", "running", "done", "failed"]
    progress: float = Field(ge=0.0, le=1.0)
    path: str | None = None
    error: str | None = None
