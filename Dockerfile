# Builds the stockbot image: the Go ingest tool and the Python pipeline.
# The container runs all pipeline steps in order, then sends one email.
# Run the full pipeline with:
#   docker compose run --rm --build --name stockbot pipeline
FROM golang:1.27-bookworm AS build
WORKDIR /src/ingest
COPY ingest/ ./
RUN CGO_ENABLED=0 go build -o /out/ingest .

FROM ghcr.io/astral-sh/uv:python3.10-bookworm
WORKDIR /stockbot

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --from=build /out/ingest /usr/local/bin/ingest
COPY edgar_column_mappings.json fundamentals_derivative_mapping.json ./
COPY src/ ./src/

ENV UV_NO_SYNC=1 \
    PYTHONUNBUFFERED=1
CMD ["uv", "run", "src/run_pipeline.py"]
