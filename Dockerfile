FROM ghcr.io/astral-sh/uv:0.9.5 AS uv
FROM rust:1.96-slim-bookworm AS rust
FROM python:3.13-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
# The Rust toolchain stays in this stage; later stages copy only the installed packages.
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=rust /usr/local/rustup /usr/local/rustup
ENV RUSTUP_HOME=/usr/local/rustup CARGO_HOME=/usr/local/cargo PATH="/usr/local/cargo/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY engine/ engine/
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.13-slim-bookworm AS standard
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /app/.venv /app/.venv
COPY app/ app/
COPY domain/ domain/
COPY bots/ bots/
COPY ui/ ui/
COPY configs/ configs/
RUN mkdir -p /var/lib/mahjong16 && chown 10001:10001 /var/lib/mahjong16 && chmod 700 /var/lib/mahjong16
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "app.web", "--host", "0.0.0.0", "--port", "8000", "--access-password-file", "/run/secrets/access_password", "--record-db", "/var/lib/mahjong16/hands.sqlite3"]

FROM standard AS runtime
