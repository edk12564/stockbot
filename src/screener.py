import pandas as pd

"""
1) Read the fundamentals df.
2) Screen for certain ratios writing functions for each column screen.
3) Test and produce to another csv.
"""

fundamentals = pd.read_csv("fundamentals.csv")

def high_priority_screen(dataframe, column, limit, operator):
    if operator == '>':
        result = fundamentals[fundamentals[column][-1] > limit]
    elif operator == '<':
        result = fundamentals[fundamentals[column][-1] < limit]
    elif operator == '==':
        return "== is not a valid operator. Use > or <."
    elif operator == '!=':
        return "!= is not a valid operator. Use > or <."
    elif operator == '>=':
        return ">= is not a valid operator. Use > or <."
    elif operator == '<=':
        return "<= is not a valid operator. Use > or <."

    nan_results = fundamentals[fundamentals[column].isnull()]
    result = pd.concat([result, nan_results])

    return result

def low_priority_screen(dataframe, column, limit, operator):
    if operator == '>':
        result = dataframe[dataframe[column][-1] > limit]
    elif operator == '<':
        result = dataframe[dataframe[column][-1] < limit]
    elif operator == '==':
        return "== is not a valid operator. Use > or <."
    elif operator == '!=':
        return "!= is not a valid operator. Use > or <."
    elif operator == '>=':
        return ">= is not a valid operator. Use > or <."
    elif operator == '<=':
        return "<= is not a valid operator. Use > or <."

    return result

result_1 = high_priority_screen(fundamentals, "operating_cash_flow_over_total_assets", .2, ">")
result_2 = high_priority_screen(fundamentals, "market_cap_over_operating_cash_flow", 20, "<")
result_3 = low_priority_screen(fundamentals, "net_cash_for_investments_over_operating_cash_flow", .8, "<")
result_4 = low_priority_screen(fundamentals, "debt_service_over_operating_cash_flow", .2, "<")
result_5 = low_priority_screen(fundamentals, "market_cap_to_sales", 10, "<")
result_6 = low_priority_screen(fundamentals, "yearly_share_compensation_over_total_shares", .05, "<")

result_6.to_csv('screen_results.csv', index=False)

# result_columns = ["cik", "ticker", "sector", "operating_cash_flow", "free_cash_flow",
#                   "net_cash_for_investments_over_operating_cash_flow", "debt_service_over_operating_cash_flow",
#                   "current_assets", "total_debt", "operating_cash_flow_over_total_assets", "short_interest",
#                   "market_cap_to_sales", "yearly_share_compensation_over_total_shares", "assets",
#                   "yearly_share_compensation", "net_cash_for_investments", "debt_service", "net_cash_for_financing",
#                   "liabilities", "sales", "shares_outstanding", "payments_for_repurchasing_shares", "payments_for_repurchasing_shares_over_market_cap", "market_cap"]

# """
# Critical Filters: operating_cash_flow_over_total_assets
# Noncritical Filters: net_cash_for_investments_over_operating_cash_flow, debt_service_over_operating_cash_flow, market_cap_to_sales, yearly_share_compensation_over_total_shares
# """