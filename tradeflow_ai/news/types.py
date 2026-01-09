# tradeflow_ai/news/types.py
from __future__ import annotations
from datetime import datetime, date
from typing import List, Optional
from pydantic import BaseModel, HttpUrl


class NewsArticle(BaseModel):
    """
    Normalized representation of a single news item.
    """

    id: str
    source: str                    # e.g. "newsapi", "economic-times-rss"
    headline: str
    summary: Optional[str] = None
    url: Optional[HttpUrl] = None
    published_at: datetime

    # tickers as provided by the source, if any (often empty in practice)
    raw_tickers: List[str] = []

    # resolved to exchange symbols (e.g. ["RELIANCE", "HDFCBANK"])
    resolved_symbols: List[str] = []

    # sentiment in [-1, 1]; >0 = positive, <0 = negative
    sentiment_score: float = 0.0


class SymbolNewsScore(BaseModel):
    """
    Aggregated news/sentiment information for a single symbol on a given day.
    """

    symbol: str
    date: date

    avg_sentiment: float
    news_count: int
    positive_count: int
    negative_count: int
    neutral_count: int

    top_headlines: List[str]

    # Free-form features you may use later for ML/ranking
    raw_features: dict = {}


class DailyRecommendation(BaseModel):
    """
    Final daily recommendation object: top-N symbols based on news.
    """

    as_of_date: date
    generated_at: datetime
    symbols: List[SymbolNewsScore]  # sorted best → worst
