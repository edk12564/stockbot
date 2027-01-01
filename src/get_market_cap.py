"""Pipeline step. Gets the current market cap of each ticker from Finnhub.

Reads the ticker list: sec_data/ciks.csv, or the file that --tickers names.
The pipeline gives the prescreen list, so only companies that can still pass get a request.
Writes sec_data/market_cap_data.csv.
"""

import argparse
import os
import re
import sys

import finnhub
import pandas as pd
import time
import requests
import numpy as np

from config import require

CIKS_PATH = "sec_data/ciks.csv"
OUTPUT_PATH = "sec_data/market_cap_data.csv"
OUTPUT_COLUMNS = ["cik", "ticker", "market_cap"]
ERROR_PATH = "error.txt"

RATE_LIMIT_WAIT_SECONDS = 60
MAX_RATE_LIMIT_RETRIES = 3
MAX_MISSING_SHARE = 0.5

finnhub_client = None


def log_error(message):
    """Add one line to the error log. Hide the API key."""
    message = re.sub(r"token=[^&\s'\"]+", "token=***", str(message))
    with open(ERROR_PATH, 'a') as file:
        file.write(f"error in get_market_cap: {message}\n")


def fetch_market_cap(ticker):
    """Return the market cap of one ticker in USD, or NaN when there is no value."""
    rate_limit_retries = 0
    while True:
        try:
            data = finnhub_client.company_basic_financials(symbol=ticker, metric="all")
            time.sleep(1)
        except Exception as e:
            if "429" in str(e) and rate_limit_retries < MAX_RATE_LIMIT_RETRIES:
                rate_limit_retries += 1
                print(f"Received 429 for {ticker} - waiting {RATE_LIMIT_WAIT_SECONDS} seconds")
                time.sleep(RATE_LIMIT_WAIT_SECONDS)
                continue
            if "403" in str(e):
                print("Received 403 Forbidden error - continuing anyway")
            log_error(f"{ticker}: {type(e).__name__}: {e}")
            time.sleep(1)
            return np.nan

        metric = data.get("metric") if isinstance(data, dict) else None
        value = metric.get("marketCapitalization") if isinstance(metric, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not np.isnan(value):
            market_cap = value * 1000000
            print(f"Market Cap for {ticker}: ${market_cap}")
            return market_cap
        print("Market Cap data not found")
        log_error(f"{ticker}: no marketCapitalization value")
        return np.nan


def get_market_cap(btch, cik_tickerr_df, error_counter=0):
    """Save the market caps of one batch of 10 tickers. Return the count of tickers with no value."""
    start = btch * 10
    end = min(start + 10, len(cik_tickerr_df))
    if start >= end:
        return 0

    batch_df = pd.DataFrame()
    batch_df["cik"] = cik_tickerr_df["cik"].iloc[start: end].apply(lambda x: str(x).zfill(10))
    batch_df["ticker"] = cik_tickerr_df["ticker"].iloc[start: end]
    batch_df["market_cap"] = [fetch_market_cap(ticker) for ticker in batch_df["ticker"]]
    batch_df.to_csv(OUTPUT_PATH, mode = 'a', header = False, index=False)
    return int(batch_df["market_cap"].isna().sum())


def main(argv=None):
    """Get the market cap of every listed ticker. Stop with an error when too many have no value."""
    parser = argparse.ArgumentParser(description="Get the market cap of each ticker from Finnhub.")
    parser.add_argument("--tickers", default=CIKS_PATH,
                        help=f"CSV file with the columns cik and ticker (default: {CIKS_PATH})")
    args = parser.parse_args(argv or [])

    global finnhub_client
    finnhub_client = finnhub.Client(api_key=require("FINNHUB_API_KEY"))

    if not os.path.exists(args.tickers):
        raise SystemExit(f"{args.tickers} does not exist. Run the step that writes it first.")
    cik_ticker_df = pd.read_csv(args.tickers, dtype={"ticker": str}, keep_default_na=False)

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    pd.DataFrame(columns=OUTPUT_COLUMNS).to_csv(OUTPUT_PATH, index=False)

    batch = 0
    missing = 0

    while batch <= len(cik_ticker_df) // 10:
        missing += get_market_cap(batch, cik_ticker_df, 0)
        batch += 1

    total = len(cik_ticker_df)
    print(f"Tickers with no market cap: {missing} of {total}")
    if total and missing / total > MAX_MISSING_SHARE:
        raise SystemExit(f"{missing} of {total} tickers have no market cap. Check the Finnhub key and the rate limit.")


if __name__ == "__main__":
    main(sys.argv[1:])
