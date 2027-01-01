"""Scratch file, not in the pipeline. Prints the Yahoo Finance info for AMZN."""
import yfinance as yf

data = yf.Ticker("AMZN")

all_data = data.info
for key, value in all_data.items():
    print(f"{key}: {value}")
