import yfinance as yf

data = yf.Ticker("AMZN")

#yf.Market.status
#print(data.history(period="1mo"))
all_data = data.info
for key, value in all_data.items():
    print(f"{key}: {value}")
