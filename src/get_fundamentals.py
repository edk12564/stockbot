from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time

edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
cik_df = pd.read_csv('ciks.csv')

# make the result dataframe to build out
result_columns = ["cik", "ticker", "sector", "operating_cash_flow", "free_cash_flow","net_cash_for_investments_over_operating_cash_flow", "debt_service_over_operating_cash_flow", "current_assets", "total_debt", "operating_cash_flow_over_total_assets", "short_interest", "price_to_sales", "quarterly_share_compensation_over_total_shares"]
result_df = pd.DataFrame(columns = result_columns)
result_df['cik'] = cik_df.iloc[:, 0].values

print(result_df)

# get the CIKs and add info from each company to result dataframe
cik_list = cik_df['CIKs'].tolist()
for cik in cik_list:
    time.sleep(1)
    # get current assets
    edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="AssetsCurrent")
    # get capex
    edgar.get_company_concept(cik="320193", taxonomy="us-gaap",
                              tag="Net Cash Provided By (Used In) Investing Activities")
    # get debt service
    edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="InteresPaid")
    # get share compensation
    edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="ShareBasedCompensation")
    # get assets
    edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="Assets")

# test
pprint.pprint(edgar.get_company_facts(cik="320193"))