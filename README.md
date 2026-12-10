# btc-ledger-trade-strategy

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/vivekanope123/btc-ledger-trade-strategy/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/vivekanope123/btc-ledger-trade-strategy/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A patient diversified trend holder for the BTC Ledger bounty: it trades ETH,
SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of paper
money, and is scored on final BTC × (1 − worst drawdown).

## How it decides

- **Enter** when an asset's 48-step (12h) momentum clears +0.5% with its
  24-step momentum also positive; split equally among every asset clearing
  the bar. Re-entry after a full exit needs +3%.
- **Hold.** No momentum exits — 15-minute momentum is noise (lag-1 return
  autocorrelation is negative) and every round trip costs 0.6% in fees.
- **Profit-armed trailing stop:** once a position is up 4% from its fill, a
  3% trailing stop below its peak close arms.
- **Equity drawdown guard:** holdings 8% below their peak → liquidate
  everything, reset the peak, wait 24 steps.
- **Dust close:** a residual position worth under 2% of holdings is closed
  on its own line instead of lingering.
- **Exact ledger mirror:** the bot tracks its own BTC balance, quantities,
  pending fills and latest closes with exact integers, following the replay's
  rules (fills at the next candle's open, 0.3% fee). See `STRATEGY.md` for the
  full reasoning and validation numbers.

Practice window (exact replay): final BTC **1.0982**, score **1.0463**,
worst drawdown 4.73%, 6 trades. The practice leaderboard is dominated by
schedules fitted to the practice candles themselves; this bot is built for
the unseen final window instead — adaptive, and validated on 100
block-bootstrapped windows per regime (neutral mean score 1.027, bull 1.189).

## Run it

```sh
python3 main.py < candles.jsonl
```

One JSON candle per line on stdin (`{"asset":"ETH","t":...,"open":"...",
"high":"...","low":"...","close":"...","volume":"0"}`), one JSON decision
per line on stdout (`{"action":"hold"}` or `{"action":"buy","pct":N}` /
`{"action":"sell","pct":N}`). Standard library only, Python 3.13,
deterministic: the same candles always give the same decisions.

---

<sub>Entered on [make.fun](https://make.fun/?ref=9mfqd80q&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
