#!/usr/bin/env bash
# Prepara el entorno de Python del checkout en el que arranca el contenedor y ejecuta la orden.
# La primera vez crea .venv-docker/ desde la caché de la imagen (sin red); después solo comprueba.
set -euo pipefail
for variable in ANTHROPIC_API_KEY CLAUDE_CODE_OAUTH_TOKEN GH_TOKEN; do   # compose las pasa vacías si no se usan:
  [ -n "${!variable:-}" ] || unset "$variable"                          # vacía = como si no existiera
done
uv sync --quiet
exec "$@"
