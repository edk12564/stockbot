import os
import requests
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Get API key from environment variables
api_key = os.getenv("SEC_API_KEY")

# API endpoint
url = "https://api.sec-api.io/full-text-search"

# Request headers with API key
headers = {
    "Authorization": api_key,
    "Content-Type": "application/json"
}

# Example request payload
payload = {
    "query": "apple",
    "formTypes": ["10-K"],
    "startDate": "2020-01-01",
    "endDate": "2023-01-01"
}

# Make the POST request
response = requests.post(url, json=payload, headers=headers)

# Check if the request was successful
if response.status_code == 200:
    data = response.json()
    print("Request successful!")
    print(f"Found {data.get('total', 0)} results")

    # Process the first few results
    for filing in data.get('filings', [])[:3]:
        print(f"Company: {filing.get('companyName')}")
        print(f"Filed: {filing.get('filedAt')}")
        print(f"Form: {filing.get('formType')}")
        print("---")
else:
    print(f"Request failed with status code: {response.status_code}")
    print(response.text)