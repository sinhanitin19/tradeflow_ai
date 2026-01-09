# tradeflow_ai/news/fetchers.py
from __future__ import annotations
from datetime import datetime, timezone
from typing import List, Optional
import httpx
import feedparser
from .types import NewsArticle


class NewsFetcher:
    """
    Abstract base class for news fetchers.
    Each fetcher returns normalized NewsArticle items.
    """

    async def fetch(
        self,
        from_dt: datetime,
        to_dt: datetime,
        symbols_hint: Optional[list[str]] = None,
    ) -> List[NewsArticle]:
        raise NotImplementedError


class NewsAPIFetcher(NewsFetcher):
    """
    Fetcher based on https://newsapi.org/.
    For India business/markets we typically query:
      country=in, category=business
    NOTE: You must supply your own API key.
    """

    BASE_URL = "https://newsapi.org/v2/top-headlines"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def fetch(
        self,
        from_dt: datetime,
        to_dt: datetime,
        symbols_hint: Optional[list[str]] = None,
    ) -> List[NewsArticle]:
        params = {
            "country": "in",
            "category": "business",
            "pageSize": 100,
            "apiKey": self.api_key,
        }

        articles: List[NewsArticle] = []

        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(self.BASE_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

        raw_articles = data.get("articles", []) or []

        for idx, item in enumerate(raw_articles):
            pub = item.get("publishedAt") or ""
            try:
                # typical format: "2025-12-09T08:00:00Z"
                published_at = datetime.fromisoformat(pub.replace("Z", "+00:00"))
            except Exception:
                published_at = datetime.now(timezone.utc)

            if not (from_dt <= published_at <= to_dt):
                continue

            headline = item.get("title") or ""
            summary = item.get("description") or ""
            url = item.get("url")

            article = NewsArticle(
                id=f"newsapi-{published_at.isoformat()}-{idx}",
                source="newsapi",
                headline=headline,
                summary=summary,
                url=url,
                published_at=published_at,
                raw_tickers=[],        # NewsAPI free tier doesn’t give structured tickers
            )
            articles.append(article)

        return articles


class RSSFetcher(NewsFetcher):
    """
    Generic RSS fetcher, e.g. Economic Times markets feed, Moneycontrol, etc.
    You can configure multiple instances with different feed URLs.
    """

    def __init__(self, feed_url: str, source_name: str):
        self.feed_url = feed_url
        self.source_name = source_name

    async def fetch(
        self,
        from_dt: datetime,
        to_dt: datetime,
        symbols_hint: Optional[list[str]] = None,
    ) -> List[NewsArticle]:
        feed = feedparser.parse(self.feed_url)
        entries = getattr(feed, "entries", []) or []

        articles: List[NewsArticle] = []
        for idx, entry in enumerate(entries):
            # Try to parse published time
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                # published_parsed is a time.struct_time
                y, m, d, H, M, S = entry.published_parsed[:6]
                published_at = datetime(y, m, d, H, M, S, tzinfo=timezone.utc)
            else:
                published_at = datetime.now(timezone.utc)

            if not (from_dt <= published_at <= to_dt):
                continue

            headline = getattr(entry, "title", "")
            summary = getattr(entry, "summary", "")
            link = getattr(entry, "link", None)

            article = NewsArticle(
                id=f"{self.source_name}-{published_at.isoformat()}-{idx}",
                source=self.source_name,
                headline=headline,
                summary=summary,
                url=link,
                published_at=published_at,
                raw_tickers=[],
            )
            articles.append(article)

        return articles
