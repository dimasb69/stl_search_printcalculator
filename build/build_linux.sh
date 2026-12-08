#!/usr/bin/env bash
# build/build_linux.sh — binario nativo Linux con Nuitka (RF-33, spec 001)
# Compila con `--standalone --onefile --enable-plugin=pyside6`: código y
# recursos quedan DENTRO del ejecutable (security.md).
# Uso:  ./build/build_linux.sh          (intérprete por defecto: .venv)
#       PYTHON=/ruta/python ./build/build_linux.sh
# Salida: build/dist/stlhub
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_BIN="${PYTHON:-.venv/bin/python}"
ENTRY="src/stlhub/__main__.py"
OUTPUT_DIR="build/dist"

# `patchelf` (requisito de Nuitka standalone en Linux) vive en .venv/bin
export PATH="$PWD/.venv/bin:$PATH"
# `src` en el path del compilador: Nuitka resuelve `import stlhub` estáticamente
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$OUTPUT_DIR"

"$PYTHON_BIN" -m nuitka \
  --standalone \
  --onefile \
  --enable-plugin=pyside6 \
  --include-package=stlhub \
  --assume-yes-for-downloads \
  --output-dir="$OUTPUT_DIR" \
  --output-filename=stlhub \
  "$ENTRY"

echo "Binario listo: $OUTPUT_DIR/stlhub"
