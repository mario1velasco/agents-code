#!/usr/bin/env bash
# Prepara el entorno de Python del checkout en el que arranca el contenedor y ejecuta la orden.
# La primera vez crea .venv-docker/ desde la caché de la imagen (sin red); después solo comprueba.
set -euo pipefail
uv sync --quiet
exec "$@"
