"""Pipeline step. Builds the 10-year fundamentals and ratios of each ticker.

Reads the cache of SEC company facts, sec_data/ciks.csv and sec_data/market_cap_data.csv.
Writes sec_data/fundamentals.csv.
"""

import ast
import csv
import json
import math
import os


CIKS_PATH = 'sec_data/ciks.csv'
CACHE_PATH = 'sec_data/companyfacts_cache.csv'
MARKET_CAP_PATH = 'sec_data/market_cap_data.csv'
OUTPUT_PATH = 'sec_data/fundamentals.csv'
COLUMN_MAPPINGS_PATH = 'edgar_column_mappings.json'
DERIVATIVE_MAPPINGS_PATH = 'fundamentals_derivative_mapping.json'
ERROR_PATH = 'error.txt'

RESULT_COLUMNS = ["cik", "ticker", "operating_cash_flow_last_10years", "free_cash_flow_last_10years",
                  "net_cash_for_investments_over_operating_cash_flow_last_10years", "debt_service_over_operating_cash_flow_last_10years",
                  "current_assets_last_10years", "total_debt_last_10years", "operating_cash_flow_over_total_assets_last_10years",
                  "market_cap_to_sales_last_10years", "assets_last_10years",
                  "net_cash_for_investments_last_10years", "debt_service_last_10years", "net_cash_for_financing_last_10years",
                  "liabilities_last_10years", "sales_last_10years", "shares_outstanding", "market_cap_over_operating_cash_flow_last_10years", "market_cap"]

RATIO_SUFFIX = "_last_10years"


def is_missing(value):
    """Return True when a value is empty."""
    return value is None or (isinstance(value, float) and math.isnan(value))


def raw_column_names(column_mappings):
    """Return the names of the raw data columns from the column mapping."""
    names = []
    for units in column_mappings.values():
        for columns in units.values():
            names.extend(columns.values())
    return names


def load_cache(cache_path, raw_columns):
    """Load the cache of SEC company facts. Stop with an error when it is not usable."""
    if not os.path.exists(cache_path):
        raise SystemExit(f"{cache_path} does not exist. Run the ingest tool first. It writes this file from the SEC bulk file.")
    with open(cache_path, newline='') as file:
        reader = csv.DictReader(file)
        missing = [name for name in ["cik"] + raw_columns if name not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"{cache_path} has no column {', '.join(missing)}. Run the ingest tool again.")
        return {int(row["cik"]): row for row in reader}


def load_market_caps(market_cap_path):
    """Load the current market cap of each company. Return no values when the file does not exist."""
    market_caps = {}
    if not os.path.exists(market_cap_path):
        return market_caps
    with open(market_cap_path, newline='') as file:
        for row in csv.DictReader(file):
            try:
                cik = int(row["cik"])
                market_cap = float(row["market_cap"])
            except (TypeError, ValueError):
                continue
            if cik not in market_caps and not math.isnan(market_cap):
                market_caps[cik] = market_cap
    return market_caps


def get_data_over_past_10years(row, cik, cache, raw_columns):
    """Fill one ticker row with its last 10 annual values. Return False when the company has no data."""
    cached = cache.get(cik)
    if cached is None:
        return False
    for column_name in raw_columns:
        cell = cached[column_name]
        if cell is None or cell.strip() == "":
            continue
        try:
            values = ast.literal_eval(cell)
        except (ValueError, SyntaxError) as e:
            raise ValueError(f"cache cell for CIK {cik}, column {column_name} is not a list: {cell[:80]!r}") from e
        if not isinstance(values, list):
            raise ValueError(f"cache cell for CIK {cik}, column {column_name} is not a list: {cell[:80]!r}")
        row[column_name] = values[-10:]
    return True


def calculate_derivative_cells(row, calculation_mappings, error_path=ERROR_PATH):
    """Fill the ratio columns of one ticker row."""
    for column, calculation_items in calculation_mappings.items():
        target = column if column in row else column + RATIO_SUFFIX
        try:
            numerator_array = row[calculation_items[0]]
            denominator_array = row[calculation_items[1]]

            if any(name == "market_cap" and not is_missing(value) and not isinstance(value, list) and value <= 0
                   for name, value in zip(calculation_items, (numerator_array, denominator_array))):
                continue

            if not isinstance(numerator_array, list) or not isinstance(denominator_array, list):
                if not isinstance(numerator_array, list):
                    if is_missing(numerator_array):
                        continue
                    numerator_array = [numerator_array] * 10
                if not isinstance(denominator_array, list) or not denominator_array:
                    if not denominator_array or is_missing(denominator_array):
                        continue
                    denominator_array = [denominator_array] * 10

            entries = min(len(numerator_array), len(denominator_array))
            result = []
            for i in range(-entries, 0):
                if is_missing(denominator_array[i]) or is_missing(numerator_array[i]) or denominator_array[i] == 0:
                    result.append(None)
                else:
                    result.append(numerator_array[i] / denominator_array[i])
            row[target] = result
        except Exception as e:
            print(e)
            row[target] = None
            with open(error_path, 'a') as file:
                file.write(f"error in get_fundamentals in calculate_derivative_cells:\n, {e}, \n")


def build_fundamentals(ciks_path=CIKS_PATH, cache_path=CACHE_PATH, market_cap_path=MARKET_CAP_PATH,
                       output_path=OUTPUT_PATH, column_mappings_path=COLUMN_MAPPINGS_PATH,
                       derivative_mappings_path=DERIVATIVE_MAPPINGS_PATH, error_path=ERROR_PATH):
    """Write the fundamentals file, one row for each ticker. Return the count of tickers."""
    with open(column_mappings_path, 'r') as file:
        raw_columns = raw_column_names(json.load(file))
    with open(derivative_mappings_path, 'r') as file:
        calculation_mappings = json.load(file)

    cache = load_cache(cache_path, raw_columns)
    market_caps = load_market_caps(market_cap_path)

    part_path = f"{output_path}.part"
    ticker_count = 0
    tickers_with_data = 0
    ciks_without_data = set()
    try:
        with open(ciks_path, newline='') as cik_file, open(part_path, 'w', newline='') as part_file:
            writer = csv.DictWriter(part_file, fieldnames=RESULT_COLUMNS, lineterminator='\n')
            writer.writeheader()
            for cik_row in csv.DictReader(cik_file):
                cik = int(cik_row["cik"])
                row = dict.fromkeys(RESULT_COLUMNS)
                row["cik"] = cik
                row["ticker"] = cik_row["ticker"]
                row["market_cap"] = market_caps.get(cik)
                if get_data_over_past_10years(row, cik, cache, raw_columns):
                    tickers_with_data += 1
                else:
                    ciks_without_data.add(cik)
                calculate_derivative_cells(row, calculation_mappings, error_path)
                writer.writerow({column: "" if value is None else value for column, value in row.items()})
                ticker_count += 1
        if tickers_with_data == 0:
            raise SystemExit(f"No ticker in {ciks_path} has data in {cache_path}. {output_path} is not changed.")
        os.replace(part_path, output_path)
    finally:
        if os.path.exists(part_path):
            os.remove(part_path)

    print(f"Wrote {ticker_count} tickers to {output_path}")
    print(f"CIKs with no SEC data in the cache: {len(ciks_without_data)}")
    return ticker_count


def main():
    """Run this pipeline step."""
    build_fundamentals()


if __name__ == "__main__":
    main()
