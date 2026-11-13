# Une seule image pour les deux processus : `osint-mcp` (serveur MCP) et `osint-run` (graphe d'agents).
# Construire depuis la racine : docker build -f docker/Dockerfile -t osint-risk:local .

# --- Étape 1 : installation des dépendances verrouillées, avec uv --------------------------------
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Les dépendances d'abord : cette couche ne change pas quand seul le code change.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

COPY pyproject.toml uv.lock ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# --- Étape 2 : image finale, sans uv ni sources, utilisateur non root ----------------------------
FROM python:3.12-slim

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/data/replay \
    && chown -R app:app /app

WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000

# Serveur MCP par défaut ; le graphe d'agents se lance avec `osint-run`.
CMD ["osint-mcp"]
