from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time
import json
import traceback
import sys

""" TODO: 
1) Plan the filter chain for screening critical and noncritical, keeping noncritical NaNs but not critical NaNs
2) Write function to calculate ratios based on raw data in dataframe
3) Setup MongoDB locally to hold our pandas dataframe
4) Automate the whole scripting process with Cronjob to run every month (the requests take 6.2 hours approx)
"""

""" Issues:
there are a few companies like Amazon (CIK 1018724) where there is no value in the sec database for "Liabilities". Instead there is a "LiabilitiesNoncurrent" and "LiabilitiesCurrent". CIK 1652044 has no "CostOfGoodsAndServicesSold". Current assets, yearly share compensation are also common issues. there are also CIKs that represent etp's that don't have financial information. we can account for key errors by keeping the default NaN values, and use a critical and noncritical filter chain. remove NaN in the critical filter but keep it in for the noncritical filter. 
"""

"""
Critical Filter: operating_cash_flow, assets, operating_cash_flow_over_total_assets, 
Noncritical Filter:
"""

# function to get 10ks
def get_data_over_past_10years(dataframe, cik, column_mappings, taxonomy, units):
    for json_name, column_name in column_mappings[taxonomy].items():
        print(f"\t Last 10 years of {column_name.upper()}:")
        try:
            reports_unparsed = edgar.get_company_concept(cik=cik, taxonomy=taxonomy, tag=json_name)
            reports = reports_unparsed["units"][units]
            last_ten_year_values = []
            for report in reports:
                if report["form"] == "10-K":
                    last_ten_year_values.append(report["val"])
            if len(last_ten_year_values) > 10:
                last_ten_year_values = last_ten_year_values[-10:]
            row = dataframe.index.tolist()
            dataframe.at[row[0], column_name] = last_ten_year_values
            print(last_ten_year_values)
        except Exception as e:
            print(e)
            # traceback.print_exc(file=sys.stdout) # this is ok to be commented for now
            pass
        time.sleep(.1)

    #TODO: Get this done to update the rest of the cells with calculations for the rest of the columns
# def calculate_derivative_cells(dataframe, cik):
#     for index in dataframe.index:
#         dataframe.at[row[0]]


# get cik_df
pd.set_option("display.max_columns", None)
edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
cik_df = pd.read_csv('ciks.csv')

# make the result dataframe to build out
result_columns = ["cik", "ticker", "sector", "operating_cash_flow", "free_cash_flow",
                  "net_cash_for_investments_over_operating_cash_flow", "debt_service_over_operating_cash_flow",
                  "current_assets", "total_debt", "operating_cash_flow_over_total_assets", "short_interest",
                  "price_to_sales", "yearly_share_compensation_over_total_shares", "assets",
                  "yearly_share_compensation", "net_cash_for_investments", "debt_service", "net_cash_for_financing",
                  "liabilities", "sales", "shares_outstanding", "payments_for_repurchasing_shares"]
result_df = pd.DataFrame(columns=result_columns)
result_df['cik'] = cik_df.iloc[:, 0].values
result_df.set_index('cik', inplace=True)

# import column names from json
with open('sec_edgar_columnNames.json', 'r') as file:
    column_mappings = json.load(file)

# get the CIKs and add info from each company to result dataframe
cik_list = list(zip(cik_df["cik"], cik_df["ticker"]))
for cik, ticker  in cik_list:
    print("=" * 60)
    print(f"Getting data for CIK:{cik} TICKER: {ticker}")
    get_data_over_past_10years(result_df, cik, column_mappings, "us-gaap", "USD")
    print("=" * 60)
    time.sleep(.1)

# test
# pprint.pprint(edgar.get_company_facts(cik="320193"))

print(result_df)
