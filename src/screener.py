import pandas as pd
import ast

"""
1) Read the fundamentals df.
2) Screen for certain ratios writing functions for each column screen.
3) Test and produce to another csv.
"""

def high_priority_screen(dataframe, column, limit, operator):
    if operator == '>':
        result = fundamentals[fundamentals[f"{column}_last"] > limit]
    elif operator == '<':
        result = fundamentals[fundamentals[f"{column}_last"] < limit]
    elif operator == '==':
        return "== is not a valid operator. Use > or <."
    elif operator == '!=':
        return "!= is not a valid operator. Use > or <."
    elif operator == '>=':
        return ">= is not a valid operator. Use > or <."
    elif operator == '<=':
        return "<= is not a valid operator. Use > or <."
    else:
        return "That is not a valid operator. Use > or <."

    return result

def low_priority_screen(dataframe, column, limit, operator):
    if operator == '>':
        result = dataframe[dataframe[f"{column}_last"] > limit]
    elif operator == '<':
        result = dataframe[dataframe[f"{column}_last"] < limit]
    elif operator == '==':
        return "== is not a valid operator. Use > or <."
    elif operator == '!=':
        return "!= is not a valid operator. Use > or <."
    elif operator == '>=':
        return ">= is not a valid operator. Use > or <."
    elif operator == '<=':
        return "<= is not a valid operator. Use > or <."
    else:
        return "That is not a valid operator. Use > or <."

    nan_results = fundamentals[fundamentals[f"{column}_last"].isnull()]
    result = pd.concat([result, nan_results])

    return result

fundamentals = pd.read_csv("sec_data/fundamentals.csv")

columns_to_process = [
    "operating_cash_flow_over_total_assets",
    "market_cap_over_operating_cash_flow",
    "net_cash_for_investments_over_operating_cash_flow",
    "debt_service_over_operating_cash_flow",
    "market_cap_to_sales"
]

for column in columns_to_process:
    new_column = f"{column}_last"

    def extract_last(value_str):
        try:
            if pd.isna(value_str):
                return float('nan')
            value_list = ast.literal_eval(value_str)
            return value_list[-1] if value_list else float('nan')
        except (ValueError, SyntaxError):
            return float('nan')

    fundamentals[new_column] = fundamentals[column].apply(extract_last)

result_1 = high_priority_screen(fundamentals, "operating_cash_flow_over_total_assets", .1, ">")
result_2 = high_priority_screen(fundamentals, "market_cap_over_operating_cash_flow", 40, "<")
result_3 = low_priority_screen(result_2, "net_cash_for_investments_over_operating_cash_flow", -.2, ">")
result_4 = low_priority_screen(result_3, "debt_service_over_operating_cash_flow", .2, "<")
result_5 = low_priority_screen(result_4, "market_cap_to_sales", 20, "<")

result_5.to_csv('sec_data/screen_results.csv', index=False)
