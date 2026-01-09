# tradeflow_ai/news/ranker.py
from __future__ import annotations
from datetime import date
from typing import List, Dict
from collections import defaultdict
from .types import NewsArticle, SymbolNewsScore, DailyRecommendation


def aggregate_by_symbol(
    articles: List[NewsArticle],
    as_of_date: date,
) -> Dict[str, SymbolNewsScore]:
    """
    Group articles by symbol and build SymbolNewsScore for each.
    """

    buckets: dict[str, List[NewsArticle]] = defaultdict(list)
    for a in articles:
        for sym in a.resolved_symbols:
            buckets[sym].append(a)

    symbol_scores: dict[str, SymbolNewsScore] = {}

    for sym, arts in buckets.items():
        sentiments = [a.sentiment_score for a in arts]
        if not sentiments:
            continue

        avg_sent = sum(sentiments) / len(sentiments)
        pos = sum(1 for s in sentiments if s > 0.1)
        neg = sum(1 for s in sentiments if s < -0.1)
        neu = len(sentiments) - pos - neg

        # Score: sentiment + volume of news (capped)
        score_val = avg_sent * 2.0 + min(len(arts), 10) * 0.2

        top_headlines = [
            a.headline
            for a in sorted(arts, key=lambda x: abs(x.sentiment_score), reverse=True)[:3]
        ]

        symbol_scores[sym] = SymbolNewsScore(
            symbol=sym,
            date=as_of_date,
            avg_sentiment=avg_sent,
            news_count=len(arts),
            positive_count=pos,
            negative_count=neg,
            neutral_count=neu,
            top_headlines=top_headlines,
            raw_features={
                "score": score_val,
                "num_articles": len(arts),
            },
        )

    return symbol_scores


def pick_top_n(
    symbol_scores: Dict[str, SymbolNewsScore],
    n: int = 5,
) -> List[SymbolNewsScore]:
    """
    Return top-N symbols sorted by score descending.
    """
    ranked = sorted(
        symbol_scores.values(),
        key=lambda s: s.raw_features.get("score", 0.0),
        reverse=True,
    )
    return ranked[:n]


def build_daily_recommendation(
    articles: List[NewsArticle],
    as_of_date: date,
    top_n: int = 5,
) -> DailyRecommendation:
    """
    Full aggregation + ranking step: articles -> DailyRecommendation.
    """
    from datetime import datetime, timezone

    symbol_scores = aggregate_by_symbol(articles, as_of_date)
    top_symbols = pick_top_n(symbol_scores, n=top_n)

    return DailyRecommendation(
        as_of_date=as_of_date,
        generated_at=datetime.now(timezone.utc),
        symbols=top_symbols,
    )
