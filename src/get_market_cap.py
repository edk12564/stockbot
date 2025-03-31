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
import requests

# 1) clear the file at the beginning of your script
# 2) run in batches and read/update your file as you go
# 3) if there is an api error, wait 5 seconds and recall the api with the batch/start number

def get_market_cap(btch, cik_tickerr_df, error_counter):
    try:
        if btch > len(cik_tickerr_df) // 10:
            return

        market_cap_df = pd.read_csv('market_cap_data.csv')
        start = btch * 10
        end = min(start + 10, len(cik_tickerr_df))
        current_cik = -1

        # get market caps
        market_caps = []
        cik_ticker_list = list(zip(cik_tickerr_df["cik"].iloc[start:end], cik_tickerr_df["ticker"].iloc[start:end]))
        for cik, ticker in cik_ticker_list:
            current_cik = cik
            data = finnhub_client.company_basic_financials(symbol=ticker, metric="all")
            if "metric" in data and "marketCapitalization" in data["metric"]:
                market_cap = data["metric"]["marketCapitalization"] * 1000000
                market_caps.append(market_cap)
                print(f"Market Cap for {ticker}: ${market_cap}")
            else:
                print("Market Cap data not found")
                market_caps.append(float("nan"))
            time.sleep(1)

        # append batch_df to current market_cap_df
        batch_df = pd.DataFrame()
        batch_df["cik"] = cik_tickerr_df["cik"].iloc[start: end]
        batch_df["ticker"] = cik_tickerr_df["ticker"].iloc[start: end]
        batch_df["market_cap"] = market_caps
        market_cap_df = pd.concat([market_cap_df, batch_df])
        market_cap_df.to_csv("market_cap_data.csv", index=False)

    except Exception as e:
        if "403" in str(e):
            print("Received 403 Forbidden error - continuing anyway")
            pass
        elif error_counter < 5:
            print(e)
            time.sleep(1)
            get_market_cap(btch, cik_tickerr_df)
            error_counter += 1
        else:
            error_counter = 0
            with open('error.txt', 'a') as file:
                file.write(f"{e}, {current_cik}\n")


# clear the market_cap_data.csv file but keep headers
df_header = pd.read_csv('market_cap_data.csv', nrows=0)
df_header.to_csv('market_cap_data.csv', index=False)

finnhub_client = finnhub.Client(api_key="cvinjrhr01qijvgjgtk0cvinjrhr01qijvgjgtkg")

cik_ticker_df = pd.read_csv('ciks.csv')
batch = 706

while batch <= len(cik_ticker_df) // 10:
    get_market_cap(batch, cik_ticker_df,0)
    batch += 1


"""
Removed the below from ciks.cvs to see if there is something in here that is causing issues. I'm not sure what it is. The ethereum trust seems likely but there are many crypto funds in the elsewhere that worked.

0001009759,CGEH,"Capstone Green Energy Holdings, Inc."
0001837493,IINNW,Inspira Technologies OXY B.H.N. Ltd
0001725210,ETHE,Grayscale Ethereum Trust ETF
0001748945,HZEN,Grayscale Horizen Trust (ZEN)
0002034334,AACB,Artius II Acquisition Inc.
0000933738,ENGCQ,ENGLOBAL CORP
0001756404,PDSRX,Principal Real Asset Fund
0001871181,FOFA,"FAMILY OFFICE OF AMERICA, INC."
0001753681,BYLT,Elite Performance Holding Corp
0002028177,YOUL,Youlife Group Inc.
0001690437,BAR,GraniteShares Gold Trust
"""