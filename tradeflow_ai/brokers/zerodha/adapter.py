from __future__ import annotations

import random
import time as time_mod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Dict, Any, Optional

from kiteconnect import KiteConnect
from kiteconnect.exceptions import KiteException, TokenException, PermissionException

from tradeflow_ai.core.settings import Settings


@dataclass
class ZerodhaSession:
    access_token: str
    user_id: str


class ZerodhaKiteAdapter:
    """
    Zerodha Kite Connect Adapter:
    - Auth (login_url + generate_session)
    - Historical candles
    - LTP/quote
    - (later) order placement

    Production hardening:
    - Configurable HTTP timeout
    - Retries with exponential backoff + jitter for transient failures
    """

    def __init__(self, settings: Settings, *, timeout_seconds: int = 10):
        self.s = settings.require()
        self.kite = KiteConnect(api_key=self.s.zerodha_api_key)

        # Set default request timeout (kiteconnect supports this in most versions)
        # If not supported in your version, this will harmlessly do nothing.
        try:
            self.kite.timeout = timeout_seconds
        except Exception:
            pass

        # If token exists, attach it
        if self.s.zerodha_access_token:
            self.kite.set_access_token(self.s.zerodha_access_token)

    def login_url(self) -> str:
        return self.kite.login_url()

    def generate_session(self, request_token: str) -> ZerodhaSession:
        data = self.kite.generate_session(request_token, api_secret=self.s.zerodha_api_secret)
        access_token = data["access_token"]
        user_id = data.get("user_id", "")
        self.kite.set_access_token(access_token)
        return ZerodhaSession(access_token=access_token, user_id=user_id)

    # -------------------------
    # Internal retry helper
    # -------------------------
    def _retry_call(self, fn, *, retries: int = 3, base_sleep: float = 0.6, op: str = "call"):
        """
        Retry transient failures with exponential backoff + jitter.
        Does NOT retry for auth/permission errors.
        """
        last_err: Optional[Exception] = None

        for attempt in range(1, retries + 1):
            try:
                return fn()
            except (TokenException, PermissionException) as e:
                # These are not transient; don't retry.
                raise e
            except KiteException as e:
                # KiteException could be transient or not; retry a few times.
                last_err = e
            except Exception as e:
                # requests timeouts / network errors bubble up here
                last_err = e

            # backoff + jitter
            sleep = base_sleep * (2 ** (attempt - 1))
            sleep = sleep + random.uniform(0.0, 0.25)
            time_mod.sleep(sleep)

        assert last_err is not None
        raise last_err

    def historical_candles(
        self,
        instrument_token: int,
        from_dt: datetime,
        to_dt: datetime,
        interval: str = "minute",
        continuous: bool = False,
        oi: bool = False,
        *,
        retries: int = 3,
    ) -> List[Dict[str, Any]]:
        """
        interval examples: minute, 3minute, 5minute, 10minute, 15minute, 30minute, hour, day
        """

        def _call():
            return self.kite.historical_data(
                instrument_token=instrument_token,
                from_date=from_dt,
                to_date=to_dt,
                interval=interval,
                continuous=continuous,
                oi=oi,
            )

        return self._retry_call(_call, retries=retries, op="historical_candles")

    def ltp(self, exchange_tradingsymbol: str, *, retries: int = 3) -> float:
        """
        exchange_tradingsymbol example: "NSE:NIFTY 50" or "NFO:NIFTY26JANFUT"

        Retries transient HTTP timeouts automatically.
        """

        def _call():
            out = self.kite.ltp(exchange_tradingsymbol)
            # Normal response: {"NSE:NIFTY 50": {"last_price": 26250.3, ...}}
            if exchange_tradingsymbol not in out:
                # Sometimes kiteconnect returns only one element keyed differently
                # but typically it matches. We'll be strict to catch mapping issues.
                raise KeyError(f"LTP response missing key: {exchange_tradingsymbol}. Keys={list(out.keys())}")
            return float(out[exchange_tradingsymbol]["last_price"])

        return float(self._retry_call(_call, retries=retries, op="ltp"))
