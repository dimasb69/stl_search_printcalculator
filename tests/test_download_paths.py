# tests/test_download_paths.py — T12 (M4): ruta, sanitizado y sufijo único
# RF-16 (raíz configurable + {Plataforma}/{Modelo} + sanitizado + sufijo único,
# nunca sobreescribir) y RF-17 (formatos .stl, .3mf, .zip).

import pytest

from stlhub.core.config import AppConfig
from stlhub.core.download import (
    ALLOWED_EXTENSIONS,
    check_extension,
    prepare_download_path,
    sanitize_filename,
    sanitize_name,
    unique_dest,
)
from stlhub.core.errors import DownloadError

# ---------- RF-16: estructura de ruta ----------


def test_full_path_structure(tmp_path):
    """RF-16: raíz configurable + /{Plataforma}/{Modelo}/{archivo}."""
    cfg = AppConfig(downloads_root=tmp_path)
    path = prepare_download_path(cfg, "Printables", "3D Benchy", "benchy.stl")
    assert path.parent == tmp_path / "Printables" / "3D Benchy"
    assert path.name == "benchy.stl"


def test_substructure_always_present(tmp_path):
    """RF-16: la subestructura {Plataforma}/{Modelo} SIEMPRE está."""
    cfg = AppConfig(downloads_root=tmp_path)
    path = prepare_download_path(cfg, "Thingiverse", "Hook", "hook.3mf")
    assert path.parts[-3] == "Thingiverse"  # {Plataforma}
    assert path.parts[-2] == "Hook"  # {Modelo}
    assert path.name == "hook.3mf"
    assert path.parent.parent.parent == tmp_path  # cuelga de la raíz configurable


def test_platform_with_space_is_kept(tmp_path):
    """Nombres con espacio son válidos: «Creality Cloud» no se rompe."""
    cfg = AppConfig(downloads_root=tmp_path)
    path = prepare_download_path(cfg, "Creality Cloud", "Planter", "p.stl")
    assert (tmp_path / "Creality Cloud" / "Planter").is_relative_to(tmp_path)
    assert path.parent.name == "Planter"
    assert "Creality Cloud" in str(path)


# ---------- RF-16: sanitizado ----------


def test_sanitizes_forbidden_characters():
    """Caracteres prohibidos (Windows/POSIX) → sustituidos por «_»."""
    dirty = 'a/b\\c:d*e?f"g<h>i|j'
    clean = sanitize_name(dirty)
    for char in '<>:/\\|?*"':
        assert char not in clean
    assert clean  # no vacío


def test_sanitizes_control_characters():
    clean = sanitize_name("bad\x00name\x1f")
    assert "\x00" not in clean and "\x1f" not in clean
    assert clean == "bad_name"


def test_strips_trailing_dots_and_spaces(tmp_path):
    """Windows no permite que un nombre termine en punto o espacio."""
    assert sanitize_name("modelo. ") == "modelo"
    assert sanitize_name("  modelo  ") == "modelo"


def test_empty_or_dot_only_name_has_fallback():
    assert sanitize_name("") == "unnamed"
    assert sanitize_name("...") == "unnamed"


def test_safe_name_unchanged():
    assert sanitize_name("3D Benchy") == "3D Benchy"


def test_long_name_truncated():
    long_name = "x" * 300
    assert len(sanitize_name(long_name)) <= 100


def test_sanitize_filename_keeps_extension(tmp_path):
    """Al truncar/se sanitizar NO se pierde la extensión del archivo."""
    dirty = "very long name with spaces/and:slashes" + ".stl"
    clean = sanitize_filename(dirty)
    assert clean.endswith(".stl")
    assert len(clean) <= 100
    cfg = AppConfig(downloads_root=tmp_path)
    assert prepare_download_path(cfg, "P", "M", dirty).suffix == ".stl"


# ---------- RF-16: sufijo único, nunca sobreescribir ----------


def test_no_overwrite_adds_unique_suffix(tmp_path):
    """RF-16: si el archivo existe, sufijo _1 (el original intacto)."""
    (tmp_path / "benchy.stl").write_bytes(b"ORIGINAL")
    dest = unique_dest(tmp_path, "benchy.stl")
    assert dest.name == "benchy_1.stl"
    assert not dest.exists()
    assert (tmp_path / "benchy.stl").read_bytes() == b"ORIGINAL"


def test_repeated_duplicates_get_increasing_suffix(tmp_path):
    (tmp_path / "benchy.stl").write_bytes(b"v1")
    (tmp_path / "benchy_1.stl").write_bytes(b"v2")
    dest = unique_dest(tmp_path, "benchy.stl")
    assert dest.name == "benchy_2.stl"


def test_unique_suffix_preserves_extension(tmp_path):
    (tmp_path / "m.3mf").write_bytes(b"x")
    dest = unique_dest(tmp_path, "m.3mf")
    assert dest.suffix == ".3mf"
    assert dest.stem.startswith("m_")


def test_unique_dest_of_free_name_returns_it(tmp_path):
    assert unique_dest(tmp_path, "free.stl") == tmp_path / "free.stl"


def test_prepare_download_path_never_overwrites(tmp_path):
    """RF-16: flujo completo — preparar la ruta NO pisa archivos existentes."""
    cfg = AppConfig(downloads_root=tmp_path)
    first = prepare_download_path(cfg, "Printables", "Benchy", "benchy.stl")
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_bytes(b"DESCARGA 1")
    second = prepare_download_path(cfg, "Printables", "Benchy", "benchy.stl")
    assert second != first
    assert second.name == "benchy_1.stl"
    assert first.read_bytes() == b"DESCARGA 1"  # intacta


# ---------- RF-17: formatos permitidos ----------


def test_allowed_extensions_declared():
    """RF-17: el sistema admite exactamente .stl, .3mf y .zip."""
    assert ALLOWED_EXTENSIONS == frozenset({".stl", ".3mf", ".zip"})


@pytest.mark.parametrize("filename", ["m.stl", "m.3mf", "m.zip", "M.STL", "M.ZIP"])
def test_check_extension_accepts_allowed(filename):
    assert check_extension(filename) in {".stl", ".3mf", ".zip"}


@pytest.mark.parametrize("filename", ["virus.exe", "doc.pdf", "script.sh", "noext", "m.tar"])
def test_check_extension_rejects_others(filename):
    """RF-17 (límite): formatos fuera de la lista → DownloadError claro."""
    with pytest.raises(DownloadError) as excinfo:
        check_extension(filename)
    assert ".stl" in excinfo.value.user_message  # menciona los válidos


def test_prepare_download_path_rejects_disallowed_extension(tmp_path):
    cfg = AppConfig(downloads_root=tmp_path)
    with pytest.raises(DownloadError):
        prepare_download_path(cfg, "P", "M", "evil.exe")
    # nada se creó en disco
    assert list(tmp_path.iterdir()) == []
