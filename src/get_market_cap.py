# from polygon import RESTClient
#
# client = RESTClient("RtELpk9Exf_2zYP3VMRJiCCFVF9_fJBR")
#
# grouped = client.get_grouped_daily_aggs(
#     "2025-03-26",
#     adjusted="true",
# )
#
# print(grouped)
# import requests
#
#
# api_key = "cvinjrhr01qijvgjgtk0cvinjrhr01qijvgjgtkg"
# symbol = "AAPL"
#
# url = f"https://finnhub.io/api/v1/stock/metric?symbol={symbol}&metric=marketCapitalization&token={api_key}"
#
# # Make the request
# response = requests.get(url)
#
# if response.status_code == 200:
#     data = response.json()
#     print(data)
#     #market_cap = data["metric"]["marketCapitalization"]
#     #print(f"Market Cap for {symbol}: {market_cap}")
# else:
#     print("Error:", response.status_code, response.text)

import finnhub
import pandas as pd
import time

finnhub_client = finnhub.Client(api_key="cvinjrhr01qijvgjgtk0cvinjrhr01qijvgjgtkg")

cik_ticker_df = pd.read_csv('ciks.csv')
cik_ticker_list = list(zip(cik_ticker_df["cik"], cik_ticker_df["ticker"]))

market_caps = []

for cik, ticker in cik_ticker_list:
    data = finnhub_client.company_basic_financials(symbol=ticker, metric="all")
    if "metric" in data and "marketCapitalization" in data["metric"]:
        market_cap = data["metric"]["marketCapitalization"]
        market_caps.append(market_cap)
        print(f"Market Cap for {ticker}: ${market_cap}")
    else:
        print("Market Cap data not found")
    time.sleep(1)

df = pd.DataFrame()
df["cik"] = cik_ticker_df["cik"]
df["ticker"] = cik_ticker_df["ticker"]
df["market_cap"] = market_caps
df.to_csv("market_cap_data.csv", index=False)