# tests/test_build_scripts.py — T19 (M7): scripts Nuitka y punto de entrada.
# RF-33: el sistema se compila con Nuitka (`--standalone --onefile`,
#        `--enable-plugin=pyside6`) dejando código y recursos dentro del
#        ejecutable; scripts para Linux (+ Windows/macOS preparados).
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build"
ENTRY_MODULE = "src/stlhub/__main__.py"
REQUIRED_FLAGS = ("--standalone", "--onefile", "--enable-plugin=pyside6")
SHELL_SCRIPTS = ("build_linux.sh", "build_macos.sh")
ALL_SCRIPTS = (*SHELL_SCRIPTS, "build_windows.bat")


def read(name: str) -> str:
    return (BUILD_DIR / name).read_text(encoding="utf-8")


def normalized(name: str) -> str:
    """Rutas del script de Windows leídas con separador normalizado."""
    return read(name).replace("\\", "/")


# ---------- Scripts por plataforma ----------


def test_build_scripts_exist_for_all_three_platforms():
    for name in ALL_SCRIPTS:
        path = BUILD_DIR / name
        assert path.is_file(), f"falta el script de build: {name}"


@pytest.mark.parametrize("name", ALL_SCRIPTS)
def test_every_script_requests_standalone_onefile_pyside6(name):
    content = normalized(name)
    for flag in REQUIRED_FLAGS:
        assert flag in content, f"{name} no usa {flag} (RF-33)"


@pytest.mark.parametrize("name", SHELL_SCRIPTS)
def test_posix_scripts_are_strict_bash_and_executable(name):
    path = BUILD_DIR / name
    content = read(name)
    assert content.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in content  # falla ante cualquier error
    assert path.stat().st_mode & 0o100, f"{name} sin bit de ejecución"


def test_windows_script_uses_windows_conventions():
    content = read("build_windows.bat")
    assert "@echo off" in content
    assert "%~dp0" in content  # rutas relativas al propio script


@pytest.mark.parametrize("name", ALL_SCRIPTS)
def test_scripts_compile_the_project_entry(name):
    """Todas las plataformas compilan el mismo punto de entrada."""
    assert ENTRY_MODULE in normalized(name)


@pytest.mark.parametrize("name", ALL_SCRIPTS)
def test_scripts_embed_the_whole_stlhub_package(name):
    """RF-33: el paquete `stlhub` queda DENTRO del ejecutable (no en runtime).

    Regresión vivida en T19: sin `--include-package` (y `PYTHONPATH=src` para
    la resolución estática), el binario compilaba el entry pero no el paquete
    y arrancaba con `ModuleNotFoundError: No module named 'stlhub'`.
    """
    content = normalized(name)
    assert "--include-package=stlhub" in content
    if name.endswith(".sh"):
        assert "PYTHONPATH" in content  # src en el path del compilador


# ---------- Punto de entrada ----------


def test_entry_module_exposes_main_without_launching_app():
    """`stlhub.__main__` define `main()` pero NO arranca al importarse."""
    from stlhub.__main__ import main  # noqa: PLC0415

    assert callable(main)


def test_entry_main_returns_integer_exit_code_signature():
    import inspect

    from stlhub.__main__ import main  # noqa: PLC0415

    signature = inspect.signature(main)
    assert list(signature.parameters) == ["argv"]  # run(argv) de ui/app


# ---------- Nuitka: en requirements y disponible en el venv ----------


def test_nuitka_is_pinned_in_requirements_at_installed_version():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pins = {}
    for line in lines:
        if "==" in line:
            name, version = line.split("==", 1)
            pins[name.lower()] = version
    assert "nuitka" in pins, "RF-33: Nuitka debe estar fijado en requirements.txt"
    installed = metadata.version("nuitka")
    assert pins["nuitka"] == installed  # pin == versión instalada en .venv


def test_nuitka_cli_runs_in_the_project_venv():
    result = subprocess.run(
        [sys.executable, "-m", "nuitka", "--version"],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    # la primera línea de salida es la versión instalada
    assert result.stdout.splitlines()[0].strip() == metadata.version("nuitka")
