from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import time as _time

import pyotp

# SmartAPI imports can differ across installs; handle both.
try:
    from SmartApi import SmartConnect  # common in docs/examples
except Exception:
    from SmartApi import SmartConnect  # some environments use this

import requests


@dataclass
class AngelOneSession:
    jwt_token: str
    refresh_token: str
    feed_token: str


class AngelOneSmartAPIAdapter:
    """
    Minimal, production-style adapter for:
    - login
    - scrip master download
    - historical candles
    - ltp
    """

    SCRIP_MASTER_URLS = [
        # Officially shared in SmartAPI community
        "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
        "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json",
    ]  # :contentReference[oaicite:2]{index=2}

    def __init__(self, api_key: str, client_code: str, pin: str, totp_secret: str):
        self.api_key = api_key
        self.client_code = client_code
        self.pin = pin
        self.totp_secret = totp_secret

        self.sc = SmartConnect(api_key=self.api_key)
        self.session: Optional[AngelOneSession] = None

    def login(self) -> AngelOneSession:
        totp = pyotp.TOTP(self.totp_secret).now()
        data = self.sc.generateSession(self.client_code, self.pin, totp)

        if not data or not data.get("status"):
            raise RuntimeError(f"Login failed: {data}")

        jwt = data["data"]["jwtToken"]
        refresh = data["data"]["refreshToken"]

        feed = self.sc.getfeedToken()
        if not feed:
            raise RuntimeError("Failed to get feed token")

        self.session = AngelOneSession(jwt_token=jwt, refresh_token=refresh, feed_token=feed)
        return self.session

    def get_ltp(self, exchange: str, tradingsymbol: str, symboltoken: str) -> float:
        resp = self.sc.ltpData(exchange, tradingsymbol, symboltoken)
        if not resp or not resp.get("status"):
            raise RuntimeError(f"LTP failed: {resp}")
        return float(resp["data"]["ltp"])

    def get_candles(
        self,
        exchange: str,
        symboltoken: str,
        interval: str,
        fromdate: str,
        todate: str,
    ) -> List[list]:
        """
        interval examples typically include:
          ONE_MINUTE, THREE_MINUTE, FIVE_MINUTE, FIFTEEN_MINUTE, ONE_HOUR, ONE_DAY
        """
        params = {
            "exchange": exchange,
            "symboltoken": symboltoken,
            "interval": interval,
            "fromdate": fromdate,  # "YYYY-MM-DD HH:MM"
            "todate": todate,      # "YYYY-MM-DD HH:MM"
        }
        resp = self.sc.getCandleData(params)
        if not resp or not resp.get("status"):
            raise RuntimeError(f"Candle fetch failed: {resp}")
        return resp["data"]  # each row: [timestamp, open, high, low, close, volume]

    def download_scrip_master(self, save_path: str) -> str:
        last_err = None
        for url in self.SCRIP_MASTER_URLS:
            try:
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                with open(save_path, "wb") as f:
                    f.write(r.content)
                return save_path
            except Exception as e:
                last_err = e
        raise RuntimeError(f"Failed to download scrip master: {last_err}")
