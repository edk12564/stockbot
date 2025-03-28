from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time
import json
import traceback
import sys

# function to get 10ks
def get_yearly_data_over_past_10years_from_sec_edgar(dataframe, cik, column_mappings):
    for json_name, column_name in column_mappings.items():
        debug=True
        if debug:
            print("="*60)
            print(f"Getting last 10 years of {column_name.upper()} for CIK:{cik}")
            print("="*60)
        #fi
        try:
            reports_unparsed = edgar.get_company_concept(cik=cik, taxonomy="us-gaap", tag=json_name)
            reports = reports_unparsed["units"]["USD"]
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
            traceback.print_exc(file=sys.stdout)
            pass
        time.sleep(1)

pd.set_option("display.max_columns", None)
edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
cik_df = pd.read_csv('ciks.csv')

# make the result dataframe to build out
result_columns = ["cik", "ticker", "sector", "operating_cash_flow", "free_cash_flow","net_cash_for_investments_over_operating_cash_flow", "debt_service_over_operating_cash_flow", "current_assets", "total_debt", "operating_cash_flow_over_total_assets", "short_interest", "price_to_sales", "yearly_share_compensation_over_total_shares", "assets", "yearly_share_compensation", "net_cash_for_investments", "debt_service"]
result_df = pd.DataFrame(columns = result_columns)
result_df['cik'] = cik_df.iloc[:, 0].values
result_df.set_index('cik', inplace=True)

# import column names from json
with open('sec_edgar_columnNames.json', 'r') as file:
    column_mappings = json.load(file)

# get the CIKs and add info from each company to result dataframe
cik_list = cik_df["cik"].tolist()
for cik in cik_list:
    # get current assets
    get_yearly_data_over_past_10years_from_sec_edgar(result_df, cik, column_mappings)
    time.sleep(1)

    # get capex
    # try:
    #     current_assets_reports_unparsed = edgar.get_company_concept(cik=cik, taxonomy="us-gaap",
    #                           tag="Net Cash Provided By (Used In) Investing Activities")
    #     current_assets_reports = current_assets_reports_unparsed["units"]["USD"]
    #     last_ten_year_current_assets_values = []
    #     for report in current_assets_reports:
    #         if report["form"] == "10-K":
    #             last_ten_year_current_assets_values.append(report["val"])
    #     if len(last_ten_year_current_assets_values) > 10:
    #         last_ten_year_current_assets_values = last_ten_year_current_assets_values[-10:]
    #     empty_cell_index_current_assets = result_df.index[result_df['cik'] == cik].tolist()
    #     if empty_cell_index_current_assets:
    #         result_df.at[empty_cell_index_current_assets[0], 'current_assets'] = last_ten_year_current_assets_values
    #     print(last_ten_year_current_assets_values)
    # except:
    #     pass
    # # get debt service
    # edgar.get_company_concept(cik=cik, taxonomy="us-gaap", tag="InteresPaid")
    # time.sleep(1)
    # # get share compensation
    # edgar.get_company_concept(cik=cik, taxonomy="us-gaap", tag="ShareBasedCompensation")
    # time.sleep(1)
    # # get assets
    # edgar.get_company_concept(cik=cik, taxonomy="us-gaap", tag="Assets")
    time.sleep(1)
# test
# pprint.pprint(edgar.get_company_facts(cik="320193"))


print(result_df)