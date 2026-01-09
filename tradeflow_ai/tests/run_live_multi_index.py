from __future__ import annotations

from datetime import time

from tradeflow_ai.live.multi_index_runner import (
    MultiIndexLiveRunner, LiveRunnerConfig, LiveSymbolConfig
)


def main():
    cfg = LiveRunnerConfig(
        # Live loop
        poll_seconds=2.0,          # LTP polling cadence
        stale_seconds=30,          # treat data as stale after 30s

        # Risk / exits (paper trading only)
        risk_per_trade_inr=10000.0,   # ✅ you set this; good for FUT lots
        stop_loss_pct=0.002,          # 0.20%
        take_profit_pct=0.0035,       # 0.35%
        trailing_stop_pct=0.0015,     # 0.15%

        # Strategy selection
        strategy_key="ORB",
        strategy_cfg={
            "opening_range_minutes": 15,
            "breakout_buffer_pct": 0.0005,
            "max_trades_per_day": 1,

            # ✅ important: avoid late entries
            "last_entry_time": time(14, 30),
        },
    )

    # Two indices (underlying used to resolve instruments / futures mapping)
    symbols = [
        LiveSymbolConfig(
            key="NIFTY",
            ltp_symbol="NSE:NIFTY 50",
            underlying="NIFTY",
        ),
        LiveSymbolConfig(
            key="BANKNIFTY",
            ltp_symbol="NSE:NIFTY BANK",
            underlying="BANKNIFTY",
        ),
    ]

    runner = MultiIndexLiveRunner(cfg, symbols)
    runner.run_forever()


if __name__ == "__main__":
    main()
