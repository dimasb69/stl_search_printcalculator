# tests/test_scaffold.py — T2 (M0): andamiaje de estructura
# Hecho cuando: el árbol existe y `python -c "import stlhub"` no falla.
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
VENV_PY = ROOT / ".venv" / "bin" / "python"

EXPECTED_DIRS = [
    SRC / "stlhub",
    SRC / "stlhub" / "core",
    SRC / "stlhub" / "ui",
    ROOT / "tests",
    ROOT / "build",
]

EXPECTED_FILES = [
    SRC / "stlhub" / "__init__.py",
    SRC / "stlhub" / "core" / "__init__.py",
    SRC / "stlhub" / "ui" / "__init__.py",
]


@pytest.mark.parametrize("path", EXPECTED_DIRS, ids=lambda p: str(p.relative_to(ROOT)))
def test_directory_tree_exists(path: Path):
    """El árbol src/stlhub/{core,ui}, tests/ y build/ existe."""
    assert path.is_dir(), f"Falta el directorio {path.relative_to(ROOT)}"


@pytest.mark.parametrize("path", EXPECTED_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_package_files_exist(path: Path):
    """Cada paquete del árbol tiene su __init__.py (importable)."""
    assert path.is_file(), f"Falta {path.relative_to(ROOT)}"


def test_stlhub_importable():
    """`python -c "import stlhub"` no falla (PYTHONPATH=src)."""
    assert VENV_PY.exists(), "Falta .venv/bin/python (T1)"
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    out = subprocess.run(
        [str(VENV_PY), "-c", "import stlhub; print(stlhub.__name__)"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert out.returncode == 0, f"import stlhub falló:\n{out.stderr}"
    assert out.stdout.strip() == "stlhub"


def test_stlhub_visible_from_pytest_session():
    """pytest (pythonpath=src en pyproject) puede importar stlhub en la sesión."""
    spec = importlib.util.find_spec("stlhub")
    assert spec is not None, "pytest no ve stlhub (¿pythonpath=src en pyproject.toml?)"


def test_core_and_ui_are_subpackages():
    """`stlhub.core` y `stlhub.ui` son subpaquetes importables."""
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    out = subprocess.run(
        [
            str(VENV_PY),
            "-c",
            "import stlhub.core, stlhub.ui; print('ok')",
        ],
        capture_output=True,
        text=True,
        env=env,
    )
    assert out.returncode == 0, f"import de subpaquetes falló:\n{out.stderr}"
    assert out.stdout.strip() == "ok"
