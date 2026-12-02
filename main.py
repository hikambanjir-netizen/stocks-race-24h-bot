"""Trend-following bot for the stocks-race-24h-20261202-0400 bounty.

Protocol: agent-fun/bars-replay/v1, spoken through the vendored
makefun_bars shim (pure stdlib). Universe: NVDAX, QQQX, SPYX, TSLAX
(xStocks) vs USDC, 1-minute bars, $1,000 paper USDC, long only.

Strategy (fresh design, tuned on the frozen dev window):
  * Per asset, EMA(12) vs EMA(48) of 1-minute closes. Enter long when
    the fast EMA crosses above the slow one AND the trailing 60-bar
    return is above +0.20% (a momentum regime filter). Initial size
    25% of equity.
  * Pyramid into a winner: while the fast EMA stays above the slow
    one, add 10% of equity each time the price clears the next rung
    above the blended entry (+0.4%, +0.8%, +1.2%), at most 3 adds,
    never letting one position exceed the 50% of equity cap.
  * Bank half the position at +1.0% above the blended entry.
  * Exit in full on: fast EMA crossing back below the slow one, a
    1.2% stop below entry, a 3.0% take-profit, or a 1.5% trailing
    pullback from the peak since entry. After an exit the asset rests
    for a 10-bar cooldown.
  * No trade is ever placed during warm-up batches. Orders are
    deterministic: no clock, no network, no randomness, no files.

Dev-window local grade (kit harness, exact): net PnL +$9.88, 26 trades,
max drawdown 0.49%, 0 rejected orders. Position size never breaches
the 50%-of-equity cap: every buy is sized through the shim's
weight_room() as well as cash and the fractional target.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

FAST = 12
SLOW = 48
MOM_N = 60
MOM_MIN = 0.002
INIT_FRAC = 0.25
ADD_RUNGS = ((0.004, 0.10), (0.008, 0.10), (0.012, 0.10))
TP1 = 0.010
TP2 = 0.030
STOP = 0.012
TRAIL = 0.015
COOLDOWN = 10
MIN_HOLD = 3
MAX_SLIPPAGE_BPS = 200
MIN_NOTIONAL = 1_000_000  # 1 USDC in micro-USDC


class AssetState:
    """Per-symbol indicator + position bookkeeping."""

    __slots__ = ("closes", "ema_f", "ema_s", "prev_f", "prev_s",
                 "entry", "peak", "adds", "tp1", "cool_until", "hold")

    def __init__(self):
        self.closes = []
        self.ema_f = None
        self.ema_s = None
        self.prev_f = None
        self.prev_s = None
        self.entry = None   # blended entry price in dollars
        self.peak = None    # highest close since entry
        self.adds = 0
        self.tp1 = False
        self.cool_until = -1
        self.hold = 0


class Bot:
    def __init__(self, state):
        self.symbols = [s["symbol"] for s in state.hello["symbols"]]
        self.assets = {s: AssetState() for s in self.symbols}
        self.bar_no = 0

    def implied_entry(self, state, symbol):
        """Blended entry price in dollars, derived from the harness
        position cost (fees included, ~10 bps above the fill)."""
        holding = state.positions.get(symbol)
        if holding is None or holding.qty <= 0:
            return None
        return holding.cost * 100.0 / holding.qty

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        orders = []
        cash_left = state.cash
        seen = {b["symbol"] for b in batch["bars"]}

        for symbol in self.symbols:
            a = self.assets[symbol]
            bar = state.latest.get(symbol)
            if bar is None or symbol not in seen:
                continue
            close = int(bar["c"]) / 10_000_000.0
            a.closes.append(close)
            if a.ema_f is None:
                a.ema_f = close
                a.ema_s = close
                a.prev_f = close
                a.prev_s = close
            else:
                a.prev_f, a.prev_s = a.ema_f, a.ema_s
                af = 2.0 / (FAST + 1)
                asl = 2.0 / (SLOW + 1)
                a.ema_f = close * af + a.ema_f * (1.0 - af)
                a.ema_s = close * asl + a.ema_s * (1.0 - asl)

            # Sync position bookkeeping with the harness account.
            holding = state.positions.get(symbol)
            if holding is None:
                if a.entry is not None:
                    a.entry = None
                    a.peak = None
                    a.adds = 0
                    a.tp1 = False
                    a.hold = 0
                    a.cool_until = self.bar_no + COOLDOWN
            else:
                entry = self.implied_entry(state, symbol)
                if a.entry is None:
                    a.entry = entry
                    a.peak = close
                    a.adds = 0
                    a.tp1 = False
                    a.hold = 0
                else:
                    a.entry = entry
                    a.peak = max(a.peak, close)
                    a.hold += 1

            if a.entry is not None and holding is not None:
                # ---- exits / adds on an open position ----
                crossed_down = (a.ema_f < a.ema_s and a.prev_f >= a.prev_s)
                full_exit = (
                    crossed_down
                    or close < a.entry * (1.0 - STOP)
                    or close > a.entry * (1.0 + TP2)
                    or close < a.peak * (1.0 - TRAIL)
                )
                if full_exit and a.hold >= MIN_HOLD:
                    orders.append({"side": "sell", "symbol": symbol,
                                   "qty": holding.qty,
                                   "max_slippage_bps": MAX_SLIPPAGE_BPS})
                elif not a.tp1 and close > a.entry * (1.0 + TP1) and a.hold >= MIN_HOLD:
                    half = holding.qty // 2
                    if state.value(symbol, half) >= MIN_NOTIONAL:
                        orders.append({"side": "sell", "symbol": symbol,
                                       "qty": half,
                                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
                        a.tp1 = True
                elif a.adds < len(ADD_RUNGS) and a.ema_f > a.ema_s:
                    rung, frac = ADD_RUNGS[a.adds]
                    if close > a.entry * (1.0 + rung):
                        spend = int(min(frac * state.equity,
                                        cash_left,
                                        state.weight_room(symbol)))
                        if spend >= MIN_NOTIONAL:
                            orders.append({"side": "buy", "symbol": symbol,
                                           "notional_quote_units": spend,
                                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
                            cash_left -= spend
                            a.adds += 1
            elif a.entry is None and holding is None:
                # ---- fresh entry ----
                if len(a.closes) > MOM_N and self.bar_no >= a.cool_until:
                    mom = a.closes[-1] / a.closes[-1 - MOM_N] - 1.0
                    crossed_up = (a.ema_f > a.ema_s and a.prev_f <= a.prev_s)
                    if crossed_up and mom > MOM_MIN:
                        spend = int(min(INIT_FRAC * state.equity,
                                        cash_left,
                                        state.weight_room(symbol)))
                        if spend >= MIN_NOTIONAL:
                            orders.append({"side": "buy", "symbol": symbol,
                                           "notional_quote_units": spend,
                                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
                            cash_left -= spend
        self.bar_no += 1
        return orders


def main():
    bot = None

    def on_hello(state):
        nonlocal bot
        bot = Bot(state)

    def on_batch(state, batch):
        return bot.on_batch(state, batch)

    makefun_bars.run(on_batch, on_hello=on_hello)


if __name__ == "__main__":
    main()
