import asyncio
from datetime import date, datetime, timedelta, timezone

# Import pipeline components
from tradeflow_ai.news.fetchers import NewsAPIFetcher, RSSFetcher
from tradeflow_ai.news.mapping import SymbolResolver
from tradeflow_ai.news.pipeline import DailyNewsPipeline
from tradeflow_ai.news.sentiment import HeuristicSentimentModel
from tradeflow_ai.news.types import NewsArticle


async def main():
    # ---- CONFIGURATION ----
    NEWSAPI_KEY = ""   # keep empty for now; we’ll use RSS only

    # Build list of fetchers
    fetchers = []

    # If you ever add a NewsAPI key, this will work:
    if NEWSAPI_KEY:
        fetchers.append(NewsAPIFetcher(api_key=NEWSAPI_KEY))

    # Multiple RSS feeds for Indian markets
    fetchers.extend([
        RSSFetcher("https://www.moneycontrol.com/rss/latestnews.xml", "moneycontrol"),
        RSSFetcher("https://www.business-standard.com/rss/markets-106.rss", "business-standard"),
        RSSFetcher("https://www.livemint.com/rss/markets", "livemint"),
        RSSFetcher("https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms", "et-companies"),
        RSSFetcher("https://economictimes.indiatimes.com/markets/rssfeeds/55646157.cms", "et-markets-global"),
    ])

    # ---- SYMBOL MAPPING ----
    alias_to_symbol = {
        "reliance": "RELIANCE",
        "reliance industries": "RELIANCE",
        "hdfc bank": "HDFCBANK",
        "icici bank": "ICICIBANK",
        "infosys": "INFY",
        "tcs": "TCS",
        "tata consultancy": "TCS",
        "airtel": "BHARTIARTL",
        "bharti airtel": "BHARTIARTL",
        "maruti": "MARUTI",
        "maruti suzuki": "MARUTI",
        "larsen": "LT",
        "l&t": "LT",
        "hul": "HINDUNILVR",
        "hindustan unilever": "HINDUNILVR",
        "sbi": "SBIN",
        "state bank of india": "SBIN",
        "axis bank": "AXISBANK",
        "kotak mahindra bank": "KOTAKBANK",
        "tata motors": "TATAMOTORS",
        "tata steel": "TATASTEEL",
    }

    resolver = SymbolResolver(alias_to_symbol)
    sentiment_model = HeuristicSentimentModel()

    # ---- BUILD PIPELINE ----
    pipeline = DailyNewsPipeline(
        fetchers=fetchers,
        symbol_resolver=resolver,
        sentiment_model=sentiment_model,
    )

    print("Running news pipeline...")

    IST = timezone(timedelta(hours=5, minutes=30))

    # DEBUG: use last 12 hours window instead of previous-day logic
    now = datetime.now(IST)
    from_dt = now - timedelta(hours=12)
    to_dt = now

    # 1) Fetch raw articles directly from fetchers
    raw_articles: list[NewsArticle] = []
    for f in fetchers:
        fetched = await f.fetch(from_dt, to_dt)
        raw_articles.extend(fetched)

    print(f"\nFetched {len(raw_articles)} raw articles in last 12h.")
    print("Sample headlines:")
    for a in raw_articles[:5]:
        print(" -", a.headline)

    # 2) Resolve symbols
    resolved_articles = resolver.resolve_many(raw_articles)
    with_symbols = [a for a in resolved_articles if a.resolved_symbols]

    print(f"\nArticles with resolved symbols: {len(with_symbols)}")
    for a in with_symbols[:5]:
        print(" -", a.headline, "=>", a.resolved_symbols)

    # 3) Run the official daily pipeline:
    reco = await pipeline.run_for_date(date.today())

    print("\n====== DAILY TOP RECOMMENDATIONS ======\n")
    print("Date:", reco.as_of_date)
    print("Generated:", reco.generated_at)
    print("----------------------------------------")

    if not reco.symbols:
        print("❗ No recommendations generated. No symbol detected in news.")
        print("   → Either headlines don’t contain your aliases,")
        print("     or your environment can’t see those RSS feeds.")
        return

    for rank, sym in enumerate(reco.symbols, 1):
        print(f"{rank}. {sym.symbol}")
        print(f"   Avg Sentiment: {sym.avg_sentiment:.3f}")
        print(f"   News Count:    {sym.news_count}")
        print(f"   Pos/Neg/Neu:   {sym.positive_count}/{sym.negative_count}/{sym.neutral_count}")
        print("   Top Headlines:")
        for h in sym.top_headlines:
            print("      -", h)
        print("----------------------------------------")


if __name__ == "__main__":
    asyncio.run(main())
