# tests/test_config.py — T4 (M1): rutas platformdirs y ajustes
# RF-13 (caché de miniaturas en platformdirs, límite configurable),
# RF-16 (raíz configurable + subestructura {Plataforma}/{Modelo}),
# RF-25 (elegir la ruta de descargas).
import json
from pathlib import Path

import pytest

from stlhub.core.config import (
    AppConfig,
    config_file,
    load_config,
    model_download_dir,
    save_config,
    thumbnail_cache_dir,
)


def test_default_downloads_root_is_descargas():
    """RF-16: raíz por defecto /Descargas (home/Descargas)."""
    cfg = AppConfig()
    assert cfg.downloads_root.name == "Descargas"
    assert cfg.downloads_root.is_absolute()


def test_downloads_root_is_configurable():
    """RF-25: el usuario puede elegir la ruta de descargas."""
    cfg = AppConfig(downloads_root=Path("/mnt/datos/models3d"))
    assert cfg.downloads_root == Path("/mnt/datos/models3d")
    saved = model_download_dir(cfg, "Printables", "Benchy")
    assert saved == Path("/mnt/datos/models3d/Printables/Benchy")


def test_substructure_platform_model_always_present():
    """RF-16: la subestructura {Plataforma}/{Modelo} siempre está en la ruta."""
    cfg = AppConfig(downloads_root=Path("/tmp/dl"))
    path = model_download_dir(cfg, "Thingiverse", "Hook")
    assert path.parts[-2:] == ("Thingiverse", "Hook")
    assert path.parent.parent == Path("/tmp/dl")


def test_thumbnail_cache_uses_platformdirs():
    """RF-13: la caché vive en el directorio de caché de platformdirs."""
    cache = thumbnail_cache_dir()
    assert cache.is_absolute()
    assert "stlhub" in str(cache).lower()
    assert "thumbnail" in cache.name.lower()


def test_cache_size_limit_is_configurable():
    """RF-13: el límite de tamaño de la caché es configurable en ajustes."""
    cfg = AppConfig(thumbnail_cache_max_bytes=1_000_000)
    assert cfg.thumbnail_cache_max_bytes == 1_000_000
    assert AppConfig().thumbnail_cache_max_bytes > 0


def test_config_file_lives_in_platformdirs_config():
    """RF-25: los ajustes se guardan en user_config de platformdirs."""
    path = config_file()
    assert path.is_absolute()
    assert path.suffix == ".json"
    assert "stlhub" in str(path).lower()


def test_save_and_load_config_roundtrip(tmp_path, monkeypatch):
    """RF-25: elegir ruta → persistir → recargar conserva la elección."""
    monkeypatch.setattr("stlhub.core.config.config_file", lambda: tmp_path / "config.json")
    cfg = AppConfig(downloads_root=tmp_path / "mis descargas")
    save_config(cfg)
    loaded = load_config()
    assert loaded.downloads_root == cfg.downloads_root


def test_load_config_defaults_when_missing(tmp_path, monkeypatch):
    """Sin fichero de ajustes → valores por defecto (no falla)."""
    monkeypatch.setattr("stlhub.core.config.config_file", lambda: tmp_path / "nope.json")
    loaded = load_config()
    assert loaded.downloads_root.name == "Descargas"
    assert loaded.page_size == 24


def test_load_config_rejects_corrupt_json(tmp_path, monkeypatch):
    """Ajustes corruptos → error claro, no arranque inesperado (RF-32)."""
    bad = tmp_path / "config.json"
    bad.write_text("{corrupt", encoding="utf-8")
    monkeypatch.setattr("stlhub.core.config.config_file", lambda: bad)
    with pytest.raises(Exception) as excinfo:
        load_config()
    assert "config" in str(excinfo.value).lower() or "ajustes" in str(excinfo.value).lower()


def test_saved_config_is_valid_json_file(tmp_path, monkeypatch):
    """El fichero de ajustes es JSON legible (sin secretos)."""
    monkeypatch.setattr("stlhub.core.config.config_file", lambda: tmp_path / "config.json")
    save_config(AppConfig(downloads_root=Path("/x")))
    data = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert data["downloads_root"] == "/x"
