from __future__ import annotations
from dataclasses import dataclass
import os

from dotenv import load_dotenv

load_dotenv()  # reads .env at project root


@dataclass(frozen=True)
class Settings:
    zerodha_api_key: str = os.getenv("ZERODHA_API_KEY", "")
    zerodha_api_secret: str = os.getenv("ZERODHA_API_SECRET", "")
    zerodha_redirect_url: str = os.getenv("ZERODHA_REDIRECT_URL", "http://127.0.0.1:8000/zerodha/callback")
    zerodha_access_token: str = os.getenv("ZERODHA_ACCESS_TOKEN", "")

    def require(self):
        missing = []
        if not self.zerodha_api_key: missing.append("ZERODHA_API_KEY")
        if not self.zerodha_api_secret: missing.append("ZERODHA_API_SECRET")
        if missing:
            raise RuntimeError(f"Missing env vars: {', '.join(missing)}")
        return self
