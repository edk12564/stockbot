from sec_edgar_api import EdgarClient
import pandas as pd
import pprint
import time
import json
import traceback
import sys
import numpy as np

""" TODO: 
1) Plan the filter chain for screening critical and noncritical, keeping noncritical NaNs but not critical NaNs
2) Write function to calculate ratios based on raw data in dataframe
3) Write market cap data to csv with CIKs or Tickers. Push into dataframe. (TODO)
4) Write screener using fundamentals data
4) Write pandas dataframe to a csv
5) Automate the whole scripting process with Cronjob to run every month (the requests take 6.2 hours for fundamentals and 2.7 hours for market caps)
6) Make the fundamentals and screen_results csvs have past 10 years in their columns. This will better inform deepseek about your information. 
"""

""" Issues:
1) there are a few companies like Amazon (CIK 1018724) where there is no value in the sec database for "Liabilities". Instead there is a "LiabilitiesNoncurrent" and "LiabilitiesCurrent". CIK 1652044 has no "CostOfGoodsAndServicesSold". Current assets, yearly share compensation are also common issues. there are also CIKs that represent etp's that don't have financial information. we can account for key errors by keeping the default NaN values, and use a critical and noncritical filter chain. remove NaN in the critical filter but keep it in for the noncritical filter. 
2) there are companies like REED's (CIK 1140215) where "PaymentsForRepurchaseOfCommonStock" has multiple entries for the same fiscal year for 10-Ks. The filing date looks right but the fy field is wrong. Sometimes there are doubles for the same filing date. Not sure if we can trust this data. Leave this out for now.
3) sharebased compensation is also not matching with real 10-Ks. 
4) Some tickers give 403 errors from finnhub (fixed)
5) pandas giving "must have equal length keys and values when setting with an iterable". thought .at fixed this but it doesn't. swapped to .iat[] for storing arrays in cells. 
6) merging the market_cap_df and result_df was causing issues because the columns existed in both. fixed that by removing market_cap and ticker from result_df initially. 
7) some companies like googl just dont work for some reason. i get the iat error but not sure why. i figured it out. it gives the iat error when you are trying to put in an empty array. the fact is, alot of companies have different field names in their companyconcepts json. googl doesn't have 
8) free cash flow and operating cash flow over total assets are missing from fundamentals.csv. fixed operating cash flow issue by adding it to the mappings. free cash flow can be added too by finding the correct field but not critical.
9) there is a random number at the end of every row that doesn't seem to belong to a column. this is the market cap from merging. I might have fixed this by adding market_cap back into the batch_df columns but i'm not sure until I run get_fundamentals again. so lets hard write it in for now. it didnt fix it, but i did the extra step of using update() instead of merge(). 
10) screener was shifting values over but that was because market_cap didnt exist. fixed that but check one more time if number 9 works without hard writing the column name.
"""

"""
Critical Filters: operating_cash_flow_over_total_assets, market_cap_over_operating_cash_flow
Noncritical Filters: net_cash_for_investments_over_operating_cash_flow, debt_service_over_operating_cash_flow, market_cap_to_sales
"""


# need to account for market cap data which is a single float instead of a list

# function to get 10ks
def get_data_over_past_10years(dataframe, cik, column_mappings, taxonomy, units):
    for json_name, column_name in column_mappings[taxonomy][units].items():
        print(f"\t Last 10 years of {column_name.upper()}:")
        try:
            reports_unparsed = edgar.get_company_concept(cik=cik, taxonomy=taxonomy, tag=json_name)
            reports = reports_unparsed["units"][units]
            last_ten_year_values = []
            for report in reports:
                try:
                    if report["form"] == "10-K":
                        last_ten_year_values.append(report["val"])
                except Exception as e:
                    last_ten_year_values.append(np.nan)
                    print(e)
            if len(last_ten_year_values) > 10:
                last_ten_year_values = last_ten_year_values[-10:]
            row_pos = dataframe.index.get_loc(cik)
            col_pos = dataframe.columns.get_loc(column_name)
            dataframe.iat[row_pos, col_pos] = last_ten_year_values
            print(last_ten_year_values)
        except Exception as e:
            # print(e)
            # traceback.print_exc(file=sys.stdout) # this is ok to be commented for now
            pass
        time.sleep(.1)


