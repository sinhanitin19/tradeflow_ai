from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter


def main():
    settings = Settings()
    adapter = ZerodhaKiteAdapter(settings)

    # Common symbols that usually work
    symbols = [
        "NSE:NIFTY 50",
        "NSE:NIFTY BANK",
    ]

    for sym in symbols:
        try:
            price = adapter.ltp(sym)
            print(f"LTP OK → {sym} = {price}")
        except Exception as e:
            print(f"LTP FAILED → {sym}: {e}")


if __name__ == "__main__":
    main()
