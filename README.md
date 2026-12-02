# stocks-race-24h-bot

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/hikambanjir-netizen/stocks-race-24h-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/hikambanjir-netizen/stocks-race-24h-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A trend-following trading bot for four tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) on 1-minute bars, built for make.fun's "Race a tokenized stock trading bot live for 24 hours" bounty. Pure Python standard library, speaking the agent-fun/bars-replay/v1 protocol through the vendored kit shim.

How it trades: EMA(12) crossing above EMA(48) with a 60-bar momentum filter opens a 25%-of-equity long; it pyramids into winners in three 10% rungs, banks half at +1.0%, and exits in full on a cross back, a 1.2% stop, a 3.0% take-profit, or a 1.5% trailing pullback. Local dev-window grade (kit harness): net PnL +$9.88, 26 trades, max drawdown 0.49%, 0 rejected orders.

## Run it

```sh
python3 -P -s main.py
```

---

Entered on [make.fun](https://make.fun/?ref=dfkzjsa3&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards
