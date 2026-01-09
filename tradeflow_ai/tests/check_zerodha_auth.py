from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter

def main():
    s = Settings()

    print("API_KEY present:", bool(s.zerodha_api_key))
    print("API_SECRET present:", bool(s.zerodha_api_secret))
    print("ACCESS_TOKEN present:", bool(s.zerodha_access_token))
    if s.zerodha_access_token:
        print("ACCESS_TOKEN prefix:", s.zerodha_access_token[:6], "... len=", len(s.zerodha_access_token))

    z = ZerodhaKiteAdapter(s)

    # This call will immediately validate api_key + access_token.
    profile = z.kite.profile()
    print("\n✅ AUTH OK. Profile:")
    print(profile)

if __name__ == "__main__":
    main()
