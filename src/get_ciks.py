"""Pipeline step 1. Gets the list of US companies from the SEC.

Writes one row for each ticker to sec_data/ciks.csv.
"""

import os

import pandas as pd
import requests
import json

from config import require

def main():
    """Download the SEC company list and save it. Stop with an error when the download fails."""
    url = "https://www.sec.gov/files/company_tickers.json"
    headers = {
        'User-Agent': require("SEC_USER_AGENT")
    }

    response = requests.get(url, headers=headers, timeout=30)

    if response.status_code == 200:
        data = response.json()

        companies = []
        for key, company in data.items():
            companies.append({
                'cik': company['cik_str'],
                'ticker': company['ticker'],
                'company_name': company['title']
            })

        df = pd.DataFrame(companies)
        df['cik'] = df['cik'].apply(lambda x: str(x).zfill(10))
        os.makedirs('sec_data', exist_ok=True)
        df.to_csv('sec_data/ciks.csv', index=False)

        print(f"Successfully saved {len(df)} companies to ciks.csv")

    else:
        print(f"Error: {response.status_code}")
        print(response.text)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
