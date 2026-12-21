FROM rust:1.100-bookworm AS builder
WORKDIR /app
COPY Cargo.toml Cargo.lock ./
COPY crates crates
RUN cargo build --release --locked --bin genesis-api

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.5.9 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY python/genesis_science python/genesis_science
RUN uv sync --frozen --no-dev --python /usr/local/bin/python && useradd --uid 10001 --create-home quest && install -d -o quest -g quest runtime
COPY --from=builder /app/target/release/genesis-api /usr/local/bin/genesis-api
COPY --from=builder /app/crates crates
COPY Cargo.toml Cargo.lock ./
COPY config config
COPY data/secondary/instructions-v1.txt data/secondary/instructions-v1.txt
COPY data/secondary/instructions-v2.txt data/secondary/instructions-v2.txt
COPY data/secondary/knowledge data/secondary/knowledge
COPY web web
ENV GENESIS_ROOT=/app GENESIS_HOST=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER quest
ENV PORT=80
EXPOSE 80
CMD ["genesis-api"]
