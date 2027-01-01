"""Scratch file, not in the pipeline. Gets 10 years of EDGAR data for 10 companies
and writes one CSV per metric to sec_data/.
"""
import pandas as pd
import json
import requests
import time
from datetime import datetime, timedelta
import os

ciks_df = pd.read_csv('ciks.csv')
ciks_df = ciks_df.head(10)
with open('edgar_column_mappings.json', 'r') as f:
    column_mappings = json.load(f)

os.makedirs('sec_data', exist_ok=True)

BASE_URL = "https://data.sec.gov/api"

def get_last_n_years_data(values, n_years=10):
    """Return the values of the last years, newest first."""
    if not values:
        return []
    
    cutoff_date = (datetime.now() - timedelta(days=n_years*365)).strftime('%Y-%m-%d')
    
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
    
    return sorted(historical_values, key=lambda x: x['end_date'], reverse=True)

def fetch_company_data(cik, ticker):
    """Return the financial history of one company from SEC EDGAR, or None on error."""
    try:
        formatted_cik = str(cik).zfill(10)
        
        url = f"{BASE_URL}/xbrl/companyfacts/CIK{formatted_cik}.json"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        data = response.json()
        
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
    """Return one table per metric with the values of all companies."""
    metric_dfs = {}
    
    all_metrics = set()
    for company_data in results:
        all_metrics.update(company_data['financial_data'].keys())
    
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
    """Get the data for each company and write one CSV per metric."""
    results = []
    
    for _, row in ciks_df.iterrows():
        cik = row['cik']
        ticker = row['ticker']
        company_name = row['company_name']
        
        print(f"Fetching data for {ticker} ({company_name})...")
        
        financial_data = fetch_company_data(cik, ticker)
        
        if financial_data:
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
        
        time.sleep(0.1)
    
    if results:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        metric_dfs = create_time_series_dataframes(results)
        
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