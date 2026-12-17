#!/usr/bin/env python3
"""Polar Night SOL Hourly Sprint: slow-trend bot.

Same bars template, different temperament: where a
sprint bot chases the last six hours, this one
reads the full day. Rank by 24h drift, but only
trust a name still above its own 12-bar average --
a coin that rose yesterday and is rolling over
today is a falling knife with good publicity.
Hold four names at 23.5% under the 25% cap,
rebalance every 12 bars (the polar night is long;
trading it hourly only feeds the pool), and apply
a drawdown brake: any held name down more than 6%
from its entry-era peak is cut at the next
rebalance even if its rank survives. If nothing
passes the average filter, park in the steadiest
names. Deterministic throughout.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# Revision: brake reads the held peak only, so a
# name bought after the top is not cut for old highs.
HISTORY = {}
PEAK = {}
REBALANCE_EVERY = 12
HOLD = 4
TARGET_BPS = 2350
STEADY = ("JITOSOL", "SOL", "WETH")
BRAKE = 0.94


def drift(closes):
    """24h drift gated by the 12-bar average."""
    if len(closes) < 13:
        return None
    window = closes[-25:] if len(closes) > 24 else closes
    change = closes[-1] / window[0] - 1.0
    average = sum(closes[-12:]) / 12.0
    if closes[-1] < average:
        return None
    return change


def pick(state):
    scored = []
    for symbol in sorted(state.symbols):
        closes = HISTORY.get(symbol, [])
        value = drift(closes)
        if value is None:
            continue
        peak = PEAK.get(symbol, 0)
        if peak and closes and closes[-1] < peak * BRAKE:
            continue
        scored.append((value, symbol))
    if not scored:
        return [s for s in STEADY if s in state.symbols][:HOLD]
    scored.sort(reverse=True)
    return [symbol for _, symbol in scored[:HOLD]]


def on_batch(state, batch):
    for bar in batch.get("bars", []):
        symbol = bar["symbol"]
        close = int(bar["c"])
        HISTORY.setdefault(symbol, []).append(close)
        if symbol in state.positions:
            PEAK[symbol] = max(PEAK.get(symbol, 0), close)
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    if seq % REBALANCE_EVERY != 0:
        return []
    wanted = pick(state)
    orders = []
    for symbol, holding in sorted(state.positions.items()):
        if symbol not in wanted and holding.qty > 0:
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": holding.qty, "max_slippage_bps": 300})
            PEAK.pop(symbol, None)
    target = state.equity * TARGET_BPS // 10000
    cash = state.cash
    for symbol in wanted:
        held = state.positions.get(symbol)
        held_value = state.value(symbol, held.qty) if held else 0
        room = min(target - held_value, state.weight_room(symbol), cash)
        if room > 2_000_000:
            orders.append({"side": "buy", "symbol": symbol,
                           "notional_quote_units": room,
                           "max_slippage_bps": 300})
            cash -= room
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
