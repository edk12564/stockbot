from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time
import json
import traceback
import sys

# Issues:
# there are a few companies like Amazon (CIK 1018724) where there is no value in the sec database for "Liabilities". Instead there is a "LiabilitiesNoncurrent" and "LiabilitiesCurrent". CIK 1652044 has no "CostOfGoodsAndServicesSold". Current assets, yearly share compensation are also common issues.
# there are also CIKs that represent etp's that don't have financial information.
# we can account for key errors by keep the default NaN values

# function to get 10ks
def get_data_over_past_10years(dataframe, cik, column_mappings, taxonomy,units, debug):
    for json_name, column_name in column_mappings[taxonomy].items():
        if debug:
            print("=" * 60)
            print(f"Getting last 10 years of {column_name.upper()} for CIK:{cik}")
        try:
            reports_unparsed = edgar.get_company_concept(cik=cik, taxonomy=taxonomy, tag=json_name)

            # check if units are right
            parsed_unit = list(reports_unparsed["units"].keys())[0]
            print(f"Unit is {parsed_unit}")
            if parsed_unit == 'shares':
                print("Share is unit")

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
            # traceback.print_exc(file=sys.stdout)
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
                  "liabilities", "sales", "shares_outstanding"]
result_df = pd.DataFrame(columns=result_columns)
result_df['cik'] = cik_df.iloc[:, 0].values
result_df.set_index('cik', inplace=True)

# import column names from json
with open('sec_edgar_columnNames.json', 'r') as file:
    column_mappings = json.load(file)

# get the CIKs and add info from each company to result dataframe
cik_list = cik_df["cik"].tolist()
for cik in cik_list[:10]:
    get_data_over_past_10years(result_df, cik, column_mappings, "us-gaap", "USD", True)
    # calculate_derivative_cells(result_df, cik)
    time.sleep(.1)



# test
# pprint.pprint(edgar.get_company_facts(cik="320193"))


print(result_df)
