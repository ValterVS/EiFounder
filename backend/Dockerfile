FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.12-slim-bookworm
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --chown=10001:10001 pyproject.toml uv.lock ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca UV_SYSTEM_CERTS=true; fi; \
    uv sync --locked --no-dev
COPY --chown=10001:10001 alembic.ini ./
COPY --chown=10001:10001 migrations migrations
COPY --chown=10001:10001 eifounder eifounder
RUN useradd --system --no-create-home --uid 10001 eifounder
USER eifounder
EXPOSE 8100
CMD ["/app/.venv/bin/uvicorn", "eifounder.main:app", "--host", "0.0.0.0", "--port", "8100", "--no-access-log", "--no-proxy-headers"]
