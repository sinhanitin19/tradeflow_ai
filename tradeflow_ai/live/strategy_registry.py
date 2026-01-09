from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Any

from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig

# Later you’ll add:
# from tradeflow_ai.strategies.rsi import RSIStrategy, RSIConfig
# from tradeflow_ai.strategies.bb import BBStrategy, BBConfig


@dataclass(frozen=True)
class StrategyFactory:
    name: str
    build: Callable[[Dict[str, Any]], object]   # config dict -> strategy instance


def build_orb(cfg: Dict[str, Any]) -> ORBStrategy:
    return ORBStrategy(
        ORBConfig(
            opening_range_minutes=int(cfg.get("opening_range_minutes", 15)),
            breakout_buffer_pct=float(cfg.get("breakout_buffer_pct", 0.0005)),
            max_trades_per_day=int(cfg.get("max_trades_per_day", 1)),
            last_entry_time=cfg.get("last_entry_time", None),  # can pass time() if you want
        )
    )


REGISTRY: Dict[str, StrategyFactory] = {
    "ORB": StrategyFactory(name="ORB", build=build_orb),

    # Add later (ONE FILE CHANGE):
    # "RSI": StrategyFactory(name="RSI", build=build_rsi),
    # "BB":  StrategyFactory(name="BB",  build=build_bb),
}


def get_strategy(strategy_key: str, cfg: Dict[str, Any]) -> object:
    key = strategy_key.upper()
    if key not in REGISTRY:
        raise ValueError(f"Unknown strategy: {strategy_key}. Available: {list(REGISTRY.keys())}")
    return REGISTRY[key].build(cfg)
