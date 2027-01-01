# StockBot

StockBot screens US-listed companies on their SEC filings and writes an investment report for each company that passes.

It pulls ten years of 10-K fundamentals from SEC EDGAR, adds current market caps from Finnhub, and filters on a few cash flow ratios. For each company that passes, it downloads the latest 10-K, indexes it in ChromaDB, and asks a local Gemma 4 model (through Ollama) to write a report.

## Requirements

- Python 3.10 or later
- [uv](https://docs.astral.sh/uv/)
- [Docker](https://www.docker.com/) with Compose, for the full run
- [Go](https://go.dev/) 1.27 or later, only to change or test the ingest tool in `ingest/`
- [Git LFS](https://git-lfs.com/), because the data files in `sec_data/` are stored with it
- A [Finnhub](https://finnhub.io/) API key (the free tier works)
- [Ollama](https://ollama.com/) with the `gemma4:12b` model, for a report step outside Docker only

## Setup

```bash
git lfs install
git clone https://github.com/edk12564/stockbot.git
cd stockbot
uv sync
cp .env.example .env
```

Open `.env` and fill in the values:

| Variable | Used for |
|---|---|
| `FINNHUB_API_KEY` | Market cap lookups |
| `SEC_USER_AGENT` | Your contact email. The SEC asks every client to identify itself. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | The SMTP account that sends the result email. For Gmail, use an app password. |
| `EMAIL_TO` | The address that gets the result email |
| `REPORT_MAX_TICKERS` | Optional. Maximum count of reports in one run. |
| `EMAIL_REPORT_FORMAT` | Optional. Report attachments in the email: `docx` (default), `md`, or `both`. |
| `OLLAMA_MODEL` | Optional. Ollama model for the reports. The default is `gemma4:12b`. |
| `OLLAMA_NUM_CTX` | Optional. Context size in tokens for the report model. The default is 16384. |

Git ignores `.env`, so your key and email stay on your machine.

For the report step, pull the model:

```bash
ollama pull gemma4:12b
```

## Running the pipeline

Docker runs the full pipeline. Run every command from the repository root.

```bash
docker compose run --rm --build --name stockbot pipeline
```

This one command builds the image, starts Ollama, pulls the model if it is not there, runs all steps, and sends the email.

| Other purpose | Command |
|---|---|
| Test the email settings | `docker compose run --rm --no-deps pipeline uv run src/send_email.py` |
| Stop Ollama after a run | `docker compose down` |

The container runs `src/run_pipeline.py`. That script runs the steps in this order, stops at the first step that fails, and then sends one email: the result or the failure. Each run starts at step 1.

| Step | Script | Output |
|---|---|---|
| 1 | `src/get_ciks.py` | `sec_data/ciks.csv` |
| 2 | `ingest` (Go tool, compiled in the image) | `sec_data/companyfacts.zip` and `sec_data/companyfacts_cache.csv` |
| 3 | `src/get_fundamentals.py` | `sec_data/fundamentals.csv`, with no market cap ratios yet |
| 4 | `src/screener.py --prescreen` | `sec_data/prescreen_tickers.csv` |
| 5 | `src/get_market_cap.py --tickers sec_data/prescreen_tickers.csv` | `sec_data/market_cap_data.csv` |
| 6 | `src/get_fundamentals.py` | `sec_data/fundamentals.csv`, with the market cap ratios |
| 7 | `src/screener.py` | `sec_data/screen_results.csv` and `sec_data/screened_company_fundamentals/` |
| 8 | `src/download_10k.py` | `sec_data/10K/` and the `10K-latest` collection in `chroma_db/` |
| 9 | `src/investment_report.py` | `sec_data/screened_company_investment_reports/` and `sec_data/screened_company_email_summaries/` |

The Finnhub free tier is rate limited, so a market cap request for all of the roughly 10,000 tickers takes about 2.7 hours. Step 4 keeps only the tickers that pass the tests that need no market cap, about 120 tickers, and step 5 sends a request for those only. The ingest tool downloads the SEC bulk file `companyfacts.zip` with one request. The fundamentals step reads the cache file and sends no request to the SEC.

The image holds no `.env` and no data. Compose reads `.env` at run time and mounts `sec_data/` and `chroma_db/`. The run log is `sec_data/run.log`.

To run one step alone, give the command: `docker compose run --rm --no-deps pipeline uv run src/screener.py`.

Tests: `uv run pytest` and `go test -C ingest ./...`.

## Screening criteria

The screener uses the most recent value of each ratio. A company with a missing value fails.

| Ratio | Passes when |
|---|---|
| Operating cash flow / total assets | at least 0.15 |
| Market cap / operating cash flow | between 0 and 10 |
| Net cash for investments / operating cash flow | between -0.3 and 0 |
| Interest expense / operating cash flow | between 0 and 0.1 |
| Market cap / sales | between 0 and 10 |

The thresholds are in `src/screener.py`. The XBRL tags behind each column are in `edgar_column_mappings.json`, and the ratio definitions are in `fundamentals_derivative_mapping.json`.

## Cloud

`deploy/gce_setup.py` sets up a monthly run on one Google Compute Engine machine. The default mode is a dry run that only prints the `gcloud` commands. See `deploy/README.md`.

## News search

`src/stockbot.py` is a separate, interactive tool. It fetches recent Yahoo Finance news for a ticker, stores the articles in ChromaDB, and lets you search them in plain language.

```bash
uv run python src/stockbot.py
```

## Known limitations

- The `sales` column is built from `CostOfGoodsAndServicesSold`, not revenue, so the market cap to sales ratio is off.
- The ten values in each `*_last_10years` column are the last ten values reported in 10-K filings. Some fiscal years appear twice.
- Companies with more than one ticker (GOOG and GOOGL, for example) share a CIK, and the fundamentals step logs errors for them in `error.txt`.
- There are no automated tests.
