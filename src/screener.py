"""Pipeline step 4. Keeps the companies that pass every ratio test.

Reads sec_data/fundamentals.csv. Writes sec_data/screen_results.csv and one file
for each match in sec_data/screened_company_fundamentals/.
"""

import glob
import os
import re

import pandas as pd
import ast

FUNDAMENTALS_PATH = "sec_data/fundamentals.csv"
PER_TICKER_DIR = "sec_data/screened_company_fundamentals"
ERROR_PATH = "error.txt"
TICKER_PATTERN = re.compile(r"[A-Za-z0-9.\-]+")
NA_VALUES = ["", "nan", "NaN"]


def read_fundamentals(path):
    """Load the fundamentals table. Keep every ticker as text."""
    columns = pd.read_csv(path, nrows=0).columns
    return pd.read_csv(path, dtype={"ticker": str}, keep_default_na=False,
                       na_values={column: NA_VALUES for column in columns if column != "ticker"})


def extract_last(value_str):
    """Return the newest value of a 10-year list, or NaN when there is none."""
    try:
        if pd.isna(value_str):
            return float('nan')
        value_list = ast.literal_eval(re.sub(r"\bnan\b", "None", value_str))
        last = value_list[-1] if value_list else None
        return float('nan') if last is None else last
    except (ValueError, SyntaxError, TypeError, IndexError):
        return float('nan')

def high_priority_screen(dataframe, column, lower, upper):
    """Keep the companies whose newest ratio is between the two bounds."""
    result = dataframe[dataframe[f"{column}_last_year"] >= lower]
    result2 = result[result[f"{column}_last_year"] <= upper]
    return result2

def low_priority_screen(dataframe, column, lower, upper):
    """Keep the companies whose newest ratio is between the two bounds."""
    result = dataframe[dataframe[f"{column}_last_year"] >= lower]
    result2 = result[result[f"{column}_last_year"] <= upper]
    return result2

def main():
    """Screen all companies and save the matches."""
    if not os.path.exists(FUNDAMENTALS_PATH):
        raise SystemExit(f"{FUNDAMENTALS_PATH} does not exist. Run src/get_fundamentals.py first.")
    fundamentals = read_fundamentals(FUNDAMENTALS_PATH)

    safe = fundamentals["ticker"].apply(lambda ticker: bool(TICKER_PATTERN.fullmatch(ticker)))
    if not safe.all():
        with open(ERROR_PATH, 'a') as file:
            for ticker in fundamentals.loc[~safe, "ticker"]:
                file.write(f"error in screener: skipped ticker {ticker!r}, it is not a valid ticker\n")
        fundamentals = fundamentals[safe].copy()

    columns_to_process = {
        "operating_cash_flow_over_total_assets_last_10years": "operating_cash_flow_over_total_assets_last_year",
        "market_cap_over_operating_cash_flow_last_10years": "market_cap_over_operating_cash_flow_last_year",
        "net_cash_for_investments_over_operating_cash_flow_last_10years": "net_cash_for_investments_over_operating_cash_flow_last_year",
        "debt_service_over_operating_cash_flow_last_10years": "debt_service_over_operating_cash_flow_last_year",
        "market_cap_to_sales_last_10years": "market_cap_to_sales_last_year"
    }

    for column in columns_to_process:
        new_column = columns_to_process[column]

        fundamentals[new_column] = fundamentals[column].apply(extract_last)

    result_1 = high_priority_screen(fundamentals, "operating_cash_flow_over_total_assets", 0.1, float('inf'))
    result_2 = high_priority_screen(result_1, "market_cap_over_operating_cash_flow", 0, 30)
    result_3 = low_priority_screen(result_2, "net_cash_for_investments_over_operating_cash_flow", -.2, float('inf'))
    result_4 = low_priority_screen(result_3, "debt_service_over_operating_cash_flow", 0, .5)
    result_5 = low_priority_screen(result_4, "market_cap_to_sales", 0, 20)

    result_5.to_csv('sec_data/screen_results.csv', index=False)

    os.makedirs(PER_TICKER_DIR, exist_ok=True)
    for old_file in glob.glob(os.path.join(PER_TICKER_DIR, "*.csv")):
        os.remove(old_file)
    for index, row in result_5.iterrows():
        row_df = result_5.loc[[index]]
        ticker = row['ticker']
        row_df.to_csv(os.path.join(PER_TICKER_DIR, f"{ticker}.csv"), index=False)

    print('Screen complete. Check results.')


if __name__ == "__main__":
    main()
