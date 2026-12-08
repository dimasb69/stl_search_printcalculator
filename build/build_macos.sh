#!/usr/bin/env bash
# build/build_macos.sh — binario nativo macOS con Nuitka (RF-33, spec 001)
# macOS queda PREPARADO en esta iteración (constitución/spec): mismo flujo que
# Linux; probar en un Mac con Xcode CLT (`clang`) y `.venv` creado.
# Uso:  ./build/build_macos.sh
# Salida: build/dist/stlhub
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_BIN="${PYTHON:-.venv/bin/python}"
ENTRY="src/stlhub/__main__.py"
OUTPUT_DIR="build/dist"

# macOS no exige patchelf; el PATH del .venv deja las herramientas disponibles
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
