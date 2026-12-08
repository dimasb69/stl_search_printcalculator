# tests/test_environment.py — T1 (M0): entorno aislado verificable
# Hecho cuando: .venv creado, pip install -r requirements.txt OK,
# pytest --version y ruff --version responden.
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYPROJECT = ROOT / "pyproject.toml"
REQUIREMENTS = ROOT / "requirements.txt"


def test_venv_exists_with_python312():
    """El entorno aislado existe y su intérprete es Python 3.12."""
    assert VENV.is_dir(), "Falta .venv (python3.12 -m venv .venv)"
    python = VENV / "bin" / "python"
    assert python.exists(), "Falta .venv/bin/python"
    out = subprocess.run(
        [str(python), "-c", "import sys; print(sys.version_info[:2])"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "(3, 12)", "El venv no usa Python 3.12"


def test_requirements_pinned_exact_versions():
    """requirements.txt existe y TODAS las líneas van con versión exacta (==)."""
    assert REQUIREMENTS.exists(), "Falta requirements.txt"
    lines = [
        ln.strip()
        for ln in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert lines, "requirements.txt vacío"
    unpinned = [ln for ln in lines if not re.fullmatch(r"[A-Za-z0-9._-]+==[A-Za-z0-9._+-]+", ln)]
    assert not unpinned, f"Dependencias sin versión exacta: {unpinned}"


def test_requirements_contains_declared_stack():
    """requirements.txt incluye el stack fijo de la constitución (nº 1)."""
    # PEP 503: "-" y "_" son equivalentes en nombres de paquete (pip freeze usa "_").
    pinned = {
        ln.split("==")[0].lower().replace("_", "-")
        for ln in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if "==" in ln
    }
    for pkg in (
        "pyside6",
        "qasync",
        "httpx",
        "gql",
        "curl-cffi",
        "pydantic",
        "cryptography",
        "keyring",
        "platformdirs",
        "trimesh",
        "pytest",
        "ruff",
    ):
        assert pkg in pinned, f"Falta {pkg}== en requirements.txt"


def test_pyproject_configures_ruff_and_pytest():
    """pyproject.toml configura ruff y pytest."""
    assert PYPROJECT.exists(), "Falta pyproject.toml"
    text = PYPROJECT.read_text(encoding="utf-8")
    assert "[tool.ruff]" in text, "Falta sección [tool.ruff]"
    assert "[tool.pytest.ini_options]" in text, "Falta sección [tool.pytest.ini_options]"


def test_pytest_and_ruff_respond_in_venv():
    """pytest --version y ruff --version responden dentro del .venv."""
    for tool in ("pytest", "ruff"):
        exe = VENV / "bin" / tool
        assert exe.exists(), f"Falta {exe}"
        out = subprocess.run(
            [str(exe), "--version"], capture_output=True, text=True, check=True
        )
        assert out.stdout.strip(), f"{tool} --version sin salida"
