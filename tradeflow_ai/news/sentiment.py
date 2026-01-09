# tradeflow_ai/news/sentiment.py
from __future__ import annotations
from typing import List, Optional
from .types import NewsArticle


class BaseSentimentModel:
    """
    Abstract base for sentiment models.
    """

    async def score_articles(self, articles: List[NewsArticle]) -> List[NewsArticle]:
        raise NotImplementedError


class HeuristicSentimentModel(BaseSentimentModel):
    """
    Simple keyword-based fallback sentiment model.
    Not perfect, but zero external dependencies and deterministic.
    """

    POSITIVE_KEYWORDS = [
        "surge",
        "rally",
        "record profit",
        "strong quarter",
        "upgrade",
        "beats estimates",
        "highest ever",
        "positive outlook",
    ]
    NEGATIVE_KEYWORDS = [
        "falls",
        "plunge",
        "loss",
        "downgrade",
        "fraud",
        "probe",
        "investigation",
        "weak quarter",
        "cuts guidance",
    ]

    async def score_articles(self, articles: List[NewsArticle]) -> List[NewsArticle]:
        for a in articles:
            text = (a.headline + " " + (a.summary or "")).lower()

            score = 0.0
            for word in self.POSITIVE_KEYWORDS:
                if word in text:
                    score += 0.5
            for word in self.NEGATIVE_KEYWORDS:
                if word in text:
                    score -= 0.5

            # Clip to [-1, 1]
            a.sentiment_score = max(-1.0, min(1.0, score))

        return articles


# Optional FinBERT-based model (requires transformers + torch)
try:
    from transformers import AutoTokenizer, AutoModelForSequenceClassification  # type: ignore
    import torch  # type: ignore

    class FinBERTSentimentModel(BaseSentimentModel):
        """
        FinBERT-based sentiment model.
        Model name can be:
          - 'ProsusAI/finbert'
          - 'yiyanghkust/finbert-tone'
        """

        def __init__(self, model_name: str = "ProsusAI/finbert"):
            self.tokenizer = AutoTokenizer.from_pretrained(model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(model_name)
            self.model.eval()

        async def score_articles(self, articles: List[NewsArticle]) -> List[NewsArticle]:
            for a in articles:
                text = a.headline
                if a.summary:
                    text += " " + a.summary

                encoded = self.tokenizer(
                    text,
                    truncation=True,
                    max_length=128,
                    padding="max_length",
                    return_tensors="pt",
                )

                with torch.no_grad():
                    outputs = self.model(**encoded)
                    logits = outputs.logits[0]
                    probs = torch.softmax(logits, dim=-1).tolist()

                # Assuming label order [negative, neutral, positive]
                neg, neu, pos = probs
                a.sentiment_score = float(pos - neg)  # map to [-1, 1]-ish

            return articles

except ImportError:
    # transformers / torch not installed; FinBERT not available
    FinBERTSentimentModel = None  # type: ignore


def get_default_sentiment_model(
    prefer_finbert: bool = False,
) -> BaseSentimentModel:
    """
    Helper to pick a sentiment model.
    - If prefer_finbert=True and transformers+torch are installed -> FinBERT
    - Otherwise -> HeuristicSentimentModel
    """
    if prefer_finbert and FinBERTSentimentModel is not None:
        return FinBERTSentimentModel()
    return HeuristicSentimentModel()
