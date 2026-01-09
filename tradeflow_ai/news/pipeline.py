# tradeflow_ai/news/pipeline.py
from __future__ import annotations

from datetime import datetime, timedelta, date, timezone
from typing import List, Optional

from .types import DailyRecommendation, NewsArticle
from .fetchers import NewsFetcher
from .mapping import SymbolResolver
from .sentiment import BaseSentimentModel, get_default_sentiment_model
from .ranker import build_daily_recommendation


IST = timezone(timedelta(hours=5, minutes=30))


class DailyNewsPipeline:
    """
    High-level orchestrator to produce daily top-N news-based recommendations.

    Typical usage:
        pipeline = DailyNewsPipeline([...fetchers...], resolver)
        reco = await pipeline.run_for_date(date.today())

    It:
      1. Fetches news from all sources in a pre-market window
      2. Resolves company aliases → NSE symbols
      3. Applies sentiment scoring
      4. Aggregates and ranks symbols → top-N recommendation
    """

    def __init__(
        self,
        fetchers: List[NewsFetcher],
        symbol_resolver: SymbolResolver,
        sentiment_model: Optional[BaseSentimentModel] = None,
    ):
        self.fetchers = fetchers
        self.symbol_resolver = symbol_resolver
        self.sentiment_model = sentiment_model or get_default_sentiment_model()

    async def run_for_date(
        self,
        as_of_date: date,
        pre_open_buffer_minutes: int = 30,
        top_n: int = 5,
    ) -> DailyRecommendation:
        """
        Compute recommendations for a specific trading date.

        Time window:
          [previous_day 16:00 IST, as_of_date 09:15 IST - buffer]
        """
        prev = as_of_date - timedelta(days=1)
        window_start = datetime(prev.year, prev.month, prev.day, 16, 0, tzinfo=IST)
        market_open = datetime(as_of_date.year, as_of_date.month, as_of_date.day, 9, 15, tzinfo=IST)
        window_end = market_open - timedelta(minutes=pre_open_buffer_minutes)

        # 1. Fetch articles from all sources
        articles: List[NewsArticle] = []
        for f in self.fetchers:
            fetched = await f.fetch(window_start, window_end)
            articles.extend(fetched)

        # 2. Resolve symbols
        articles = self.symbol_resolver.resolve_many(articles)

        # 3. Filter out articles with no resolved symbol
        articles = [a for a in articles if a.resolved_symbols]
        if not articles:
            # Return empty recommendation if nothing mapped
            return build_daily_recommendation([], as_of_date, top_n=top_n)

        # 4. Sentiment scoring
        articles = await self.sentiment_model.score_articles(articles)

        # 5. Aggregation + ranking
        daily_reco = build_daily_recommendation(articles, as_of_date, top_n=top_n)
        return daily_reco
