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
finnhub_client = finnhub.Client(api_key="cvinjrhr01qijvgjgtk0cvinjrhr01qijvgjgtkg")

symbol = "AAPL"

data = finnhub_client.company_basic_financials(symbol="symbol", metric="all")
if "metric" in data and "marketCapitalization" in data["metric"]:
    market_cap = data["metric"]["marketCapitalization"]
    print(f"Market Cap for AAPL: ${market_cap}")
else:
    print("Market Cap data not found")