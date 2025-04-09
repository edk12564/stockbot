import pandas as pd
import ast

"""
1) Read the fundamentals df.
2) Screen for certain ratios writing functions for each column screen.
3) Test and produce to another csv.
"""

"""
Issues:
1) Screener is outputting weird results.  
2) Need to implment lower and upper bound instead of limits.
"""

def high_priority_screen(dataframe, column, lower, upper):
    result = dataframe[dataframe[f"{column}_last_year"] >= lower]
    result2 = result[result[f"{column}_last_year"] <= upper]
    return result2

def low_priority_screen(dataframe, column, lower, upper):
    result = dataframe[dataframe[f"{column}_last_year"] >= lower]
    result2 = result[result[f"{column}_last_year"] <= upper]
    return result2

    # nan_results = fundamentals[fundamentals[f"{column}_last"].isnull()]
    # result = pd.concat([result, nan_results])

fundamentals = pd.read_csv("sec_data/fundamentals.csv")

columns_to_process = {
    "operating_cash_flow_over_total_assets_last_10years": "operating_cash_flow_over_total_assets_last_year",
    "market_cap_over_operating_cash_flow_last_10years": "market_cap_over_operating_cash_flow_last_year",
    "net_cash_for_investments_over_operating_cash_flow_last_10years": "net_cash_for_investments_over_operating_cash_flow_last_year",
    "debt_service_over_operating_cash_flow_last_10years": "debt_service_over_operating_cash_flow_last_year",
    "market_cap_to_sales_last_10years": "market_cap_to_sales_last_year"
}

for column in columns_to_process:
    new_column = columns_to_process[column]

    def extract_last(value_str):
        try:
            if pd.isna(value_str):
                return float('nan')
            value_list = ast.literal_eval(value_str)
            return value_list[-1] if value_list else float('nan')
        except (ValueError, SyntaxError):
            return float('nan')

    fundamentals[new_column] = fundamentals[column].apply(extract_last)

result_1 = high_priority_screen(fundamentals, "operating_cash_flow_over_total_assets", 0.2, float('inf'))
result_2 = high_priority_screen(result_1, "market_cap_over_operating_cash_flow", 0, 10)
result_3 = low_priority_screen(result_2, "net_cash_for_investments_over_operating_cash_flow", -.2, float('inf'))
result_4 = low_priority_screen(result_3, "debt_service_over_operating_cash_flow", 0, .2)
result_5 = low_priority_screen(result_4, "market_cap_to_sales", 0, 10)

result_5.to_csv('sec_data/screen_results.csv', index=False)

for index, row in result_5.iterrows():
    row_df = result_5.loc[[index]]
    ticker = row['ticker']
    row_df.to_csv(f"sec_data/screened_company_fundamentals/{ticker}.csv", index=False)

print('Screen complete. Check results.')