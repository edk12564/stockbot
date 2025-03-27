from sec_edgar_api import EdgarClient
import pandas as pd

edgar = EdgarClient(user_agent='nduc6599@gmail.com')
frames = edgar.get_frames(
    taxonomy="us-gaap",
    tag="Assets",
    unit="USD",
    year="2023",
    quarter=4,
    instantaneous=True)  # This gives 6000 companies

submission = edgar.get_submissions(cik="320193")
ciks = []

data = frames.get('data')
for company in data:
    ciks.append(company['cik'])

print(ciks)
concept = edgar.get_company_concept(cik="320193", taxonomy="us-gaap", tag="AccountsPayableCurrent")
facts = edgar.get_company_facts(cik="320193")

# write local csv of all CIKs
columns = ["CIKs"]
df = pd.DataFrame(ciks, columns=columns)
df.to_csv("ciks.csv", index=False)
