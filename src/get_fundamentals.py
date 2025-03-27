from sec_edgar_api import EdgarClient
import pandas as pd
import pprint

edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
df = pd.read_csv('ciks.csv')

cik_list = df['CIKs'].tolist()
for cik in cik_list:
    pass

pprint.pprint(edgar.get_company_facts(cik="320193"))


# facts -> us-gaap -> Net Cash Provided,