# for every cik, update every column in a list of derivative values with some calculation. you need a mapping for column to its calculation for every item in the derivative values list.
def calculate_derivative_cells(dataframe, cik, calculation_mappings):
    for column, calculation_items in calculation_mappings.items():
        try:
            print("Calculating derivative cells for " + column.upper())
            row_pos = dataframe.index.get_loc(cik)
            col_pos_num = dataframe.columns.get_loc(calculation_items[0])
            col_pos_den = dataframe.columns.get_loc(calculation_items[1])
            numerator_array = dataframe.iat[row_pos, col_pos_num]
            denominator_array = dataframe.iat[row_pos, col_pos_den]

            # check if the value is a single value instead of an array. in that case, make an array of 10 of those values
            if isinstance(numerator_array, (float, int)) or isinstance(denominator_array, (float, int)):
                print(f"Single value detected for {column}")
                if isinstance(numerator_array, (float, int)):
                    if pd.isna(numerator_array):
                        numerator_array = [np.nan] * 10
                        print(numerator_array)
                        continue
                    else:
                        numerator_array = [numerator_array] * 10
                        print(numerator_array)
                if isinstance(denominator_array, (float, int)) or not denominator_array:
                    if pd.isna(denominator_array):
                        denominator_array = [np.nan] * 10
                        print(denominator_array)
                        continue
                    else:
                        denominator_array = [denominator_array] * 10
                        print(denominator_array)

            entries = min(len(numerator_array), len(denominator_array))
            result = []
            for i in range(entries):
                if pd.isna(denominator_array[i]) or pd.isna(numerator_array[i]) or denominator_array[i] == 0:
                    result.append(np.nan)
                else:
                    result.append(numerator_array[i] / denominator_array[i])
            print(result)
            row_pos_final = dataframe.index.get_loc(cik)
            col_pos_final = dataframe.columns.get_loc(column)
            dataframe.iat[row_pos_final, col_pos_final] = result
        except Exception as e:
            print(e)
            dataframe.at[cik, column] = np.nan
            with open('error.txt', 'a') as file:
                file.write(f"error in get_fundamentals in calculate_derivative_cells:\n, {e}, \n")


# def get_sector(dataframe, cik):
#     pass

# get cik_df
pd.set_option("display.max_columns", None)
edgar = EdgarClient(user_agent='edward.kang12@gmail.com')
cik_df = pd.read_csv('sec_data/ciks.csv')

# make the result dataframe to build out
result_columns = ["cik", "ticker", "operating_cash_flow_last_10years", "free_cash_flow_last_10years",
                  "net_cash_for_investments_over_operating_cash_flow_last_10years", "debt_service_over_operating_cash_flow_last_10years",
                  "current_assets_last_10years", "total_debt_last_10years", "operating_cash_flow_over_total_assets_last_10years",
                  "market_cap_to_sales_last_10years", "assets_last_10years",
                  "net_cash_for_investments_last_10years", "debt_service_last_10years", "net_cash_for_financing_last_10years",
                  "liabilities_last_10years", "sales_last_10years", "shares_outstanding", "market_cap_over_operating_cash_flow_last_10years", "market_cap"]
result_df = pd.DataFrame(columns=result_columns)
result_df['cik'] = cik_df.iloc[:, 0].values
result_df.set_index('cik', inplace=True)

# import column names from json
with open('edgar_column_mappings.json', 'r') as file:
    column_mappings = json.load(file)

with open('fundamentals_derivative_mapping.json', 'r') as file:
    calculation_mappings = json.load(file)

market_cap_df = pd.read_csv('sec_data/market_cap_data.csv')
market_cap_df.set_index('cik', inplace=True)
# handle duplicate ciks in market_cap_df
market_cap_df = market_cap_df[~market_cap_df.index.duplicated(keep='first')]

# Create the fundamentals.csv file with headers
with open('sec_data/fundamentals.csv', 'w') as f:
    header_columns = ['cik'] + list(result_df.columns)
    f.write(','.join(header_columns) + '\n')

# Process CIKs in batches of 10
batch_size = 10
cik_list = list(zip(cik_df["cik"], cik_df["ticker"]))
total_ciks = len(cik_list)
batch_count = (total_ciks + batch_size - 1) // batch_size

for batch_num in range(batch_count):
    print(f"Processing batch {batch_num + 1} of {batch_count}")

    # Get the current batch of CIKs
    start = batch_num * batch_size
    end = min(start + batch_size, total_ciks)
    current_batch = cik_list[start:end]

    # Create a temporary DataFrame for this batch
    batch_columns = list(result_df.columns)
    batch_df = pd.DataFrame(columns=batch_columns)
    batch_df['cik'] = [cik for cik, ticker in current_batch]
    batch_df['ticker'] = [ticker for cik, ticker in current_batch]
    batch_df.set_index('cik', inplace=True)

    # # Merge market cap data for this batch
    # batch_df = batch_df.merge(
    #     market_cap_df[['market_cap']],
    #     left_index=True,
    #     right_index=True,
    #     how='left'
    # )
    batch_df.update(market_cap_df)

    # Process each company in the batch
    for cik, ticker in current_batch:
        print("=" * 60)
        print(f"Getting data for CIK:{cik} TICKER: {ticker}")
        get_data_over_past_10years(batch_df, cik, column_mappings, "us-gaap", "USD")
        get_data_over_past_10years(batch_df, cik, column_mappings, "us-gaap", "shares")
        calculate_derivative_cells(batch_df, cik, calculation_mappings)
        # get_sector(batch_df, cik)
        print("=" * 60)
        time.sleep(.1)

    # Write the batch to the CSV file
    batch_df.to_csv('sec_data/fundamentals.csv', mode='a', header=False)

    # Free up memory
    del batch_df
    time.sleep(.5)

    print(f"Batch {batch_num + 1} completed and written to fundamentals.csv")
    print(f"Processed {end} of {total_ciks} companies so far")

print("All batches processed successfully!")
