# Build from the PROJECT ROOT (lca-managed-agents/), not from selfhost/:
#   docker compose -f selfhost/docker-compose.yml up -d --build
# (docker-compose.yml already sets the build context to "..")

FROM python:3.12-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN addgroup --system app && adduser --system --ingroup app --home /workspace app

# ---------- builder: install Python dependencies ----------
FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*
COPY selfhost/pyproject.toml selfhost/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --compile-bytecode

# ---------- runtime ----------
FROM base AS final
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl libpq5 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    AEGRA_CONFIG=selfhost/aegra.json \
    AGENT_WORKSPACE=/workspace

# Your agent's code, reused from the course project
COPY brand.json instructions.md ./
COPY tools/ ./tools/
COPY middleware/ ./middleware/
COPY skills/ ./skills/
COPY data/ ./data/
COPY selfhost/ ./selfhost/

# Files on macOS are often private (rw-------); make the code readable by the app user
RUN chmod -R a+rX /app

# The agent's scratch space (designs, rendered PNGs, downloaded fonts)
RUN mkdir -p /workspace/designs /workspace/out && chown -R app:app /workspace
VOLUME ["/workspace"]

EXPOSE 2026
USER app
CMD ["aegra", "serve", "--host", "0.0.0.0", "--port", "2026"]
