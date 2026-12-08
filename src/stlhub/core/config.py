# src/stlhub/core/config.py — rutas, ajustes y platformdirs (spec 001)
# RF-13 (caché de miniaturas en platformdirs con límite configurable),
# RF-16 (raíz configurable + subestructura {Plataforma}/{Modelo}),
# RF-25 (elegir la ruta de descargas).
import json
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir
from pydantic import BaseModel, Field

from stlhub.core.errors import ConfigError
from stlhub.core.printing_cost import PrintCostInputs

APP_NAME = "stlhub"
DEFAULT_DOWNLOADS_ROOT = Path.home() / "Descargas"
DEFAULT_CACHE_LIMIT_BYTES = 100 * 1024 * 1024  # 100 MiB (RF-13, configurable)
DEFAULT_PAGE_SIZE = 24  # RF-9


class AppConfig(BaseModel):
    """Ajustes persistibles por el usuario (RF-13, RF-25)."""

    downloads_root: Path = Field(default_factory=lambda: DEFAULT_DOWNLOADS_ROOT)
    thumbnail_cache_max_bytes: int = Field(default=DEFAULT_CACHE_LIMIT_BYTES, gt=0)
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, gt=0)
    # RF-58/RF-59 (C6): valores de la calculadora de precios; campo ADITIVO,
    # un config.json antiguo sin esta clave sigue validando (retrocompatible).
    # Son números, no credenciales → RF-21 no aplica (JSON en claro).
    calculator: PrintCostInputs = Field(default_factory=PrintCostInputs)


def config_file() -> Path:
    """Fichero de ajustes en el directorio de configuración de platformdirs."""
    return Path(user_config_dir(APP_NAME)) / "config.json"


def thumbnail_cache_dir() -> Path:
    """Caché de miniaturas en el directorio de caché de platformdirs (RF-13)."""
    return Path(user_cache_dir(APP_NAME)) / "thumbnails"


def model_download_dir(config: AppConfig, platform: str, model: str) -> Path:
    """Ruta `/Descargas/{Plataforma}/{Modelo}/` con raíz configurable (RF-16)."""
    return config.downloads_root / platform / model


def save_config(config: AppConfig) -> Path:
    """Persiste los ajustes como JSON (sin secretos) y devuelve su ruta."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_config() -> AppConfig:
    """Carga los ajustes; si no existen usa valores por defecto (RF-25).

    SI el fichero está corrupto o ilegible, ENTONCES lanza ConfigError con
    mensaje claro (RF-32), sin arranque inesperado.
    """
    path = config_file()
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppConfig.model_validate(data)
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        raise ConfigError(
            "Fichero de ajustes corrupto o ilegible (config.json).",
            detail=str(exc),
        ) from exc
