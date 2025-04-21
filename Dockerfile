FROM ghcr.io/astral-sh/uv:python3.10-bookworm

## Set working directory
WORKDIR /stockbot

## Copy your project files
COPY . .

# If you have a pyproject.toml instead
RUN uv sync

CMD echo "hello world!" && uv run src/get_ciks.py && uv run src/get_market_cap.py && uv run src/get_fundamentals.py && uv run src/screener.py && uv run src/investment_report.py