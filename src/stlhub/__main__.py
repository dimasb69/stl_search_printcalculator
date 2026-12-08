# src/stlhub/__main__.py — punto de entrada (spec 001, T19)
# Ejecución en desarrollo: `.venv/bin/python -m stlhub` (AGENTS.md).
# Compilación RF-33: es la <entrada> de los scripts Nuitka en `build/`.
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    # Ejecutado como script suelto (lo hace Nuitka al compilar este fichero):
    # el padre de `stlhub/` es `src/`, donde vive el paquete.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None) -> int:
    """Arranca la aplicación (RF-28/RF-29/RF-30) y devuelve su código de salida."""
    from stlhub.ui.app import run  # import tardío: nada de Qt al importar el módulo

    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
