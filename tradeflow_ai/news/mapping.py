# tradeflow_ai/news/mapping.py
from __future__ import annotations
from typing import List, Dict, Set
import re
from .types import NewsArticle


class SymbolResolver:
    """
    Resolves NewsArticle text to NSE/BSE symbols using a simple alias dictionary.

    In production you can:
      - load full symbol list from NSE,
      - maintain an alias table per symbol,
      - combine this with NER / fuzzy matching.
    """

    def __init__(self, alias_to_symbol: Dict[str, str]):
        # Normalize to lowercase for matching
        self.alias_to_symbol = {k.lower(): v for k, v in alias_to_symbol.items()}

    def resolve_article(self, article: NewsArticle) -> NewsArticle:
        text = (article.headline + " " + (article.summary or "")).lower()
        symbols: Set[str] = set(article.raw_tickers or [])

        for alias, symbol in self.alias_to_symbol.items():
            # Word-boundary search to avoid partial matches (e.g., "tcs" vs "acts")
            pattern = r"\\b" + re.escape(alias) + r"\\b"
            if re.search(pattern, text):
                symbols.add(symbol)

        article.resolved_symbols = sorted(symbols)
        return article

    def resolve_many(self, articles: List[NewsArticle]) -> List[NewsArticle]:
        return [self.resolve_article(a) for a in articles]
