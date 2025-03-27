from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time

edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
df = pd.read_csv('ciks.csv')

# make the result dataframe to build out
result_columns = ["sector","price_to_sales", "operating_cash_flow", "free_cash_flow","net_cash_for_investments_over_operating_cash_flow", "current_assets", "total_debt", "short_interest", "debt_service_over_operating_cash_flow", "quarterly_share_compensation_over_total_shares", "operating_cash_flow_over_total_assets"]
result_df = pd.DataFrame()

# get the CIKs and add info from each company to result dataframe
cik_list = df['CIKs'].tolist()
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



# facts -> us-gaap -> Net Cash Provided By (Used In) Investing Activities, InterestPaid, ShareBasedCompensation, Assets