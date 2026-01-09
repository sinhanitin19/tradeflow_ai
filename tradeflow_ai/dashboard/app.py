import json
from pathlib import Path
import pandas as pd
import streamlit as st

STATE_PATH = Path("runtime/state.json")
EVENTS_PATH = Path("runtime/events.jsonl")

st.set_page_config(page_title="TradeFlow AI - Live Paper", layout="wide")

st.title("TradeFlow AI — Live Paper Trading (NIFTY + BANKNIFTY)")

colA, colB = st.columns([2, 1])

def load_state():
    if not STATE_PATH.exists():
        return None
    return json.loads(STATE_PATH.read_text())

def load_events(limit=300):
    if not EVENTS_PATH.exists():
        return []
    lines = EVENTS_PATH.read_text().splitlines()[-limit:]
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except Exception:
            pass
    return out

state = load_state()
events = load_events()

if state is None:
    st.warning("No runtime state found yet. Start runner first:\n\npython -m tradeflow_ai.tests.run_live_multi_index")
    st.stop()

meta = state.get("meta", {})
symbols = state.get("symbols", {})

with colA:
    st.subheader("Market Status")
    st.write({
        "status": meta.get("status"),
        "market_day": meta.get("market_day"),
        "started_at": meta.get("started_at"),
        "last_tick_at": meta.get("last_tick_at"),
    })

with colB:
    st.subheader("Quick Stats")
    total_net = 0.0
    total_trades = 0
    for k, s in symbols.items():
        stats = s.get("stats", {})
        total_net += float(stats.get("net_pnl", 0.0))
        total_trades += int(stats.get("trades", 0))
    st.metric("Total Trades", total_trades)
    st.metric("Total Net PnL", total_net)

st.divider()

# Per-symbol cards
c1, c2 = st.columns(2)

def render_symbol(symbol_key, container):
    s = symbols.get(symbol_key, {})
    if not s:
        container.warning(f"{symbol_key} not initialized")
        return

    container.subheader(symbol_key)
    container.write({
        "ltp_symbol": s.get("ltp_symbol"),
        "future": s.get("fut_tradingsymbol"),
        "lot_size": s.get("lot_size"),
    })

    container.write({
        "or_high": s.get("or_high"),
        "or_low": s.get("or_low"),
        "long_level": s.get("long_level"),
        "short_level": s.get("short_level"),
    })

    pos = s.get("position", {})
    stats = s.get("stats", {})

    container.write("**Position**")
    container.json(pos)

    container.write("**Stats**")
    container.json(stats)

render_symbol("NIFTY", c1)
render_symbol("BANKNIFTY", c2)

st.divider()

st.subheader("Event Stream (latest)")
if events:
    df = pd.DataFrame(events)
    st.dataframe(df.tail(200), use_container_width=True)
else:
    st.info("No events yet.")
