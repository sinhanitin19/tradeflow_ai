# tradeflow_ai/news/__init__.py

"""
News intelligence module for TradeFlow AI.

Responsibilities:
- Fetch market/economic/news articles relevant to Indian equities.
- Map articles to NSE/BSE symbols.
- Score sentiment (heuristic or FinBERT-based).
- Produce daily top-N symbol recommendations before market open.
"""

__all__ = [
    "types",
    "fetchers",
    "mapping",
    "sentiment",
    "ranker",
    "pipeline",
]
