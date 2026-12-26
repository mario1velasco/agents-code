# Imagen única para los dos proyectos: el chat de agentes (chat_agentes) y la API de facturas (facturas_api).
# Trae todo lo que necesitan: Python 3.12, uv, git y gh. Claude Code viene dentro de claude-agent-sdk.
FROM python:3.12-slim-trixie

COPY --from=ghcr.io/astral-sh/uv:0.11.27 /uv /uvx /usr/local/bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends git gh ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    # el repositorio se monta desde el host con otro dueño: que git no lo rechace
    && git config --system --add safe.directory '*' \
    # HOME para cualquier usuario (compose arranca el chat con tu UID para que los ficheros sean tuyos)
    && mkdir -p /home/app && chmod 777 /home/app

ENV HOME=/home/app \
    # el entorno de Docker va en .venv-docker/ de cada checkout: no pisa tu .venv del host
    UV_PROJECT_ENVIRONMENT=.venv-docker \
    UV_CACHE_DIR=/opt/uv-cache \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_FROZEN=1

# Copia del proyecto en la imagen: la usa la API y deja la caché de uv llena (arranques sin red)
WORKDIR /opt/proyecto
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY scripts ./scripts
RUN uv sync \
    && chmod -R a+rwX /opt/uv-cache /opt/proyecto

COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
ENTRYPOINT ["entrypoint.sh"]
CMD ["uv", "run", "facturas-api"]
