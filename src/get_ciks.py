#from sec_edgar_api import EdgarClient
import pandas as pd
# from sec_cik_mapper import StockMapper
import requests
import json

# edgar = EdgarClient(user_agent='nduc6599@gmail.com')
# frames = edgar.get_frames(
#     taxonomy="us-gaap",
#     tag="Assets",
#     unit="USD",
#     year="2025",
#     quarter=1,
#     instantaneous=True)  # This gives 6000 companies
#
# submission = edgar.get_submissions(cik="320193")
# ciks = []
#
# data = frames.get('data')
# print(data)
# for company in data:
#     ciks.append(company['cik'])
#
# print(ciks)
# concept = edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="AccountsPayableCurrent")
# facts = edgar.get_company_facts(cik="320193")
#
# # write local csv of all CIKs
# columns = ["cik"]
# df = pd.DataFrame(ciks, columns=columns)
# df.to_csv("ciks.csv", index=False)

# # Initialize the StockMapper
# mapper = StockMapper()
#
# # Get all CIKs
# cik_list = list(mapper.cik_to_tickers.keys())
#
# # Convert the CIKs to a DataFrame
# df = pd.DataFrame(cik_list, columns=["cik"])
#
# # Save the DataFrame to a CSV file
# df.to_csv("ciks.csv", index=False)

url = "https://www.sec.gov/files/company_tickers.json"
headers = {
    'User-Agent': 'edward.kang12@gmail.com'  # SEC requests that you identify yourself
}

response = requests.get(url, headers=headers)

# Check if the request was successful
if response.status_code == 200:
    # Parse the JSON data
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
    df.to_csv('ciks.csv', index=False)

    print(f"Successfully saved {len(df)} companies to sec_companies.csv")

else:
    print(f"Error: {response.status_code}")
    print(response.text)
