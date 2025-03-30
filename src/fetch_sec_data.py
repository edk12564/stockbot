import pandas as pd
import json
import requests
import time
from datetime import datetime, timedelta
import os

# Read the CIKs and column mappings
ciks_df = pd.read_csv('ciks.csv')
# Only take the first 10 companies for testing
ciks_df = ciks_df.head(10)
with open('sec_edgar_key_to_column_names.json', 'r') as f:
    column_mappings = json.load(f)

# Create output directory if it doesn't exist
os.makedirs('sec_data', exist_ok=True)

# SEC EDGAR API base URL
BASE_URL = "https://data.sec.gov/api"

def get_last_n_years_data(values, n_years=10):
    """
    Get the last n years of data from a list of values
    """
    if not values:
        return []
    
    # Calculate cutoff date
    cutoff_date = (datetime.now() - timedelta(days=n_years*365)).strftime('%Y-%m-%d')
    
    # Filter and sort values by date
    historical_values = []
    for value in values:
        end_date = value.get('end', '')
        if end_date >= cutoff_date:
            historical_values.append({
                'value': value.get('val'),
                'end_date': end_date,
                'form': value.get('form', ''),
                'filed_date': value.get('filed', '')
            })
    
    # Sort by end date
    return sorted(historical_values, key=lambda x: x['end_date'], reverse=True)

def fetch_company_data(cik, ticker):
    """
    Fetch historical financial data for a company using the SEC EDGAR API
    """
    try:
        # Format CIK to 10 digits with leading zeros
        formatted_cik = str(cik).zfill(10)
        
        # Construct the API URL
        url = f"{BASE_URL}/xbrl/companyfacts/CIK{formatted_cik}.json"
        
        # Add headers as required by SEC
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        # Make the request
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        # Parse the response
        data = response.json()
        
        # Extract relevant financial data with history
        financial_data = {}
        for sec_name, our_name in column_mappings.items():
            if sec_name in data.get('facts', {}).get('us-gaap', {}):
                values = data['facts']['us-gaap'][sec_name].get('units', {}).get('USD', [])
                historical_values = get_last_n_years_data(values)
                if historical_values:
                    financial_data[our_name] = historical_values
        
        return financial_data
    
    except Exception as e:
        print(f"Error fetching data for {ticker} (CIK: {cik}): {str(e)}")
        return None

def create_time_series_dataframes(results):
    """
    Convert the results into separate DataFrames for each metric
    """
    metric_dfs = {}
    
    # Get all unique metrics
    all_metrics = set()
    for company_data in results:
        all_metrics.update(company_data['financial_data'].keys())
    
    # Create a DataFrame for each metric
    for metric in all_metrics:
        data_list = []
        for company_data in results:
            ticker = company_data['ticker']
            company_name = company_data['company_name']
            metric_values = company_data['financial_data'].get(metric, [])
            
            for value in metric_values:
                data_list.append({
                    'ticker': ticker,
                    'company_name': company_name,
                    'cik': company_data['cik'],
                    'value': value['value'],
                    'end_date': value['end_date'],
                    'form': value['form'],
                    'filed_date': value['filed_date']
                })
        
        if data_list:
            df = pd.DataFrame(data_list)
            metric_dfs[metric] = df
    
    return metric_dfs

def main():
    # Create a list to store results
    results = []
    
    # Process each company
    for _, row in ciks_df.iterrows():
        cik = row['cik']
        ticker = row['ticker']
        company_name = row['company_name']
        
        print(f"Fetching data for {ticker} ({company_name})...")
        
        # Fetch the data
        financial_data = fetch_company_data(cik, ticker)
        
        if financial_data:
            # Store company data
            company_result = {
                'ticker': ticker,
                'company_name': company_name,
                'cik': cik,
                'financial_data': financial_data
            }
            
            results.append(company_result)
            print(f"Successfully fetched historical data for {ticker}")
        else:
            print(f"No data available for {ticker}")
        
        # Add a delay to respect SEC's rate limits
        time.sleep(0.1)
    
    # Convert results to DataFrames
    if results:
        # Create timestamp for file names
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # Create separate CSV files for each metric
        metric_dfs = create_time_series_dataframes(results)
        
        # Save each metric to a separate CSV file
        for metric, df in metric_dfs.items():
            output_file = f'sec_data/{metric}_{timestamp}.csv'
            df.to_csv(output_file, index=False)
            print(f"Saved {metric} data to {output_file}")
        
        print(f"\nSuccessfully processed {len(results)} companies")
        print(f"Created {len(metric_dfs)} metric files")
    else:
        print("No data was collected!")

if __name__ == "__main__":
    main() 