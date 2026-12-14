# src/stlhub/core/config.py — rutas, ajustes y platformdirs (spec 001)
# RF-13 (caché de miniaturas en platformdirs con límite configurable).
import json
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir
from pydantic import BaseModel, Field

from stlhub.core.errors import ConfigError
from stlhub.core.printing_cost import PrintCostInputs

APP_NAME = "stlhub"
DEFAULT_CACHE_LIMIT_BYTES = 100 * 1024 * 1024  # 100 MiB (RF-13, configurable)
DEFAULT_PAGE_SIZE = 24  # RF-9


class AppConfig(BaseModel):
    """Ajustes persistibles por el usuario (RF-13)."""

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


def save_config(config: AppConfig) -> Path:
    """Persiste los ajustes como JSON (sin secretos) y devuelve su ruta."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_config() -> AppConfig:
    """Carga los ajustes; si no existen usa valores por defecto.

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
